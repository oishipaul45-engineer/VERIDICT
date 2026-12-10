import json
import sqlite3
from datetime import UTC, datetime

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from scipy.optimize import minimize

from backend.market import DB, ROOT, snapshot

router = APIRouter(prefix="/api/research")

DISCLAIMER = "Research and education only. Paper trading only. Not investment advice."


def history(symbol):
    if not DB.is_file():
        raise HTTPException(503, "Market history unavailable; initialise market data first")
    with sqlite3.connect(DB) as c:
        try:
            rows = c.execute("""
            SELECT ts, adjusted FROM prices
            WHERE symbol=? AND adjusted>0
            ORDER BY ts
            """, (symbol,)).fetchall()
        except sqlite3.OperationalError:
            raise HTTPException(503, "Market history database is not initialised") from None

    if len(rows) < 60:
        raise HTTPException(404, "Insufficient price history")

    return {int(t): float(p) for t,p in rows}


def aligned(symbols):
    histories = [history(s) for s in symbols]
    dates = sorted(set.intersection(*(set(h) for h in histories)))

    if len(dates) < 60:
        raise HTTPException(422, "Insufficient common trading sessions")

    prices = np.array([
        [h[t] for h in histories] for t in dates
    ])

    returns = prices[1:] / prices[:-1] - 1

    return dates, prices, returns


def date(ts):
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d")


def forecast(symbol):
    report = json.loads(
        (ROOT / "data" / "forecasts.json").read_text(encoding="utf-8")
    )

    for row in report["forecasts"]:
        if row["symbol"] == symbol:
            return row, report

    raise HTTPException(404, "Forecast unavailable")


@router.get("/company/{symbol}")
def company(symbol: str):
    market = {r["symbol"]: r for r in snapshot()}

    if symbol not in market or symbol == "^NSEI":
        raise HTTPException(404, "Unknown company")

    row = market[symbol]
    dates, prices, returns = aligned([symbol, "^NSEI"])

    market_variance = float(np.var(returns[:, 1], ddof=1))
    beta = (float(np.cov(returns[:, 0], returns[:, 1])[0, 1] / market_variance)
            if market_variance > 1e-12 else 0.0)

    relative = float(
        (prices[-1,0]/prices[-21,0] -
         prices[-1,1]/prices[-21,1])*100
    )

    f, report = forecast(symbol)

    evidence = [
        {
            "id": "PRICE-" + symbol,
            "claim": "Latest stored daily price",
            "value": row["price"],
            "source": row["source"],
            "locator": row["as_of"]
        },
        {
            "id": "RELATIVE-" + symbol,
            "claim": "20-session relative adjusted-price return",
            "value": relative,
            "unit": "percentage points",
            "source": [row["source"], market["^NSEI"]["source"]],
            "locator": f"{date(dates[-21])} to {date(dates[-1])}"
        },
        {
            "id": "MODEL-" + symbol,
            "claim": "Estimated probability of outperforming Nifty 50",
            "value": f["probability_outperform"],
            "source": "Local forecasts.json",
            "locator": symbol,
            "method": report["model"]
        }
    ]

    return {
        "company": row,
        "forecast": f,
        "beta": beta,
        "relative_return_pct_points": relative,
        "evidence": evidence,
        "history": [
            {
                "date": date(t),
                "company": float(prices[i,0]/prices[0,0]*100),
                "benchmark": float(prices[i,1]/prices[0,1]*100)
            }
            for i,t in enumerate(dates)
        ],
        "limitations": "Price-based research. Filings and news require separate document evidence.",
        "disclosure": DISCLAIMER
    }


class Shock(BaseModel):
    symbol: str
    market_shock_pct: float = Field(ge=-40, le=40)
    company_shock_pct: float = Field(default=0, ge=-40, le=40)


@router.post("/shock")
def shock(body: Shock):
    result = company(body.symbol)

    beta = result["beta"]

    impact = (
        beta * body.market_shock_pct +
        body.company_shock_pct
    )

    return {
        "symbol": body.symbol,
        "historical_beta": beta,
        "market_shock_pct": body.market_shock_pct,
        "company_shock_pct": body.company_shock_pct,
        "estimated_impact_pct": impact,
        "scenario_price": result["company"]["price"] * max(0, 1+impact/100),
        "scenario_only": True,
        "method": "Linear historical-beta sensitivity with user-defined company shock",
        "limitations": "Hypothetical scenario, not a predicted price. Beta may change.",
        "disclosure": DISCLAIMER
    }


