import json
import sqlite3
import datetime as dt
import numpy as np
import joblib

from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.ensemble import (
    RandomForestClassifier,
    ExtraTreesClassifier,
    HistGradientBoostingClassifier
)
from sklearn.metrics import (
    brier_score_loss,
    log_loss,
    roc_auc_score,
    accuracy_score
)
from backend.market import DB

H = 20
FEATURES = [
    "Relative momentum 5d",
    "Relative momentum 20d",
    "Relative momentum 60d",
    "Company volatility 20d",
    "Relative volatility 20d",
    "Benchmark momentum 20d"
]

def dataset():
    series = {}

    with sqlite3.connect(DB) as c:
        sources = {
            s:(sector,url,stamp)
            for s,sector,url,stamp
            in c.execute("SELECT * FROM sources")
        }

        for s,t,close,adjusted in c.execute(
            "SELECT symbol,ts,close,adjusted FROM prices ORDER BY ts"
        ):
            p = adjusted if adjusted and adjusted>0 else close

            if p and p>0 and np.isfinite(p):
                day = dt.datetime.fromtimestamp(
                    t,dt.timezone.utc
                ).date().isoformat()

                series.setdefault(s,{})[day] = p

    benchmark = series["^NSEI"]
    rows = []
    latest = []

    for s,prices in series.items():
        if s=="^NSEI":
            continue

        dates = sorted(prices.keys() & benchmark.keys())
        p = np.array([prices[d] for d in dates])
        b = np.array([benchmark[d] for d in dates])
        rel = np.log(p/b)

        for i in range(60,len(dates)):
            x = [
                rel[i]-rel[i-k] for k in (5,20,60)
            ] + [
                float(np.std(np.diff(np.log(p[i-20:i+1])))),
                float(np.std(np.diff(rel[i-20:i+1]))),
                float(np.log(b[i]/b[i-20]))
            ]

            if i+H<len(dates):
                rows.append((
                    dates[i],dates[i+H],x,
                    int(rel[i+H]>rel[i])
                ))

            if i==len(dates)-1:
                latest.append((s,dates[i],x))

    return rows,latest,sources


def xy(rows):
    return (
        np.array([r[2] for r in rows]),
        np.array([r[3] for r in rows])
    )


def models():
    return {
        "Logistic Regression": make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=1500)
        ),
        "Random Forest": RandomForestClassifier(
            n_estimators=200,
            max_depth=5,
            min_samples_leaf=30,
            random_state=42,
            n_jobs=1
        ),
        "Extra Trees": ExtraTreesClassifier(
            n_estimators=200,
            max_depth=6,
            min_samples_leaf=30,
            random_state=42,
            n_jobs=1
        ),
        "Histogram Gradient Boosting":
            HistGradientBoostingClassifier(
                max_iter=150,
                max_leaf_nodes=15,
                learning_rate=0.05,
                min_samples_leaf=30,
                random_state=42
            )
    }


def raw_probability(model,x):
    p = model.predict_proba(x)[:,1]
    p = np.clip(p,1e-6,1-1e-6)
    return np.log(p/(1-p)).reshape(-1,1)


def calibrated(model,calibrator,x):
    return calibrator.predict_proba(
        raw_probability(model,x)
    )[:,1]


def metrics(y,p):
    p = np.clip(p,1e-6,1-1e-6)

    ece = 0.0

    for i in range(10):
        lo,hi = i/10,(i+1)/10
        mask = (p>=lo)&(p<hi)

        if np.any(mask):
            ece += float(
                np.mean(mask) *
                abs(np.mean(y[mask])-np.mean(p[mask]))
            )

    return {
        "brier":float(brier_score_loss(y,p)),
        "log_loss":float(log_loss(y,p,labels=[0,1])),
        "roc_auc":float(roc_auc_score(y,p)),
        "accuracy":float(accuracy_score(y,p>=0.5)),
        "calibration_error":ece
    }


def predict(bundle,x):
    x = np.asarray(x,dtype=float)

    probabilities = [
        calibrated(
            bundle["models"][name],
            bundle["calibrators"][name],
            x
        )
        for name in bundle["members"]
    ]

    return np.mean(probabilities,axis=0)


