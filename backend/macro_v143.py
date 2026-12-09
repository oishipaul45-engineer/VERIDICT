import json
import csv
import bisect
import datetime as dt
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import httpx
import joblib

from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    brier_score_loss,
    accuracy_score,
    roc_auc_score,
    log_loss
)

from backend.adaptive_v142 import load_cached
from backend.forecast_pro import dataset

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "macro_v143_cache"
CACHE.mkdir(parents=True, exist_ok=True)

MACRO = {
    "oil": "CL=F",
    "gold": "GC=F",
    "usd_inr": "INR=X",
    "sp500": "^GSPC",
    "vix": "^VIX",
    "us_yield": "^TNX"
}

def download_macro(item):
    name, symbol = item
    path = CACHE / (name + ".json")

    if path.exists():
        obj = json.loads(path.read_text(encoding="utf-8"))
        if len(obj["rows"]) > 250:
            return name, obj

    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + symbol
    )

    for attempt in range(2):
        try:
            with httpx.Client(timeout=30) as client:
                response = client.get(
                    url,
                    params={
                        "range": "10y",
                        "interval": "1d"
                    },
                    headers={"User-Agent": "Mozilla/5.0"}
                )

                response.raise_for_status()

            result = response.json()["chart"]["result"][0]
            prices = result["indicators"]["quote"][0]["close"]

            rows = []

            for ts, price in zip(result["timestamp"], prices):
                if price is None or not np.isfinite(price):
                    continue

                date = dt.datetime.fromtimestamp(
                    ts, dt.timezone.utc
                ).date().isoformat()

                rows.append([date, float(price)])

            if len(rows) < 250:
                raise RuntimeError("Insufficient history")

            obj = {
                "name": name,
                "symbol": symbol,
                "source": str(response.url),
                "rows": rows
            }

            path.write_text(
                json.dumps(obj),
                encoding="utf-8"
            )

            print(
                name, ":", len(rows), "observations",
                flush=True
            )

            return name, obj

        except Exception as e:
            print(
                name, "attempt", attempt + 1,
                type(e).__name__, flush=True
            )

    return name, None

def macro_data():
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(pool.map(
            download_macro, MACRO.items()
        ))

    valid = {
        k: v for k, v in results.items()
        if v is not None
    }

    if len(valid) < 4:
        raise RuntimeError(
            "Fewer than four macroeconomic series available"
        )

    return valid

def fundamentals():
    path = DATA / "fundamentals_point_in_time.csv"

    if not path.exists():
        with path.open(
            "w", encoding="utf-8", newline=""
        ) as f:
            writer = csv.writer(f)

            writer.writerow([
                "symbol",
                "published_at",
                "period_end",
                "revenue_growth_yoy",
                "eps_growth_yoy",
                "operating_margin",
                "debt_to_equity",
                "source_url"
            ])

    result = {}

    with path.open(
        encoding="utf-8-sig", newline=""
    ) as f:
        for row in csv.DictReader(f):
            try:
                published = dt.datetime.fromisoformat(
                    row["published_at"].replace("Z", "+00:00")
                ).date()

                period = dt.date.fromisoformat(
                    row["period_end"]
                )

                if period > published:
                    continue

                if not row["source_url"].startswith("https://"):
                    continue

                values = [
                    float(row[k]) for k in [
                        "revenue_growth_yoy",
                        "eps_growth_yoy",
                        "operating_margin",
                        "debt_to_equity"
                    ]
                ]

                if not np.isfinite(values).all():
                    continue

                result.setdefault(
                    row["symbol"], []
                ).append((
                    published.isoformat(),
                    values,
                    row["source_url"]
                ))

            except (ValueError, KeyError, TypeError):
                continue

    for rows in result.values():
        rows.sort(key=lambda r: r[0])

    return result

def prepare_macro(data):
    prepared = {}

    for name, obj in data.items():
        records = sorted(
            dict(obj["rows"]).items()
        )

        prepared[name] = (
            [r[0] for r in records],
            np.asarray([r[1] for r in records])
        )

    return prepared

