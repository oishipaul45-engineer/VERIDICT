import json
from pathlib import Path

import numpy as np
import joblib

from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import (
    brier_score_loss,
    accuracy_score,
    roc_auc_score,
    log_loss
)

from backend.forecast_pro import (
    universe,
    dataset,
    CACHE
)

ROOT = Path(__file__).resolve().parent.parent

def load_cached():
    sectors = universe()
    sectors["^NSEI"] = "Benchmark"

    data = {}

    for symbol in sectors:
        path = CACHE / (
            symbol.replace("^", "INDEX_") + ".json"
        )

        if path.exists():
            data[symbol] = json.loads(
                path.read_text(encoding="utf-8")
            )

    if "^NSEI" not in data:
        raise RuntimeError("Benchmark cache missing")

    print("Cached market symbols:", len(data), flush=True)

    return sectors, data

def enrich(rows):
    groups = {}

    for row in rows:
        groups.setdefault(row["date"], []).append(row)

    for group in groups.values():
        values = np.stack([
            r["x"][[2, 5, 8, 11, 14, 17, 20]]
            for r in group
        ])

        ranks = np.zeros_like(values)

        for j in range(values.shape[1]):
            column = values[:, j]

            for i, value in enumerate(column):
                ranks[i, j] = (
                    np.sum(column < value)
                    + 0.5 * np.sum(column == value)
                ) / len(column)

        for i, row in enumerate(group):
            x = row["x"]

            regime = np.asarray([
                float(x[13] > 0),
                float(x[19] > 0),
                float(x[13] > 0 and x[19] > 0),
                float(x[13] < 0 and x[19] < 0)
            ])

            row["x"] = np.concatenate([
                x,
                ranks[i],
                regime
            ]).astype(np.float32)

    return rows

def xy(rows):
    return (
        np.stack([r["x"] for r in rows]),
        np.asarray([r["y"] for r in rows])
    )

def recency_weights(rows, half_life):
    dates = np.asarray([
        np.datetime64(r["date"], "D")
        for r in rows
    ])

    age = (
        dates.max() - dates
    ).astype("timedelta64[D]").astype(float)

    weights = np.exp(
        -np.log(2) * age / half_life
    )

    return weights / weights.mean()

def raw_logit(p):
    p = np.clip(p, 1e-6, 1-1e-6)

    return np.log(
        p / (1-p)
    ).reshape(-1, 1)

def calibrated(model, scaler, calibrator, x):
    if scaler is not None:
        x = scaler.transform(x)

    p = model.predict_proba(x)[:, 1]

    return calibrator.predict_proba(
        raw_logit(p)
    )[:, 1]

def fit_model(name, train, calibration):
    xt, yt = xy(train)
    xc, yc = xy(calibration)

    scaler = None

    if name == "Unweighted logistic":
        weights = np.ones(len(yt))

    elif name == "Adaptive logistic 180D":
        weights = recency_weights(train, 180)

    elif name == "Adaptive logistic 365D":
        weights = recency_weights(train, 365)

    elif name == "Adaptive boosting 365D":
        weights = recency_weights(train, 365)

    else:
        raise ValueError(name)

    if "logistic" in name.lower():
        scaler = StandardScaler()

        scaler.fit(
            xt,
            sample_weight=weights
        )

        model = LogisticRegression(
            C=0.05,
            max_iter=600
        )

        model.fit(
            scaler.transform(xt),
            yt,
            sample_weight=weights
        )

        raw = model.predict_proba(
            scaler.transform(xc)
        )[:, 1]

    else:
        model = HistGradientBoostingClassifier(
            max_iter=80,
            max_leaf_nodes=15,
            min_samples_leaf=100,
            learning_rate=0.04,
            l2_regularization=2.0,
            random_state=42
        )

        model.fit(
            xt,
            yt,
            sample_weight=weights
        )

        raw = model.predict_proba(xc)[:, 1]

    calibrator = LogisticRegression(
        C=0.1,
        max_iter=500
    )

    calibrator.fit(
        raw_logit(raw),
        yc
    )

    return model, scaler, calibrator

def metrics(y, p):
    return {
        "brier": float(brier_score_loss(y, p)),
        "accuracy": float(
            accuracy_score(y, p >= 0.5)
        ),
        "auc": float(roc_auc_score(y, p)),
        "log_loss": float(log_loss(y, p))
    }