class Portfolio(BaseModel):
    capital: float = Field(default=100000, gt=0, le=100000000)
    max_position: float = Field(default=0.10, ge=0.05, le=0.25)
    max_sector: float = Field(default=0.25, ge=0.20, le=0.50)
    cash_fraction: float = Field(default=0.20, ge=0, le=0.80)
    drawdown_limit: float = Field(default=0.15, ge=0.01, le=0.50)


@router.post("/portfolio")
def portfolio(body: Portfolio):
    rows = [r for r in snapshot() if r["symbol"] != "^NSEI"]
    symbols = [r["symbol"] for r in rows]
    sectors = sorted({r["sector"] for r in rows})

    _dates, _prices, returns = aligned(symbols)

    n = len(symbols)
    equity = 1-body.cash_fraction

    cov = np.cov(returns, rowvar=False)*252
    cov = 0.9*cov + 0.1*np.diag(np.diag(cov))

    constraints = [
        {"type":"eq", "fun":lambda w: np.sum(w)-equity}
    ]

    for sector in sectors:
        indices = [
            i for i,r in enumerate(rows)
            if r["sector"] == sector
        ]

        constraints.append({
            "type":"ineq",
            "fun":lambda w,idx=indices:
                body.max_sector - np.sum(w[idx])
        })

    result = minimize(
        lambda w: float(w @ cov @ w),
        np.full(n,equity/n),
        method="SLSQP",
        bounds=[(0,body.max_position)]*n,
        constraints=constraints,
        options={"maxiter":500,"ftol":1e-10}
    )

    if not result.success:
        raise HTTPException(422, "Portfolio constraints infeasible")

    w = result.x

    daily = returns @ w
    curve = np.r_[1,np.cumprod(1+daily)]
    drawdown = curve/np.maximum.accumulate(curve)-1
    max_dd = float(-np.min(drawdown))

    return {
        "capital": body.capital,
        "cash_pct": body.cash_fraction*100,
        "annualized_volatility_pct": float(np.sqrt(w@cov@w)*100),
        "historical_max_drawdown_pct": max_dd*100,
        "drawdown_limit_pct": body.drawdown_limit*100,
        "risk_gate": "BREACH" if max_dd>body.drawdown_limit else "WITHIN_HISTORICAL_LIMIT",
        "allocations": [
            {
                "symbol": symbols[i],
                "sector": rows[i]["sector"],
                "weight_pct": float(w[i]*100),
                "paper_amount": float(w[i]*body.capital)
            }
            for i in range(n) if w[i]>0.00001
        ],
        "sectors": [
            {
                "sector": sector,
                "weight_pct": float(sum(
                    w[i] for i,r in enumerate(rows)
                    if r["sector"]==sector
                )*100)
            }
            for sector in sectors
        ],
        "stress_tests": [
            {
                "scenario": "All equities decline 10%",
                "portfolio_impact_pct": -10*equity
            },
            {
                "scenario": "All equities decline 20%",
                "portfolio_impact_pct": -20*equity
            }
        ],
        "method": "Long-only constrained minimum variance with covariance shrinkage",
        "limitations": "In-sample historical risk diagnostic, not an out-of-sample strategy backtest. Drawdown limit is a warning gate, not a guarantee.",
        "disclosure": DISCLAIMER
    }


@router.get("/replay/{symbol}")
def replay(symbol: str):
    dates, prices, _returns = aligned([symbol,"^NSEI"])

    normalized = prices/prices[0]
    drawdown = normalized/np.maximum.accumulate(normalized,axis=0)-1

    return {
        "symbol": symbol,
        "sessions": len(dates),
        "observations": [
            {
                "date": date(t),
                "company": float(normalized[i,0]*100),
                "benchmark": float(normalized[i,1]*100),
                "drawdown_pct": float(drawdown[i,0]*100)
            }
            for i,t in enumerate(dates)
        ],
        "method": "See how your INR 100 would have grown or fallen over time",
        "disclosure": DISCLAIMER
    }