def macro_features(prepared, day):
    # Conservative availability lag:
    # exclude same-day and previous-day observations.
    cutoff = (
        dt.date.fromisoformat(day)
        - dt.timedelta(days=2)
    ).isoformat()

    x = []

    for name in sorted(prepared):
        dates, prices = prepared[name]

        i = bisect.bisect_right(
            dates, cutoff
        ) - 1

        if i < 60:
            return None

        age = (
            dt.date.fromisoformat(day)
            - dt.date.fromisoformat(dates[i])
        ).days

        if age > 10:
            return None

        current = prices[i]

        for w in [5, 20, 60]:
            previous = prices[i-w]

            if name == "us_yield":
                change = current - previous
            else:
                change = (
                    current - previous
                ) / max(abs(previous), 1e-6)

            x.append(
                float(np.clip(change, -5, 5))
            )

        window = prices[i-20:i+1]

        changes = np.diff(window) / np.maximum(
            np.abs(window[:-1]), 1e-6
        )

        x.extend([
            float(np.std(changes)),
            float(
                (current - np.mean(window))
                / max(np.std(window), 1e-6)
            ),
            float(age)
        ])

        if name in ("vix", "us_yield"):
            x.append(float(current))

    return np.asarray(x, dtype=np.float32)

def fundamental_features(records, symbol, day):
    rows = records.get(symbol, [])

    cutoff = (
        dt.date.fromisoformat(day)
        - dt.timedelta(days=1)
    ).isoformat()

    eligible = [
        r for r in rows if r[0] <= cutoff
    ]

    if not eligible:
        return None

    date, values, source = eligible[-1]

    age = (
        dt.date.fromisoformat(day)
        - dt.date.fromisoformat(date)
    ).days

    if age > 180:
        return None

    return np.asarray(
        values + [float(age)],
        dtype=np.float32
    )

def prepare():
    sectors, stocks = load_cached()
    rows, latest = dataset(sectors, stocks)

    macro = macro_data()
    prepared = prepare_macro(macro)
    fundamental = fundamentals()

    # Uploaded fundamental records are not
    # automatically authenticated.
    # Keep them outside model training until verified.
    eligible_fundamentals = 0

    memo = {}
    output = []

    for row in rows:
        day = row["date"]

        if day not in memo:
            memo[day] = macro_features(
                prepared, day
            )

        mx = memo[day]

        if mx is None:
            continue

        x = row["x"]

        # Market regime interactions.
        interactions = np.asarray([
            x[2] * mx[0],
            x[8] * mx[1],
            x[14] * mx[2]
        ], dtype=np.float32)

        row["technical"] = x

        row["macro"] = np.concatenate([
            x, mx, interactions
        ]).astype(np.float32)

        fx = fundamental_features(
            fundamental,
            row["symbol"],
            day
        )

        if fx is not None:
            eligible_fundamentals += 1

        output.append(row)

    if not output:
        raise RuntimeError("No aligned observations")

    print("Aligned observations:", len(output))
    print("Macro series:", list(macro))
    print(
        "Unauthenticated fundamental matches:",
        eligible_fundamentals
    )

    return output, macro, fundamental

def xy(rows, feature):
    return (
        np.stack([r[feature] for r in rows]),
        np.asarray([r["y"] for r in rows])
    )

def weights(rows):
    dates = np.asarray([
        np.datetime64(r["date"], "D")
        for r in rows
    ])

    age = (
        dates.max() - dates
    ).astype("timedelta64[D]").astype(float)

    w = np.exp(-np.log(2) * age / 365)

    return w / w.mean()

def logit(p):
    p = np.clip(p, 1e-6, 1-1e-6)
    return np.log(p/(1-p)).reshape(-1, 1)

