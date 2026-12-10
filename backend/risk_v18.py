import logging
import sqlite3
from datetime import UTC, datetime

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from scipy.optimize import minimize

from backend.market import UNIVERSE
from backend.research import history

router = APIRouter(prefix="/api/risk-v18")


class Settings(BaseModel):
    capital: float = Field(default=100000, ge=1000, le=100000000)
    max_position: float = Field(default=0.10, ge=0.02, le=0.50)
    max_sector: float = Field(default=0.25, ge=0.05, le=1)
    minimum_cash: float = Field(default=0.10, ge=0, le=0.90)
    drawdown_limit: float = Field(default=0.15, ge=0.02, le=0.50)
    transaction_cost_bps: float = Field(default=20, ge=0, le=200)
    rebalance_sessions: int = Field(default=20, ge=5, le=60)


def label(ts):
    return datetime.fromtimestamp(
        int(ts), UTC
    ).strftime("%Y-%m-%d")


def load_data():
    benchmark = history("^NSEI")

    dates = sorted(
        d for d, v in benchmark.items()
        if np.isfinite(v) and v > 0
    )

    dates = dates[-500:]

    if len(dates) < 300:
        raise ValueError("At least 300 market sessions required")

    symbols = []
    sectors = []
    columns = []

    for symbol, sector in UNIVERSE.items():

        if symbol == "^NSEI":
            continue

        try:
            values = history(symbol)

            if not all(
                d in values and
                np.isfinite(values[d]) and
                values[d] > 0
                for d in dates
            ):
                continue

            prices = np.array(
                [values[d] for d in dates],
                dtype=float
            )

            columns.append(
                prices[1:] / prices[:-1] - 1
            )

            symbols.append(symbol)
            sectors.append(sector)

        except (HTTPException, OSError, ValueError, TypeError, sqlite3.Error) as exc:
            logging.getLogger(__name__).warning("Skipping unavailable history for %s: %s", symbol, type(exc).__name__)

    if len(symbols) < 10:
        raise ValueError("Insufficient complete company histories")

    b = np.array(
        [benchmark[d] for d in dates],
        dtype=float
    )

    return (
        dates[1:],
        symbols,
        sectors,
        np.column_stack(columns),
        b[1:] / b[:-1] - 1
    )


def metrics(returns):
    r = np.asarray(returns, dtype=float)

    if r.ndim != 1 or not r.size or not np.isfinite(r).all() or np.any(r < -1):
        raise ValueError("Returns must be a nonempty finite series no lower than -100%")

    equity = np.r_[1.0, np.cumprod(1 + r)]

    peaks = np.maximum.accumulate(equity)

    drawdowns = 1 - equity / peaks

    cutoff = float(np.quantile(r, 0.05))

    tail = r[r <= cutoff]

    vol = float(np.std(r))

    return {
        "total_return_pct": round(
            float((equity[-1] - 1) * 100), 3
        ),
        "annualized_volatility_pct": round(
            vol * np.sqrt(252) * 100, 3
        ),
        "max_drawdown_pct": round(
            float(np.max(drawdowns) * 100), 3
        ),
        "daily_var_95_pct": round(
            max(0.0, -cutoff * 100), 3
        ),
        "daily_expected_shortfall_pct": round(
            max(0.0, -float(tail.mean()) * 100), 3
        ),
        "sharpe_zero_rate": round(
            float(r.mean() / vol * np.sqrt(252))
            if vol > 1e-12 else 0.0, 3
        )
    }


def optimise(train, sectors, settings):
    train = np.asarray(train, dtype=float)
    if (train.ndim != 2 or train.shape[0] < 2 or not train.shape[1]
            or len(sectors) != train.shape[1] or not np.isfinite(train).all()
            or np.any(train < -1)):
        raise ValueError("Invalid training return matrix")
    n = train.shape[1]

    covariance = np.atleast_2d(np.cov(train, rowvar=False))

    covariance = (
        0.85 * covariance +
        0.15 * np.diag(np.diag(covariance))
    )

    covariance += np.eye(n) * 1e-10

    target = 1 - settings.minimum_cash

    sector_masks = [
        np.array([s == sector for s in sectors], dtype=float)
        for sector in sorted(set(sectors))
    ]

    capacity = sum(
        min(
            settings.max_sector,
            float(mask.sum()) * settings.max_position
        )
        for mask in sector_masks
    )

    target = min(target, capacity)

    constraints = [
        {
            "type": "eq",
            "fun": lambda w: w.sum() - target,
            "jac": lambda w: np.ones(n)
        }
    ]

    constraints.extend(
        {'type': 'ineq', 'fun': lambda w, m=mask: settings.max_sector - float(m @ w), 'jac': lambda w, m=mask: -m}
        for mask in sector_masks
    )

    initial = np.zeros(n)
    remaining = target

    for mask in sector_masks:

        count = int(mask.sum())

        amount = min(
            remaining,
            settings.max_sector,
            count * settings.max_position
        )

        initial[mask.astype(bool)] = amount / count
        remaining -= amount

    result = minimize(
        lambda w: float(w @ covariance @ w) * 10000,
        initial,
        jac=lambda w: 2 * covariance @ w * 10000,
        method="SLSQP",
        bounds=[(0, settings.max_position)] * n,
        constraints=constraints,
        options={"maxiter": 150, "ftol": 1e-9}
    )

    if not result.success:
        raise ValueError("Portfolio optimisation failed")

    weights = np.maximum(result.x, 0)

    # Scale exposure using training-period drawdown only.
    # This is a historical risk budget, not a future guarantee.

    for scale in np.linspace(1, 0, 101):

        candidate = weights * scale

        drawdown = metrics(
            train @ candidate
        )["max_drawdown_pct"]

        if drawdown <= settings.drawdown_limit * 100:
            weights = candidate
            break

    assert weights.sum() <= 1 - settings.minimum_cash + 1e-6

    assert weights.max() <= settings.max_position + 1e-6

    for mask in sector_masks:
        assert mask @ weights <= settings.max_sector + 1e-6

    return weights


