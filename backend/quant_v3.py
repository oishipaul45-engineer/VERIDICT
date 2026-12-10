import datetime as dt
import json
import logging
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import joblib
import numpy as np
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from backend.championship import calibrated, metrics, raw_probability
from backend.market import DB, UNIVERSE

ROOT = Path(__file__).resolve().parents[1] / "data"
CACHE = ROOT / "quant_v3_cache"
CACHE.mkdir(exist_ok=True)

H = 20

# Import must work before the market database is initialized.
# CI and fresh installations may not yet contain the sources table.
SYMBOLS = sorted(UNIVERSE)

if DB.is_file():
    try:
        with sqlite3.connect(DB) as c:
            stored = [
                row[0] for row in
                c.execute("SELECT symbol FROM sources")
            ]
            if stored:
                SYMBOLS = stored
    except sqlite3.OperationalError as exc:
        if "no such table: sources" not in str(exc):
            raise

def download(symbol):
    path = CACHE / (
        symbol.replace("^","INDEX_") + ".json"
    )

    if path.exists():
        try:
            cached = json.loads(path.read_text())
            if len(cached) >= 250:
                return symbol,cached
        except (OSError, ValueError, TypeError) as exc:
            logging.getLogger(__name__).warning("Ignoring invalid cache for %s: %s", symbol, type(exc).__name__)

    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + symbol
    )

    for attempt in range(3):
        try:
            r = httpx.get(
                url,
                params={
                    "range":"10y",
                    "interval":"1d",
                    "events":"history"
                },
                headers={"User-Agent":"Mozilla/5.0"},
                timeout=35
            )

            r.raise_for_status()

            result = r.json()["chart"]["result"][0]
            q = result["indicators"]["quote"][0]

            adjusted = result["indicators"].get(
                "adjclose",[{"adjclose":q["close"]}]
            )[0]["adjclose"]

            records = []

            for i,t in enumerate(result["timestamp"]):
                p = adjusted[i]
                v = q["volume"][i]

                if p is None or p<=0:
                    continue

                day = dt.datetime.fromtimestamp(
                    t,dt.UTC
                ).date().isoformat()

                records.append([
                    day,float(p),float(v or 0)
                ])

            if len(records)<250:
                raise ValueError("Insufficient history")

            path.write_text(json.dumps(records))

            print(
                "DOWNLOADED",symbol,len(records),
                flush=True
            )

            return symbol,records

        except Exception as e:
            print(
                "RETRY",symbol,type(e).__name__,
                flush=True
            )
            time.sleep(2*(attempt+1))

    return symbol,[]


def features(p,b,v,i):
    lp = np.log(p)
    lb = np.log(b)
    rel = lp-lb

    x = []

    for k in (5,10,20,40,60,120,200):
        x.extend([
            lp[i]-lp[i-k],
            lb[i]-lb[i-k],
            rel[i]-rel[i-k]
        ])

    for k in (10,20,60):
        rp = np.diff(lp[i-k:i+1])
        rb = np.diff(lb[i-k:i+1])

        x.extend([
            np.std(rp),
            np.std(rb),
            np.std(rp-rb),
            np.mean(rp<0),
            np.cov(rp,rb)[0,1] /
                max(np.var(rb,ddof=1),1e-10)
        ])

    for k in (20,50,100,200):
        window = p[i-k+1:i+1]

        x.extend([
            p[i]/np.mean(window)-1,
            p[i]/np.max(window)-1
        ])

    for k in (10,20,60):
        window = v[i-k+1:i+1]

        x.append(
            np.log1p(v[i]) -
            np.log1p(np.mean(window))
        )

    changes = np.diff(p[i-14:i+1])
    gain = np.mean(np.maximum(changes,0))
    loss = np.mean(np.maximum(-changes,0))

    x.append(
        gain/max(gain+loss,1e-10)
    )

    x.extend([
        float(b[i]>np.mean(b[i-199:i+1])),
        float(b[i]>np.mean(b[i-49:i+1])),
        b[i]/np.max(b[i-59:i+1])-1
    ])

    return np.nan_to_num(
        np.array(x,dtype=float),
        nan=0,posinf=0,neginf=0
    )