def fit(train, cal, feature, architecture):
    xt, yt = xy(train, feature)
    xc, yc = xy(cal, feature)

    w = weights(train)
    scaler = None

    if architecture == "logistic":
        scaler = StandardScaler()
        scaler.fit(xt, sample_weight=w)

        model = LogisticRegression(
            C=0.03,
            max_iter=600
        )

        model.fit(
            scaler.transform(xt),
            yt,
            sample_weight=w
        )

        raw = model.predict_proba(
            scaler.transform(xc)
        )[:,1]

    else:
        model = HistGradientBoostingClassifier(
            max_iter=100,
            max_leaf_nodes=15,
            min_samples_leaf=120,
            learning_rate=0.04,
            l2_regularization=3.0,
            random_state=42
        )

        model.fit(
            xt, yt, sample_weight=w
        )

        raw = model.predict_proba(xc)[:,1]

    calibrator = LogisticRegression(
        C=0.1,
        max_iter=500
    )

    calibrator.fit(logit(raw), yc)

    return model, scaler, calibrator

def predict(bundle, rows, feature):
    model, scaler, calibrator = bundle

    x, _ = xy(rows, feature)

    if scaler is not None:
        x = scaler.transform(x)

    p = model.predict_proba(x)[:,1]

    return calibrator.predict_proba(
        logit(p)
    )[:,1]

def metrics(y,p):
    return {
        "brier": float(brier_score_loss(y,p)),
        "accuracy": float(
            accuracy_score(y,p>=0.5)
        ),
        "auc": float(roc_auc_score(y,p)),
        "log_loss": float(log_loss(y,p))
    }