def walk_forward(dates, symbols, sectors, matrix, benchmark, settings):

    training_window = 252

    weights = np.zeros(len(symbols))

    cash = 1.0

    returns = []
    records = []
    rebalances = []

    wealth = settings.capital
    benchmark_wealth = settings.capital

    cost_rate = settings.transaction_cost_bps / 10000

    for i in range(training_window, len(matrix)):

        cost = 0.0

        if (i - training_window) % settings.rebalance_sessions == 0:

            train = matrix[i-training_window:i]

            target = optimise(
                train, sectors, settings
            )

            turnover = float(
                np.abs(target - weights).sum()
            )

            cost = turnover * cost_rate

            weights = target.copy()

            cash = 1 - weights.sum()

            rebalances.append({
                "date": label(dates[i]),
                "training_end": label(dates[i-1]),
                "turnover_pct": round(turnover * 100, 3),
                "transaction_cost_pct": round(cost * 100, 4),
                "cash_pct": round(cash * 100, 3)
            })

        gross = float(weights @ matrix[i])

        net = (1 - cost) * (1 + gross) - 1

        returns.append(net)

        wealth *= 1 + net

        benchmark_wealth *= 1 + benchmark[i]

        records.append({
            "date": label(dates[i]),
            "portfolio_value": round(wealth, 2),
            "benchmark_value": round(benchmark_wealth, 2)
        })

        # Let allocations drift naturally between rebalances.

        denominator = 1 + gross

        if denominator <= 0 or not np.isfinite(denominator):
            raise ValueError("Portfolio value cannot be rebalanced after total loss")

        weights = weights * (1 + matrix[i]) / denominator

        cash /= denominator

    portfolio = metrics(returns)

    market = metrics(
        benchmark[training_window:]
    )

    return {
        "portfolio": portfolio,
        "benchmark": market,
        "observations": len(returns),
        "training_window": training_window,
        "rebalances": rebalances,
        "equity_curve": records,
        "test_start": records[0]["date"],
        "test_end": records[-1]["date"],
        "ending_value": round(wealth, 2),
        "benchmark_ending_value": round(benchmark_wealth, 2),
        "excess_return_pct": round(
            portfolio["total_return_pct"] -
            market["total_return_pct"], 3
        ),
        "drawdown_limit_breached": (
            portfolio["max_drawdown_pct"] >
            settings.drawdown_limit * 100
        )
    }