def ece(y, p):
    result = 0.0

    for lo in np.arange(0, 1, 0.1):
        hi = lo + 0.1

        mask = (
            (p >= lo) &
            (p < hi if hi < 0.999 else p <= 1)
        )

        if mask.any():
            result += np.mean(mask) * abs(
                np.mean(y[mask]) -
                np.mean(p[mask])
            )

    return float(result)

def sector_prior(train, target):
    totals = {}

    global_prior = float(
        np.mean([r["y"] for r in train])
    )

    for row in train:
        s = row["sector"]

        if s not in totals:
            totals[s] = [0, 0]

        totals[s][0] += row["y"]
        totals[s][1] += 1

    result = []

    for row in target:
        positives, count = totals.get(
            row["sector"], [0, 0]
        )

        result.append(
            (positives + 100 * global_prior) /
            (count + 100)
        )

    return np.asarray(result)

def evaluate(rows):
    dates = sorted({
        r["date"] for r in rows
    })

    # Identical chronological observations
    # for every candidate within each fold.
    splits = [
        (0.40, 0.50, 0.60, 0.75),
        (0.55, 0.65, 0.75, 0.85),
        (0.65, 0.75, 0.85, 1.00)
    ]

    names = [
        "Unweighted logistic",
        "Adaptive logistic 180D",
        "Adaptive logistic 365D",
        "Adaptive boosting 365D"
    ]

    reports = []
    bundle = None

    for fold, split in enumerate(splits, 1):
        a, b, c, d = [
            dates[min(
                len(dates)-1,
                int(len(dates)*f)
            )]
            for f in split
        ]

        train = [
            r for r in rows
            if r["outcome"] < a
        ]

        cal = [
            r for r in rows
            if r["date"] >= a
            and r["outcome"] < b
        ]

        val = [
            r for r in rows
            if r["date"] >= b
            and r["outcome"] < c
        ]

        test = [
            r for r in rows
            if r["date"] >= c
            and r["outcome"] <= d
        ]

        if min(map(len, [train,cal,val,test])) < 100:
            continue

        xt, yt = xy(train)
        xc, yc = xy(cal)
        xv, yv = xy(val)
        xs, ys = xy(test)

        if any(
            len(np.unique(y)) < 2
            for y in [yt,yc,yv,ys]
        ):
            continue

        print(
            "\n=== FOLD", fold, "===",
            flush=True
        )

        fitted = {}
        vp = {}
        tp = {}

        base = float(np.mean(yt))
        recent = float(np.mean(yc))

        vp["Constant baseline"] = np.full(
            len(yv), base
        )

        tp["Constant baseline"] = np.full(
            len(ys), base
        )

        vp["Recent baseline"] = np.full(
            len(yv), recent
        )

        tp["Recent baseline"] = np.full(
            len(ys), recent
        )

        vp["Sector baseline"] = sector_prior(
            train, val
        )

        tp["Sector baseline"] = sector_prior(
            train, test
        )

        for name in names:
            print("Training:", name, flush=True)

            fitted[name] = fit_model(
                name, train, cal
            )

            vp[name] = calibrated(
                *fitted[name], xv
            )

            tp[name] = calibrated(
                *fitted[name], xs
            )

        ranking = sorted(
            names,
            key=lambda n: brier_score_loss(
                yv, vp[n]
            )
        )

        top = ranking[:2]

        vp["Adaptive ensemble"] = np.mean([
            vp[n] for n in top
        ], axis=0)

        tp["Adaptive ensemble"] = np.mean([
            tp[n] for n in top
        ], axis=0)

        # Shrink uncertain ML estimates towards
        # a sector-level historical prior.
        vp["Conservative ensemble"] = (
            0.5 * vp["Adaptive ensemble"]
            + 0.5 * vp["Sector baseline"]
        )

        tp["Conservative ensemble"] = (
            0.5 * tp["Adaptive ensemble"]
            + 0.5 * tp["Sector baseline"]
        )

        leaderboard = {
            name: float(
                brier_score_loss(yv, p)
            )
            for name, p in vp.items()
        }

        winner = min(
            leaderboard,
            key=leaderboard.get
        )

        p = tp[winner]

        baseline_names = [
            "Constant baseline",
            "Recent baseline",
            "Sector baseline"
        ]

        strongest_baseline = min(
            baseline_names,
            key=leaderboard.get
        )

        # Abstention selected using validation only.
        threshold = 0.5
        best_accuracy = -1

        for t in [0.5,0.52,0.55,0.58,0.60,0.65]:
            mask = (
                np.maximum(
                    vp[winner],
                    1-vp[winner]
                ) >= t
            )

            if mask.mean() < 0.25:
                continue

            acc = accuracy_score(
                yv[mask],
                vp[winner][mask] >= 0.5
            )

            if acc > best_accuracy:
                best_accuracy = acc
                threshold = t

        mask = np.maximum(p,1-p) >= threshold

        # Baseline-only results are not treated
        # as company-specific actionable signals.
        if winner in baseline_names:
            mask = np.zeros(len(p), dtype=bool)

        result = {
            "fold": fold,
            "winner": winner,
            "strongest_validation_baseline":
                strongest_baseline,
            "train_rows": len(train),
            "calibration_rows": len(cal),
            "validation_rows": len(val),
            "test_rows": len(test),
            "test_start": c,
            "test_end": d,
            "validation_leaderboard": leaderboard,
            "test": metrics(ys,p),
            "constant_baseline": metrics(
                ys,tp["Constant baseline"]
            ),
            "selected_baseline": metrics(
                ys,tp[strongest_baseline]
            ),
            "calibration_error": ece(ys,p),
            "confidence_threshold": threshold,
            "selective_coverage": float(mask.mean()),
            "selective_accuracy": (
                float(accuracy_score(
                    ys[mask],p[mask]>=0.5
                )) if mask.any() else None
            ),
            "candidate_test_metrics": {
                name: metrics(ys, pred)
                for name,pred in tp.items()
            }
        }

        reports.append(result)

        bundle = {
            "winner": winner,
            "models": fitted,
            "ensemble_members": top,
            "confidence_threshold": threshold,
            "constant_prior": base,
            "recent_prior": recent
        }

        print(
            json.dumps(result,indent=2),
            flush=True
        )

    if not reports:
        raise RuntimeError("No valid folds")

    return reports,bundle