def run():
    rows,latest,sources = dataset()

    days = sorted({r[0] for r in rows})

    cuts = [
        days[int(len(days)*q)]
        for q in (0.40,0.60,0.80)
    ]

    a,b,c = cuts

    train = [r for r in rows if r[1]<a]

    cal = [
        r for r in rows
        if r[0]>=a and r[1]<b
    ]

    validation = [
        r for r in rows
        if r[0]>=b and r[1]<c
    ]

    test = [r for r in rows if r[0]>=c]

    for name,part in [
        ("train",train),
        ("calibration",cal),
        ("validation",validation),
        ("test",test)
    ]:
        if len(part)<100 or len({r[3] for r in part})<2:
            raise RuntimeError(
                "Insufficient data for "+name
            )

    X,y = xy(train)
    Xc,yc = xy(cal)
    Xv,yv = xy(validation)
    Xt,yt = xy(test)

    fitted = models()
    calibrators = {}
    predictions = {}
    leaderboard = {}

    for name,model in fitted.items():
        print("TRAINING:",name,flush=True)

        model.fit(X,y)

        calibrators[name] = LogisticRegression(
            max_iter=1000
        ).fit(raw_probability(model,Xc),yc)

        predictions[name] = calibrated(
            model,calibrators[name],Xv
        )

        leaderboard[name] = metrics(
            yv,predictions[name]
        )

        print(
            name,
            "validation Brier:",
            leaderboard[name]["brier"],
            flush=True
        )

    predictions["Equal Weight Ensemble"] = np.mean(
        list(predictions.values()),axis=0
    )

    leaderboard["Equal Weight Ensemble"] = metrics(
        yv,predictions["Equal Weight Ensemble"]
    )

    winner = min(
        leaderboard,
        key=lambda name:leaderboard[name]["brier"]
    )

    members = (
        list(fitted)
        if winner=="Equal Weight Ensemble"
        else [winner]
    )

    bundle = {
        "winner":winner,
        "members":members,
        "models":fitted,
        "calibrators":calibrators,
        "features":FEATURES,
        "latest":{
            s:{"date":d,"features":x}
            for s,d,x in latest
        },
        "feature_min":X.min(axis=0).tolist(),
        "feature_max":X.max(axis=0).tolist()
    }

    test_prob = predict(bundle,Xt)
    final = metrics(yt,test_prob)

    base = float(np.mean(y))

    baseline = metrics(
        yt,np.full(len(yt),base)
    )

    logistic = metrics(
        yt,calibrated(
            fitted["Logistic Regression"],
            calibrators["Logistic Regression"],
            Xt
        )
    )

    forecasts = []

    for symbol,day,x in latest:
        probability = float(predict(bundle,[x])[0])
        sector,url,stamp = sources[symbol]

        forecasts.append({
            "symbol":symbol,
            "sector":sector,
            "as_of":day,
            "horizon_sessions":H,
            "probability_outperform":probability,
            "direction":(
                "outperform" if probability>=0.5
                else "underperform"
            ),
            "source":url,
            "benchmark_source":sources["^NSEI"][1],
            "fetched_at":stamp,
            "relative_return_20d":float(np.expm1(x[1]))
        })

    report = {
        "model":winner+" + sigmoid calibration",
        "target":"20-session relative adjusted-price return vs Nifty 50",
        "train_rows":len(train),
        "calibration_rows":len(cal),
        "validation_rows":len(validation),
        "test_rows":len(test),
        "calibration_start":a,
        "validation_start":b,
        "test_start":c,
        "validation_leaderboard":leaderboard,
        "held_out_metrics":final,
        "held_out_logistic":logistic,
        "held_out_baseline":baseline,
        "brier":final["brier"],
        "baseline_brier":baseline["brier"],
        "accuracy":final["accuracy"],
        "beats_constant_baseline":
            final["brier"]<baseline["brier"],
        "limitations":(
            "Selected current universe; overlapping outcomes; "
            "historical data revisions; price-only model. "
            "Existing data has previously been evaluated, "
            "so this is not a fresh independent external test."
        ),
        "forecasts":sorted(
            forecasts,key=lambda r:r["symbol"]
        )
    }

    output = DB.parent

    joblib.dump(bundle,output/"challenger.joblib")

    (output/"championship.json").write_text(
        json.dumps(report,indent=2),
        encoding="utf-8"
    )

    print("\n=== VALIDATION LEADERBOARD ===")

    for name,m in sorted(
        leaderboard.items(),
        key=lambda item:item[1]["brier"]
    ):
        print(
            name,
            "Brier:",round(m["brier"],5),
            "AUC:",round(m["roc_auc"],5)
        )

    print("\n=== SELECTED CHALLENGER ===")
    print(winner)

    print("\n=== HELD-OUT PERFORMANCE ===")
    print(json.dumps(final,indent=2))

    print("\n=== LOGISTIC COMPARISON ===")
    print(json.dumps(logistic,indent=2))

    print("\n=== CONSTANT BASELINE ===")
    print(json.dumps(baseline,indent=2))

    print("\nFORECASTS:",len(forecasts))
    print("EXISTING PRODUCTION FORECAST PRESERVED")

    return report


if __name__=="__main__":
    run()