def monte_carlo(matrix, weights, capital):

    returns = matrix @ weights

    rng = np.random.default_rng(18)

    paths = 3000
    horizon = 60
    block = 5

    starts = rng.integers(
        0,
        len(returns) - block + 1,
        size=(paths, horizon // block)
    )

    indices = (
        starts[:, :, None] +
        np.arange(block)[None, None, :]
    ).reshape(paths, horizon)

    simulations = returns[indices]

    values = capital * np.cumprod(
        1 + simulations, axis=1
    )

    values = np.column_stack([
        np.full(paths, capital),
        values
    ])

    terminal = values[:, -1]

    peaks = np.maximum.accumulate(
        values, axis=1
    )

    drawdowns = np.max(
        1 - values / peaks, axis=1
    )

    low, median, high = np.percentile(
        terminal, [5, 50, 95]
    )

    return {
        "paths": paths,
        "horizon_sessions": horizon,
        "lower_value": round(float(low), 2),
        "median_value": round(float(median), 2),
        "upper_value": round(float(high), 2),
        "loss_probability": round(
            float(np.mean(terminal < capital)), 4
        ),
        "drawdown_95_pct": round(
            float(np.quantile(drawdowns, 0.95) * 100), 3
        ),
        "method": "Five-session historical block bootstrap"
    }


def stress_windows(dates, matrix, benchmark, weights):

    windows = []

    horizon = 20

    for i in range(len(benchmark) - horizon + 1):

        b = float(
            np.prod(1 + benchmark[i:i+horizon]) - 1
        )

        p = float(
            np.prod(
                1 + matrix[i:i+horizon] @ weights
            ) - 1
        )

        windows.append({
            "index": i,
            "start": label(dates[i]),
            "end": label(dates[i+horizon-1]),
            "market_return_pct": round(b * 100, 3),
            "portfolio_return_pct": round(p * 100, 3)
        })

    windows.sort(
        key=lambda x: x["market_return_pct"]
    )

    selected = []

    for row in windows:

        if any(
            abs(row["index"] - x["index"]) < horizon
            for x in selected
        ):
            continue

        selected.append(row)

        if len(selected) == 5:
            break

    for row in selected:
        row.pop("index")

    return selected


@router.post("/analyse")
def analyse(settings: Settings):

    try:

        dates, symbols, sectors, matrix, benchmark = load_data()

        backtest = walk_forward(
            dates, symbols, sectors,
            matrix, benchmark, settings
        )

        weights = optimise(
            matrix[-252:], sectors, settings
        )

        simulation = monte_carlo(
            matrix[-252:],
            weights,
            settings.capital
        )

        allocations = [
            {
                "symbol": symbol,
                "sector": sector,
                "weight_pct": round(float(weight * 100), 4),
                "amount": round(
                    float(weight * settings.capital), 2
                )
            }
            for symbol, sector, weight in zip(
                symbols, sectors, weights, strict=True
            )
            if weight > 1e-6
        ]

        allocations.sort(
            key=lambda x: x["weight_pct"],
            reverse=True
        )

        exposure = {}

        for sector in sorted(set(sectors)):

            exposure[sector] = round(
                float(sum(
                    w for s, w in zip(sectors, weights, strict=True)
                    if s == sector
                ) * 100), 3
            )

        return {
            "status": "completed",
            "capital": settings.capital,
            "company_coverage": len(symbols),
            "sector_coverage": len(set(sectors)),
            "data_as_of": label(dates[-1]),
            "backtest": backtest,
            "simulation": simulation,
            "historical_stress": stress_windows(
                dates, matrix, benchmark, weights
            ),
            "allocations": allocations,
            "sector_exposure": exposure,
            "cash_pct": round(
                float((1 - weights.sum()) * 100), 3
            ),
            "paper_only": True,
            "limitations": [
                "Chronological testing uses a fixed 252-session training window.",
                "Company selection uses current universe and complete-history availability; survivorship and selection bias remain.",
                "Cash earns zero interest.",
                "Transaction costs are simplified proportional turnover costs.",
                "Position and sector limits are enforced at rebalancing; weights can drift between rebalances.",
                "Historical stress tests use current allocations retrospectively and are not independent backtests.",
                "Bootstrap scenarios are conditional historical simulations, not guaranteed future outcomes.",
                "Historical drawdown limits cannot guarantee future drawdown limits.",
                "Educational paper portfolio only."
            ]
        }

    except ValueError:
        raise HTTPException(503, "Portfolio risk calculation unavailable") from None


@router.get("/self-test")
def self_test():

    rng = np.random.default_rng(18)

    matrix = rng.normal(
        0.0003, 0.012,
        size=(330, 12)
    )

    sectors = [
        "Banking" if i < 6 else "Technology"
        for i in range(12)
    ]

    settings = Settings(
        max_position=0.10,
        max_sector=0.40,
        minimum_cash=0.20
    )

    weights = optimise(
        matrix[:252], sectors, settings
    )

    dates = [
        1700000000 + i * 86400
        for i in range(len(matrix))
    ]

    result = walk_forward(
        dates,
        [str(i) for i in range(12)],
        sectors,
        matrix,
        matrix.mean(axis=1),
        settings
    )

    simulation = monte_carlo(
        matrix[:252], weights, 100000
    )

    tests = {
        "position_limit": weights.max() <= 0.100001,
        "sector_limit": (
            weights[:6].sum() <= 0.400001 and
            weights[6:].sum() <= 0.400001
        ),
        "cash_limit": weights.sum() <= 0.800001,
        "chronological_split": result["observations"] == 78,
        "training_precedes_test": all(
            r["training_end"] < r["date"]
            for r in result["rebalances"]
        ),
        "simulation_count": simulation["paths"] == 3000,
        "interval_order": (
            simulation["lower_value"] <=
            simulation["median_value"] <=
            simulation["upper_value"]
        ),
        "probability_bounds": (
            0 <= simulation["loss_probability"] <= 1
        ),
        "zero_return_metrics": (
            metrics(np.zeros(20))["max_drawdown_pct"] == 0
        )
    }

    tests = {
        key: bool(value)
        for key, value in tests.items()
    }

    return {
        "passed": sum(tests.values()),
        "total": len(tests),
        "tests": tests,
        "independent_validation": False
    }