def evaluate(rows):
    dates = sorted({
        r["date"] for r in rows
    })

    splits = [
        (0.40,0.50,0.60,0.75),
        (0.55,0.65,0.75,0.85),
        (0.65,0.75,0.85,1.00)
    ]

    reports = []
    bundle = None

    for fold, split in enumerate(splits,1):
        a,b,c,d = [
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

        if min(map(len,[train,cal,val,test])) < 100:
            continue

        yt,yc,yv,ys = [
            np.asarray([r["y"] for r in part])
            for part in [train,cal,val,test]
        ]

        if any(
            len(np.unique(y)) < 2
            for y in [yt,yc,yv,ys]
        ):
            continue

        vp = {}
        tp = {}
        fitted = {}

        for feature in ["technical","macro"]:
            for arch in ["logistic","boosting"]:
                name = feature + "_" + arch

                print(
                    "Fold",fold,"training",name,
                    flush=True
                )

                fitted[name] = (
                    feature,
                    fit(train,cal,feature,arch)
                )

                model = fitted[name][1]

                vp[name] = predict(
                    model,val,feature
                )

                tp[name] = predict(
                    model,test,feature
                )

        for feature in ["technical","macro"]:
            name = feature + "_ensemble"

            vp[name] = (
                vp[feature+"_logistic"]
                + vp[feature+"_boosting"]
            ) / 2

            tp[name] = (
                tp[feature+"_logistic"]
                + tp[feature+"_boosting"]
            ) / 2

        for name,prior in [
            ("constant",float(np.mean(yt))),
            ("recent",float(np.mean(yc))),
            ("neutral",0.5)
        ]:
            vp[name] = np.full(len(yv),prior)
            tp[name] = np.full(len(ys),prior)

        scores = {
            n: float(brier_score_loss(yv,p))
            for n,p in vp.items()
        }

        tech = min(
            [n for n in scores if n.startswith("technical")],
            key=scores.get
        )

        macro = min(
            [n for n in scores if n.startswith("macro")],
            key=scores.get
        )

        baseline = min(
            ["constant","recent","neutral"],
            key=scores.get
        )

        winner = min(scores,key=scores.get)

        # Confidence policy chosen using validation,
        # with a meaningful minimum coverage.
        threshold = None

        if winner not in [
            "constant","recent","neutral"
        ]:
            best = -1

            for t in [0.55,0.57,0.60,0.65,0.70]:
                mask = np.maximum(
                    vp[winner],1-vp[winner]
                ) >= t

                if mask.mean() < 0.15:
                    continue

                acc = accuracy_score(
                    yv[mask],
                    vp[winner][mask]>=0.5
                )

                if acc >= 0.55 and acc > best:
                    threshold = t
                    best = acc

        p = tp[winner]

        mask = (
            np.maximum(p,1-p)>=threshold
            if threshold is not None
            else np.zeros(len(p),dtype=bool)
        )

        result = {
            "fold": fold,
            "winner": winner,
            "technical_winner": tech,
            "macro_winner": macro,
            "baseline_winner": baseline,
            "test_start": c,
            "test_end": d,
            "test_rows": len(test),
            "validation_scores": scores,
            "technical_test": metrics(ys,tp[tech]),
            "macro_test": metrics(ys,tp[macro]),
            "baseline_test": metrics(ys,tp[baseline]),
            "constant_test": metrics(ys,tp["constant"]),
            "selected_test": metrics(ys,p),
            "confidence_threshold": threshold,
            "coverage": float(mask.mean()),
            "selective_accuracy": (
                float(accuracy_score(
                    ys[mask],p[mask]>=0.5
                )) if mask.any() else None
            )
        }

        reports.append(result)

        bundle = {
            "winner": winner,
            "models": fitted,
            "confidence_threshold": threshold,
            "constant_prior": float(np.mean(yt)),
            "recent_prior": float(np.mean(yc))
        }

        print(
            json.dumps(result,indent=2),
            flush=True
        )

    if not reports:
        raise RuntimeError("No valid folds")

    return reports,bundle

def run():
    rows,macro,fundamental = prepare()

    folds,bundle = evaluate(rows)

    def avg(group,metric):
        return float(np.mean([
            f[group][metric] for f in folds
        ]))

    macro_brier = avg("macro_test","brier")
    tech_brier = avg("technical_test","brier")
    base_brier = avg("baseline_test","brier")
    constant_brier = avg("constant_test","brier")

    macro_wins = sum(
        f["macro_test"]["brier"]
        < f["technical_test"]["brier"]
        for f in folds
    )

    baseline_wins = sum(
        f["macro_test"]["brier"]
        < f["baseline_test"]["brier"]
        for f in folds
    )

    passed = (
        len(folds)==3
        and macro_brier < tech_brier
        and macro_brier < base_brier
        and macro_brier < constant_brier
        and macro_wins >= 2
        and baseline_wins >= 2
        and avg("macro_test","auc") > 0.52
        and folds[-1]["macro_test"]["brier"]
            < folds[-1]["baseline_test"]["brier"]
    )

    report = {
        "version": "V14.3 Macro Intelligence",
        "companies": len({
            r["symbol"] for r in rows
        }),
        "labeled_examples": len(rows),
        "technical_features": len(rows[0]["technical"]),
        "macro_features_total": len(rows[0]["macro"]),
        "macro_sources": {
            k:v["source"] for k,v in macro.items()
        },
        "fundamental_records_available": sum(
            len(v) for v in fundamental.values()
        ),
        "fundamentals_used_in_training": False,
        "technical_brier": tech_brier,
        "macro_brier": macro_brier,
        "baseline_brier": base_brier,
        "constant_brier": constant_brier,
        "macro_accuracy": avg("macro_test","accuracy"),
        "macro_auc": avg("macro_test","auc"),
        "macro_skill": 1-macro_brier/constant_brier,
        "macro_improvement_over_technical":
            1-macro_brier/tech_brier,
        "macro_wins": macro_wins,
        "baseline_wins": baseline_wins,
        "screening_passed": passed,
        "promotion_approved": False,
        "production_model_changed": False,
        "folds": folds,
        "limitations": [
            "Macro market proxies are not complete economic fundamentals.",
            "US Treasury yield proxy is not the RBI policy rate.",
            "Fundamental CSV records require source authentication.",
            "Current-universe survivorship bias.",
            "Historical evaluation periods reused.",
            "Overlapping outcome windows.",
            "Independent prospective validation required."
        ]
    }

    bundle["macro_series"] = sorted(macro)

    joblib.dump(
        bundle,
        DATA/"macro_v143.joblib"
    )

    (DATA/"macro_v143_report.json").write_text(
        json.dumps(report,indent=2),
        encoding="utf-8"
    )

    print("\n=== V14.3 FINAL REPORT ===")
    print(json.dumps(report,indent=2))

if __name__ == "__main__":
    run()