def build_dataset(data):
    benchmark = {
        d:(p,v)
        for d,p,v in data["^NSEI"]
    }

    rows = []
    latest = {}

    for symbol,records in data.items():
        if symbol=="^NSEI" or not records:
            continue

        company = {
            d:(p,v) for d,p,v in records
        }

        dates = sorted(
            company.keys() & benchmark.keys()
        )

        p = np.array([
            company[d][0] for d in dates
        ])

        v = np.array([
            company[d][1] for d in dates
        ])

        b = np.array([
            benchmark[d][0] for d in dates
        ])

        for i in range(200,len(dates)):
            x = features(p,b,v,i)

            if i+H<len(dates):
                target = int(
                    p[i+H]/p[i] >
                    b[i+H]/b[i]
                )

                rows.append((
                    dates[i],
                    dates[i+H],
                    x,
                    target
                ))

            if i==len(dates)-1:
                latest[symbol] = {
                    "date":dates[i],
                    "features":x.tolist()
                }

    return rows,latest


def candidates():
    models = {
        "Logistic Regression":make_pipeline(
            StandardScaler(),
            LogisticRegression(
                max_iter=1500,C=0.1
            )
        ),
        "Random Forest":RandomForestClassifier(
            n_estimators=180,
            max_depth=6,
            min_samples_leaf=80,
            random_state=42,
            n_jobs=1
        ),
        "Extra Trees":ExtraTreesClassifier(
            n_estimators=180,
            max_depth=7,
            min_samples_leaf=80,
            random_state=42,
            n_jobs=1
        ),
        "Histogram Gradient Boosting":
            HistGradientBoostingClassifier(
                max_iter=120,
                max_leaf_nodes=15,
                learning_rate=0.04,
                min_samples_leaf=80,
                random_state=42
            )
    }

    try:
        from xgboost import XGBClassifier

        models["XGBoost"] = XGBClassifier(
            n_estimators=160,
            max_depth=3,
            learning_rate=0.035,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=5,
            tree_method="hist",
            n_jobs=1,
            random_state=42
        )

    except (ImportError, OSError):
        print("XGBoost unavailable")

    try:
        from lightgbm import LGBMClassifier

        models["LightGBM"] = LGBMClassifier(
            n_estimators=160,
            num_leaves=15,
            max_depth=4,
            learning_rate=0.035,
            min_child_samples=100,
            reg_lambda=5,
            verbosity=-1,
            n_jobs=1,
            random_state=42
        )

    except (ImportError, OSError):
        print("LightGBM unavailable")

    return models


def xy(rows):
    return (
        np.array([r[2] for r in rows]),
        np.array([r[3] for r in rows])
    )


