import datetime as dt
import json
import logging
import sqlite3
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
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from backend.market import DB

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "forecast_pro_cache"
CACHE.mkdir(parents=True, exist_ok=True)

H = 20

def universe():
    with sqlite3.connect(DB) as c:
        return dict(c.execute(
            "SELECT symbol,sector FROM sources"
        ).fetchall())

def fetch(symbol):
    path = CACHE / (symbol.replace("^","INDEX_")+".json")

    if path.exists():
        try:
            rows=json.loads(path.read_text())
            if len(rows)>250:
                return symbol,rows
        except (OSError, ValueError, TypeError) as exc:
            logging.getLogger(__name__).warning("Ignoring invalid cache for %s: %s", symbol, type(exc).__name__)

    try:
        url=(
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            +symbol
        )

        with httpx.Client(timeout=35) as client:
            response=client.get(
                url,
                params={
                    "range":"10y",
                    "interval":"1d"
                },
                headers={"User-Agent":"Mozilla/5.0"}
            )

            response.raise_for_status()

        r=response.json()["chart"]["result"][0]
        q=r["indicators"]["quote"][0]

        adjusted=r["indicators"].get(
            "adjclose",[{"adjclose":q["close"]}]
        )[0]["adjclose"]

        rows=[]

        for t,p,v in zip(
            r["timestamp"],
            adjusted,
            q["volume"]
        ):
            if p is None or p<=0:
                continue

            day=dt.datetime.fromtimestamp(
                t,dt.UTC
            ).date().isoformat()

            rows.append([day,float(p),float(v or 0)])

        if len(rows)>250:
            path.write_text(json.dumps(rows))
            return symbol,rows

    except Exception as e:
        print("Download fallback:",symbol,type(e).__name__,flush=True)

    with sqlite3.connect(DB) as c:
        raw=c.execute(
            """
            SELECT ts,adjusted,volume FROM prices
            WHERE symbol=? AND adjusted>0
            ORDER BY ts
            """,(symbol,)
        ).fetchall()

    rows=[
        [
            dt.datetime.fromtimestamp(
                t,dt.UTC
            ).date().isoformat(),
            float(p),
            float(v or 0)
        ]
        for t,p,v in raw
    ]

    return symbol,rows

def download():
    sectors=universe()
    sectors["^NSEI"]="Benchmark"

    result={}

    with ThreadPoolExecutor(max_workers=4) as pool:
        for i,(symbol,rows) in enumerate(
            pool.map(fetch,sectors),1
        ):
            result[symbol]=rows

            print(
                f"[{i}/{len(sectors)}] {symbol}: {len(rows)} sessions",
                flush=True
            )

    return sectors,result

def features(p,b,v,i):
    x=[]
    rel=p-b

    for w in [5,10,20,40,60,120,200]:
        x.extend([
            p[i]-p[i-w],
            b[i]-b[i-w],
            rel[i]-rel[i-w]
        ])

    for w in [10,20,60]:
        r=np.diff(p[i-w:i+1])
        m=np.diff(b[i-w:i+1])

        x.extend([
            np.std(r),
            np.std(m),
            np.std(r-m),
            np.mean(r<0),
            np.cov(r,m)[0,1]/max(np.var(m),1e-10)
        ])

    for w in [20,50,100,200]:
        window=p[i-w:i+1]

        x.extend([
            p[i]-np.mean(window),
            p[i]-np.max(window),
            p[i]-np.min(window),
            (p[i]-np.mean(window))/max(np.std(window),1e-8)
        ])

    for w in [10,20,60]:
        x.append(
            np.log1p(v[i])-np.log1p(
                np.mean(v[i-w:i+1])
            )
        )

    r=np.diff(p[i-14:i+1])
    gain=np.mean(np.maximum(r,0))
    loss=np.mean(np.maximum(-r,0))

    x.append(gain/max(gain+loss,1e-10))

    x.extend([
        float(b[i]>np.mean(b[i-200:i+1])),
        float(b[i]>np.mean(b[i-50:i+1])),
        b[i]-np.max(b[i-60:i+1]),
        np.std(np.diff(b[i-20:i+1]))
    ])

    return np.asarray(x,dtype=np.float32)

