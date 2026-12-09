import json
import sqlite3
import datetime as dt
from pathlib import Path

import numpy as np
import joblib

from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    brier_score_loss,
    accuracy_score,
    roc_auc_score,
    log_loss
)

from backend.market import DB

ROOT=Path(__file__).resolve().parent.parent
H=20

def read_prices():
    data={}

    with sqlite3.connect(DB) as conn:
        rows=conn.execute("""
            SELECT symbol,ts,adjusted
            FROM prices
            WHERE adjusted>0
            ORDER BY symbol,ts
        """)

        for symbol,ts,price in rows:
            day=dt.datetime.fromtimestamp(
                ts,dt.timezone.utc
            ).date().isoformat()

            data.setdefault(symbol,{})[day]=float(price)

    return data

def dataset():
    data=read_prices()
    benchmark=data.pop("^NSEI")

    rows=[]
    latest={}

    for symbol,prices in data.items():
        days=sorted(
            set(prices)&set(benchmark)
        )

        if len(days)<160:
            continue

        p=np.log([
            prices[d] for d in days
        ])

        b=np.log([
            benchmark[d] for d in days
        ])

        rel=p-b

        for i in range(120,len(days)):
            x=[]

            for w in [5,10,20,40,60,120]:
                x.extend([
                    p[i]-p[i-w],
                    b[i]-b[i-w],
                    rel[i]-rel[i-w]
                ])

            for w in [10,20,60]:
                stock_returns=np.diff(
                    p[i-w:i+1]
                )

                market_returns=np.diff(
                    b[i-w:i+1]
                )

                x.extend([
                    float(np.std(stock_returns)),
                    float(np.std(market_returns)),
                    float(np.std(
                        stock_returns-market_returns
                    )),
                    float(np.mean(stock_returns<0))
                ])

            for w in [20,60,120]:
                x.extend([
                    p[i]-np.mean(p[i-w:i+1]),
                    p[i]-np.max(p[i-w:i+1])
                ])

            x=np.asarray(x,dtype=float)

            if not np.isfinite(x).all():
                continue

            latest[symbol]={
                "date":days[i],
                "features":x
            }

            if i+H<len(days):
                rows.append((
                    days[i],
                    days[i+H],
                    symbol,
                    x,
                    int(rel[i+H]>rel[i])
                ))

    return rows,latest

def xy(rows):
    return (
        np.stack([r[3] for r in rows]),
        np.asarray([r[4] for r in rows])
    )

def candidates():
    return {
        "Logistic regression":
            make_pipeline(
                StandardScaler(),
                LogisticRegression(
                    max_iter=1000,
                    C=0.1
                )
            ),
        "Histogram gradient boosting":
            HistGradientBoostingClassifier(
                max_iter=100,
                max_leaf_nodes=15,
                learning_rate=0.05,
                min_samples_leaf=100,
                random_state=42
            )
    }

def raw_logit(model,x):
    p=np.clip(
        model.predict_proba(x)[:,1],
        1e-6,1-1e-6
    )

    return np.log(
        p/(1-p)
    ).reshape(-1,1)

def metrics(y,p):
    return {
        "brier":float(brier_score_loss(y,p)),
        "accuracy":float(
            accuracy_score(y,p>=0.5)
        ),
        "auc":float(roc_auc_score(y,p)),
        "log_loss":float(log_loss(y,p))
    }

def run():
    rows,latest=dataset()

    dates=sorted({
        r[0] for r in rows
    })

    folds=[]

    splits=[
        (0.35,0.45,0.55,0.70),
        (0.50,0.60,0.70,0.85),
        (0.65,0.75,0.85,1.00)
    ]

    for number,split in enumerate(splits,1):
        a,b,c,d=[
            dates[min(
                len(dates)-1,
                int(len(dates)*f)
            )]
            for f in split
        ]

        train=[
            r for r in rows
            if r[1]<a
        ]

        calibration=[
            r for r in rows
            if r[0]>=a and r[1]<b
        ]

        validation=[
            r for r in rows
            if r[0]>=b and r[1]<c
        ]

        test=[
            r for r in rows
            if r[0]>=c and r[1]<=d
        ]

        if min(map(len,[
            train,calibration,validation,test
        ]))<100:
            print("Skipping insufficient fold",number)
            continue

        xt,yt=xy(train)
        xc,yc=xy(calibration)
        xv,yv=xy(validation)
        xs,ys=xy(test)

        if any(
            len(np.unique(y))<2
            for y in [yt,yc,yv,ys]
        ):
            continue

        models={}

        for name,model in candidates().items():
            model.fit(xt,yt)

            calibrator=LogisticRegression(
                max_iter=500
            )

            calibrator.fit(
                raw_logit(model,xc),yc
            )

            pv=calibrator.predict_proba(
                raw_logit(model,xv)
            )[:,1]

            models[name]=(
                model,
                calibrator,
                float(brier_score_loss(yv,pv))
            )

        winner=min(
            models,
            key=lambda n:models[n][2]
        )

        model,calibrator,val_brier=models[winner]

        ps=calibrator.predict_proba(
            raw_logit(model,xs)
        )[:,1]

        baseline=np.full(
            len(ys),float(np.mean(yt))
        )

        result={
            "fold":number,
            "winner":winner,
            "train_rows":len(train),
            "calibration_rows":len(calibration),
            "validation_rows":len(validation),
            "test_rows":len(test),
            "test_start":c,
            "test_end":d,
            "validation_brier":val_brier,
            "test":metrics(ys,ps),
            "baseline":metrics(ys,baseline)
        }

        folds.append(result)

        print(json.dumps(result,indent=2))

        joblib.dump({
            "model":model,
            "calibrator":calibrator,
            "winner":winner,
            "latest":latest
        },ROOT/"data"/"expanded_challenger.joblib")

    if not folds:
        raise RuntimeError(
            "Insufficient data for chronological validation"
        )

    mean_brier=float(np.mean([
        f["test"]["brier"] for f in folds
    ]))

    baseline_brier=float(np.mean([
        f["baseline"]["brier"] for f in folds
    ]))

    report={
        "companies":len(latest),
        "labeled_examples":len(rows),
        "features":len(rows[0][3]),
        "horizon_sessions":H,
        "folds":folds,
        "mean_brier":mean_brier,
        "baseline_brier":baseline_brier,
        "brier_skill":1-mean_brier/baseline_brier,
        "beats_baseline":mean_brier<baseline_brier,
        "production_model_changed":False,
        "limitations":[
            "Current-universe survivorship bias.",
            "Historical daily price data only.",
            "Overlapping forecast outcomes.",
            "No independent external validation.",
            "Experimental model not deployed."
        ]
    }

    path=ROOT/"data"/"expanded_validation.json"

    path.write_text(
        json.dumps(report,indent=2),
        encoding="utf-8"
    )

    print("\n=== EXPANDED MODEL REPORT ===")
    print(json.dumps(report,indent=2))

    return report

if __name__=="__main__":
    run()