def evaluate_fold(rows,days,fractions):
    a,b,c,d = [
        days[min(int(len(days)*q),len(days)-1)]
        for q in fractions
    ]

    train = [r for r in rows if r[1]<a]

    cal = [
        r for r in rows
        if r[0]>=a and r[1]<b
    ]

    val = [
        r for r in rows
        if r[0]>=b and r[1]<c
    ]

    test = [
        r for r in rows
        if r[0]>=c and r[1]<=d
    ]

    for part in (train,cal,val,test):
        if len(part)<100 or len({r[3] for r in part})<2:
            raise RuntimeError("Insufficient fold data")

    X,y = xy(train)
    Xc,yc = xy(cal)
    Xv,yv = xy(val)
    Xt,yt = xy(test)

    models = candidates()
    calibrators = {}
    predictions = {}
    leaderboard = {}

    for name,model in models.items():
        print("TRAINING",name,flush=True)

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

    leaderboard["Ensemble"] = metrics(
        yv,np.mean(list(predictions.values()),axis=0)
    )

    winner = min(
        leaderboard,
        key=lambda n:leaderboard[n]["brier"]
    )

    members = (
        list(models)
        if winner=="Ensemble"
        else [winner]
    )

    test_prob = np.mean([
        calibrated(
            models[n],calibrators[n],Xt
        )
        for n in members
    ],axis=0)

    base = float(np.mean(y))

    result = {
        "winner":winner,
        "train_rows":len(train),
        "calibration_rows":len(cal),
        "validation_rows":len(val),
        "test_rows":len(test),
        "test_start":c,
        "test_end":d,
        "validation":leaderboard,
        "test":metrics(yt,test_prob),
        "baseline":metrics(
            yt,np.full(len(yt),base)
        )
    }

    bundle = {
        "models":models,
        "calibrators":calibrators,
        "members":members,
        "winner":winner,
        "feature_min":X.min(axis=0),
        "feature_max":X.max(axis=0)
    }

    print(
        "FOLD WINNER",winner,
        "BRIER",result["test"]["brier"],
        "BASELINE",result["baseline"]["brier"],
        flush=True
    )

    return result,bundle


def run():
    with ThreadPoolExecutor(max_workers=3) as pool:
        data = dict(pool.map(download,SYMBOLS))

    data = {
        s:r for s,r in data.items() if r
    }

    if "^NSEI" not in data:
        raise RuntimeError("Benchmark unavailable")

    if len(data)<16:
        raise RuntimeError(
            "Too few companies downloaded"
        )

    rows,latest = build_dataset(data)

    days = sorted({
        r[0] for r in rows
    })

    print("\n=== DATASET ===")
    print("SYMBOLS:",len(data))
    print("ROWS:",len(rows))
    print("FEATURES:",len(rows[0][2]))
    print("START:",days[0])
    print("END:",days[-1])

    results = []

    for fractions in [
        (0.35,0.45,0.55,0.70),
        (0.50,0.60,0.70,0.85),
        (0.65,0.75,0.85,1.00)
    ]:
        result,bundle = evaluate_fold(
            rows,days,fractions
        )

        results.append(result)

    brier = float(np.mean([
        r["test"]["brier"] for r in results
    ]))

    baseline = float(np.mean([
        r["baseline"]["brier"] for r in results
    ]))

    accuracy = float(np.mean([
        r["test"]["accuracy"] for r in results
    ]))

    bundle["latest"] = latest

    joblib.dump(
        bundle,ROOT/"quant_v3.joblib"
    )

    report = {
        "model":bundle["winner"],
        "symbols":len(data),
        "training_examples":len(rows),
        "features":len(rows[0][2]),
        "history_start":days[0],
        "history_end":days[-1],
        "walk_forward_folds":results,
        "mean_brier":brier,
        "mean_baseline_brier":baseline,
        "mean_accuracy":accuracy,
        "brier_skill_score":1-brier/baseline,
        "beats_baseline":brier<baseline,
        "production_model_changed":False,
        "limitations":[
            "Current-company universe introduces survivorship bias.",
            "Overlapping 20-session outcomes are correlated.",
            "Previously examined historical data is not an independent external test.",
            "Price and volume features do not capture all market events."
        ]
    }

    (ROOT/"quant_v3_report.json").write_text(
        json.dumps(report,indent=2),
        encoding="utf-8"
    )

    print("\n=== QUANT V3 FINAL RESULTS ===")
    print("MODEL:",bundle["winner"])
    print("FEATURES:",report["features"])
    print("EXAMPLES:",len(rows))
    print("MEAN ACCURACY:",round(accuracy*100,2))
    print("MEAN BRIER:",round(brier,6))
    print("BASELINE BRIER:",round(baseline,6))
    print("BEATS BASELINE:",brier<baseline)
    print("PRODUCTION MODEL PRESERVED")


if __name__=="__main__":
    run()