def dataset(sectors,data):
    benchmark={
        r[0]:r[1] for r in data["^NSEI"]
    }

    rows=[]
    latest={}

    for symbol,records in data.items():
        if symbol=="^NSEI":
            continue

        source={
            r[0]:(r[1],r[2]) for r in records
        }

        days=sorted(set(source)&set(benchmark))

        if len(days)<250:
            continue

        p=np.log(np.asarray([
            source[d][0] for d in days
        ]))

        b=np.log(np.asarray([
            benchmark[d] for d in days
        ]))

        v=np.asarray([
            source[d][1] for d in days
        ])

        rel=p-b

        # Sample every fifth session to reduce
        # overlapping observations and training cost.
        indices=sorted(set(
            list(range(200,len(days),5))
            +[len(days)-1]
        ))

        for i in indices:
            x=features(p,b,v,i)

            if not np.isfinite(x).all():
                continue

            outcome=(
                days[i+H] if i+H<len(days)
                else None
            )

            y=(
                int(rel[i+H]>rel[i])
                if outcome else None
            )

            rows.append({
                "date":days[i],
                "outcome":outcome,
                "symbol":symbol,
                "sector":sectors[symbol],
                "x":x,
                "y":y
            })

        print("Features prepared:",symbol,flush=True)

    # Same-date, same-sector relative features.
    # Only information available on the observation date.
    groups={}

    for r in rows:
        groups.setdefault(
            (r["date"],r["sector"]),[]
        ).append(r)

    for group in groups.values():
        values=np.asarray([
            [r["x"][2],r["x"][8],r["x"][14]]
            for r in group
        ])

        center=np.median(values,axis=0)

        for r,val in zip(group,values):
            r["x"]=np.concatenate([
                r["x"],
                val-center,
                np.asarray([len(group)],dtype=np.float32)
            ])

            latest[r["symbol"]]={
                "date":r["date"],
                "x":r["x"]
            }

    labeled=[
        r for r in rows if r["y"] is not None
    ]

    return labeled,latest

def xy(rows):
    return (
        np.stack([r["x"] for r in rows]),
        np.asarray([r["y"] for r in rows])
    )

def models():
    return {
        "Logistic Regression":
            make_pipeline(
                StandardScaler(),
                LogisticRegression(
                    C=0.05,max_iter=600
                )
            ),

        "Histogram Gradient Boosting":
            HistGradientBoostingClassifier(
                max_iter=100,
                max_leaf_nodes=15,
                min_samples_leaf=100,
                learning_rate=0.05,
                random_state=42
            ),

        "Extra Trees":
            ExtraTreesClassifier(
                n_estimators=100,
                max_depth=8,
                min_samples_leaf=60,
                n_jobs=2,
                random_state=42
            ),

        "Random Forest":
            RandomForestClassifier(
                n_estimators=100,
                max_depth=7,
                min_samples_leaf=80,
                n_jobs=2,
                random_state=42
            )
    }

def logits(model,x):
    p=np.clip(
        model.predict_proba(x)[:,1],
        1e-6,1-1e-6
    )

    return np.log(p/(1-p)).reshape(-1,1)

def probability(model,cal,x):
    return cal.predict_proba(
        logits(model,x)
    )[:,1]

def metrics(y,p):
    return {
        "brier":float(brier_score_loss(y,p)),
        "accuracy":float(accuracy_score(y,p>=0.5)),
        "auc":float(roc_auc_score(y,p)),
        "log_loss":float(log_loss(y,p))
    }