def run():
    sectors,data = load_cached()

    rows,latest = dataset(sectors,data)

    print(
        "Preparing cross-sectional features",
        flush=True
    )

    rows = enrich(rows)

    folds,bundle = evaluate(rows)

    brier = float(np.mean([
        f["test"]["brier"] for f in folds
    ]))

    baseline = float(np.mean([
        f["constant_baseline"]["brier"]
        for f in folds
    ]))

    strong_baseline = float(np.mean([
        f["selected_baseline"]["brier"]
        for f in folds
    ]))

    accuracy = float(np.mean([
        f["test"]["accuracy"] for f in folds
    ]))

    auc = float(np.mean([
        f["test"]["auc"] for f in folds
    ]))

    wins = sum(
        f["test"]["brier"]
        < f["selected_baseline"]["brier"]
        for f in folds
    )

    screening_passed = (
        len(folds) == 3
        and brier < baseline
        and brier < strong_baseline
        and wins >= 2
        and auc > 0.52
        and folds[-1]["test"]["brier"]
            < folds[-1]["selected_baseline"]["brier"]
    )

    report = {
        "version": "V14.2 Adaptive Forecasting",
        "companies": len(latest),
        "labeled_examples": len(rows),
        "features": len(rows[0]["x"]),
        "horizon_sessions": 20,
        "folds": folds,
        "mean_brier": brier,
        "constant_baseline_brier": baseline,
        "selected_baseline_brier": strong_baseline,
        "brier_skill": 1-brier/baseline,
        "skill_against_selected_baseline":
            1-brier/strong_baseline,
        "mean_accuracy": accuracy,
        "mean_auc": auc,
        "mean_calibration_error": float(np.mean([
            f["calibration_error"] for f in folds
        ])),
        "folds_beating_selected_baseline": wins,
        "research_screening_passed": screening_passed,
        "promotion_approved": False,
        "production_model_changed": False,
        "decision": (
            "Eligible for further independent validation"
            if screening_passed
            else "Reject challenger; retain production"
        ),
        "limitations": [
            "Price and volume features only.",
            "Current-universe survivorship bias.",
            "Historical test periods reused during research.",
            "Cross-sectional ranks use sampled same-day peers.",
            "No independent prospective validation.",
            "No automatic production promotion."
        ]
    }

    joblib.dump(
        bundle,
        ROOT/"data"/"adaptive_v142.joblib"
    )

    (ROOT/"data"/"adaptive_v142_report.json").write_text(
        json.dumps(report,indent=2),
        encoding="utf-8"
    )

    print("\n=== ADAPTIVE FINAL REPORT ===")
    print(json.dumps(report,indent=2))

if __name__ == "__main__":
    run()