def evaluate(rows):
    dates=sorted({r["date"] for r in rows})

    splits=[
        (0.40,0.50,0.60,0.75),
        (0.55,0.65,0.75,0.85),
        (0.65,0.75,0.85,1.00)
    ]

    reports=[]
    bundle=None

    for fold,split in enumerate(splits,1):
        a,b,c,d=[
            dates[min(
                len(dates)-1,
                int(len(dates)*f)
            )]
            for f in split
        ]

        train=[r for r in rows if r["outcome"]<a]

        cal=[
            r for r in rows
            if r["date"]>=a and r["outcome"]<b
        ]

        val=[
            r for r in rows
            if r["date"]>=b and r["outcome"]<c
        ]

        test=[
            r for r in rows
            if r["date"]>=c and r["outcome"]<=d
        ]

        if min(map(len,[train,cal,val,test]))<100:
            continue

        xt,yt=xy(train)
        xc,yc=xy(cal)
        xv,yv=xy(val)
        xs,ys=xy(test)

        if any(
            len(np.unique(y))<2
            for y in [yt,yc,yv,ys]
        ):
            continue

        fitted={}
        validation={}
        predictions={}

        for name,model in models().items():
            print(
                f"Fold {fold}: training {name}",
                flush=True
            )

            model.fit(xt,yt)

            calibrator=LogisticRegression(
                max_iter=500
            )

            calibrator.fit(
                logits(model,xc),yc
            )

            fitted[name]=(model,calibrator)

            pv=probability(
                model,calibrator,xv
            )

            predictions[name]=pv

            validation[name]=float(
                brier_score_loss(yv,pv)
            )

        ranking=sorted(
            validation,key=validation.get
        )

        members=ranking[:2]

        ensemble=np.mean([
            predictions[n] for n in members
        ],axis=0)

        validation["Top-two ensemble"]=float(
            brier_score_loss(yv,ensemble)
        )

        # Include simple probability baselines
        # in validation-based model selection.
        base=float(np.mean(yt))

        validation["Constant baseline"]=float(
            brier_score_loss(
                yv,np.full(len(yv),base)
            )
        )

        recent=float(np.mean(yc))

        validation["Recent prevalence"]=float(
            brier_score_loss(
                yv,np.full(len(yv),recent)
            )
        )

        winner=min(
            validation,key=validation.get
        )

        if winner=="Top-two ensemble":
            selected=members

        elif winner in fitted:
            selected=[winner]

        else:
            selected=[]

        if selected:
            pv=np.mean([
                predictions[n] for n in selected
            ],axis=0)

            ps=np.mean([
                probability(*fitted[n],xs)
                for n in selected
            ],axis=0)

        else:
            constant=(
                recent if winner=="Recent prevalence"
                else base
            )

            pv=np.full(len(yv),constant)
            ps=np.full(len(ys),constant)

        # Choose abstention threshold using
        # validation data only.
        thresholds=[0.50,0.52,0.55,0.58,0.60,0.65]
        threshold=0.50
        best=-1

        for t in thresholds:
            mask=np.maximum(pv,1-pv)>=t

            if np.mean(mask)<0.25:
                continue

            acc=accuracy_score(
                yv[mask],pv[mask]>=0.5
            )

            if acc>best:
                best=acc
                threshold=t

        mask=np.maximum(ps,1-ps)>=threshold

        report={
            "fold":fold,
            "winner":winner,
            "members":selected,
            "train_rows":len(train),
            "calibration_rows":len(cal),
            "validation_rows":len(val),
            "test_rows":len(test),
            "test_start":c,
            "test_end":d,
            "validation_leaderboard":validation,
            "test":metrics(ys,ps),
            "baseline":metrics(
                ys,np.full(len(ys),base)
            ),
            "recent_baseline":metrics(
                ys,np.full(len(ys),recent)
            ),
            "confidence_threshold":threshold,
            "selective_coverage":float(np.mean(mask)),
            "selective_accuracy":(
                float(accuracy_score(
                    ys[mask],ps[mask]>=0.5
                )) if mask.any() else None
            )
        }

        reports.append(report)

        bundle={
            "winner":winner,
            "members":selected,
            "models":fitted,
            "constant":recent if winner=="Recent prevalence" else base,
            "confidence_threshold":threshold
        }

        print(json.dumps(report,indent=2),flush=True)

    if not reports:
        raise RuntimeError("No valid chronological folds")

    return reports,bundle

def run():
    sectors,data=download()

    rows,latest=dataset(sectors,data)

    folds,bundle=evaluate(rows)

    brier=float(np.mean([
        f["test"]["brier"] for f in folds
    ]))

    baseline=float(np.mean([
        f["baseline"]["brier"] for f in folds
    ]))

    report={
        "version":"Forecasting Pro V14.1",
        "companies":len(latest),
        "labeled_examples":len(rows),
        "features":len(rows[0]["x"]),
        "first_observation":min(r["date"] for r in rows),
        "last_observation":max(r["date"] for r in rows),
        "horizon_sessions":H,
        "folds":folds,
        "mean_brier":brier,
        "baseline_brier":baseline,
        "brier_skill":1-brier/baseline,
        "mean_accuracy":float(np.mean([
            f["test"]["accuracy"] for f in folds
        ])),
        "mean_auc":float(np.mean([
            f["test"]["auc"] for f in folds
        ])),
        "beats_baseline":brier<baseline,
        "production_model_changed":False,
        "limitations":[
            "Current-universe survivorship bias.",
            "Five-session sampling still permits overlapping outcomes.",
            "Historical data availability varies by company.",
            "Previously examined historical periods are not independent external validation.",
            "Experimental model is not deployed."
        ]
    }

    bundle["latest"]=latest

    joblib.dump(
        bundle,
        ROOT/"data"/"forecast_pro.joblib"
    )

    (ROOT/"data"/"forecast_pro_report.json").write_text(
        json.dumps(report,indent=2),
        encoding="utf-8"
    )

    print("\n=== FORECASTING PRO FINAL REPORT ===")
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    run()
