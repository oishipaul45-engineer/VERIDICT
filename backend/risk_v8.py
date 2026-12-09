import logging
import math
import sqlite3

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from scipy.optimize import minimize

from backend.market import UNIVERSE
from backend.research import history

router = APIRouter(prefix="/api/risk-v8")


class Portfolio(BaseModel):
    capital: float = Field(default=100000,ge=1000,le=100000000)
    max_position: float = Field(default=.10,ge=.01,le=1)
    max_sector: float = Field(default=.25,ge=.01,le=1)
    minimum_cash: float = Field(default=.10,ge=0,le=1)
    drawdown_limit: float = Field(default=.15,ge=.01,le=.80)


def metrics(returns):
    returns = np.asarray(returns,dtype=float)

    wealth = np.concatenate([
        [1.0],np.cumprod(1+returns)
    ])

    peaks = np.maximum.accumulate(wealth)
    drawdowns = wealth/peaks-1

    q = float(np.quantile(returns,.05))
    tail = returns[returns<=q]

    return {
        "annualized_volatility_pct":
            float(np.std(returns,ddof=1)*np.sqrt(252)*100),
        "maximum_drawdown_pct":
            float(-np.min(drawdowns)*100),
        "historical_return_pct":
            float((wealth[-1]-1)*100),
        "daily_var_95_pct":
            max(0,-q*100),
        "daily_expected_shortfall_pct":
            max(0,-float(np.mean(tail))*100)
    }


def historical_matrix():
    symbols = [
        s for s in UNIVERSE
        if s!="^NSEI"
    ]

    histories = {}

    for symbol in symbols:
        try:
            h = history(symbol)

            histories[symbol] = {
                k:float(v)
                for k,v in h.items()
                if float(v)>0 and math.isfinite(float(v))
            }

        except (HTTPException, OSError, ValueError, TypeError, sqlite3.Error) as exc:
            logging.getLogger(__name__).warning("Skipping unavailable history for %s: %s", symbol, type(exc).__name__)

    if len(histories)<5:
        raise HTTPException(
            503,"Insufficient market history"
        )

    symbols = list(histories)

    dates = sorted(
        set.intersection(
            *(set(h) for h in histories.values())
        )
    )

    if len(dates)<120:
        raise HTTPException(
            503,"Insufficient common trading history"
        )

    prices = np.array([
        [histories[s][d] for s in symbols]
        for d in dates
    ])

    returns = prices[1:]/prices[:-1]-1

    return symbols,dates,returns


def risk_scale(returns,limit):
    original = metrics(returns)

    if original["maximum_drawdown_pct"]<=limit*100:
        return 1.0

    # Conservative search over cash allocations.
    # Every accepted candidate is tested explicitly.
    for scale in np.linspace(1,0,201):
        candidate = metrics(returns*scale)

        if candidate["maximum_drawdown_pct"]<=limit*100:
            return float(scale)

    return 0.0


@router.post("/optimize")
def optimize(body:Portfolio):
    symbols,_dates,R = historical_matrix()

    n = len(symbols)

    sectors = sorted({
        UNIVERSE[s] for s in symbols
    })

    sector_indices = {
        sector:np.array([
            i for i,s in enumerate(symbols)
            if UNIVERSE[s]==sector
        ])
        for sector in sectors
    }

    equity_budget = min(
        1-body.minimum_cash,
        sum(
            min(
                body.max_sector,
                len(indices)*body.max_position
            )
            for indices in sector_indices.values()
        )
    )

    cov = np.cov(R,rowvar=False)

    cov = (
        .90*cov+
        .10*np.diag(np.diag(cov))
    )

    constraints = [{
        "type":"eq",
        "fun":lambda w:np.sum(w)-equity_budget
    }]

    for indices in sector_indices.values():
        constraints.append({
            "type":"ineq",
            "fun":lambda w,idx=indices:
                body.max_sector-np.sum(w[idx])
        })

    if equity_budget>0:
        solution = minimize(
            lambda w:float(w@cov@w)*10000,
            np.full(n,equity_budget/n),
            method="SLSQP",
            bounds=[
                (0,body.max_position)
                for _ in symbols
            ],
            constraints=constraints,
            options={
                "maxiter":500,
                "ftol":1e-12
            }
        )

        if not solution.success:
            raise HTTPException(
                422,"Portfolio optimization failed"
            )

        weights = np.maximum(solution.x,0)

    else:
        weights = np.zeros(n)

    initial_returns = R@weights

    before = metrics(initial_returns)

    scale = risk_scale(
        initial_returns,
        body.drawdown_limit
    )

    weights = weights*scale

    cash = max(0,1-float(np.sum(weights)))

    final_returns = R@weights
    after = metrics(final_returns)

    exposure = {
        sector:float(np.sum(weights[idx]))
        for sector,idx in sector_indices.items()
    }

    checks = {
        "company_limit":
            bool(np.max(weights)<=body.max_position+1e-7),
        "sector_limit":
            bool(max(exposure.values())<=body.max_sector+1e-7),
        "cash_limit":
            bool(cash>=body.minimum_cash-1e-7),
        "historical_drawdown_limit":
            bool(after["maximum_drawdown_pct"]
                 <=body.drawdown_limit*100+1e-7),
        "allocation_total":
            bool(abs(np.sum(weights)+cash-1)<1e-7)
    }

    if not all(checks.values()):
        raise HTTPException(
            500,"Risk constraint validation failed"
        )

    scenarios = [
        ("Broad market decline",-10,None,0),
        ("Severe market crash",-25,None,0),
        ("Financial sector shock",-5,"Financials",-20),
        ("Technology sector shock",-5,"Technology",-20),
        ("Energy sector shock",-5,"Energy",-20)
    ]

    stress = []

    for name,market,sector,extra in scenarios:
        impact = sum(
            float(w)*(
                market+
                (extra if UNIVERSE[s]==sector else 0)
            )
            for s,w in zip(symbols,weights)
        )

        stress.append({
            "name":name,
            "portfolio_change_pct":impact,
            "estimated_loss":
                max(0,-body.capital*impact/100),
            "remaining_value":
                body.capital*(1+impact/100)
        })

    return {
        "capital":body.capital,
        "cash_pct":cash*100,
        "cash_amount":cash*body.capital,
        "before":before,
        "after":after,
        "risk_reduction_pct":
            before["maximum_drawdown_pct"]-
            after["maximum_drawdown_pct"],
        "allocation":[
            {
                "symbol":s,
                "sector":UNIVERSE[s],
                "weight_pct":float(w*100),
                "amount":float(w*body.capital)
            }
            for s,w in sorted(
                zip(symbols,weights),
                key=lambda x:-x[1]
            )
            if w>1e-7
        ],
        "sector_exposure_pct":{
            k:v*100 for k,v in exposure.items()
        },
        "checks":checks,
        "stress_tests":stress,
        "daily_var_amount":
            body.capital*after["daily_var_95_pct"]/100,
        "daily_expected_shortfall_amount":
            body.capital*after["daily_expected_shortfall_pct"]/100,
        "historical_sessions":len(R),
        "cash_added_for_risk":scale<1,
        "method":
            "Long-only minimum variance optimization with covariance shrinkage and historical cash scaling.",
        "limitations":
            "Risk estimates use historical daily returns and constant portfolio weights. Optimization and evaluation use the same historical sample. Future losses may exceed these estimates. Cash interest, fees, taxes and trading costs are excluded.",
        "disclosure":
            "Educational paper portfolio only. Not investment advice."
    }


@router.get("/self-test")
def self_test():
    synthetic = np.array([
        .01,-.20,.02,-.10,.01,.03
    ])

    scale = risk_scale(synthetic,.10)

    result = metrics(synthetic*scale)

    tests = {
        "cash_scaling_works":scale<1,
        "historical_limit_enforced":
            result["maximum_drawdown_pct"]<=10,
        "zero_risk_cash":
            metrics(np.zeros(10))["maximum_drawdown_pct"]==0,
        "expected_shortfall_valid":
            result["daily_expected_shortfall_pct"]>=
            result["daily_var_95_pct"]-1e-9
    }

    return {
        "tests":tests,
        "passed":sum(tests.values()),
        "total":len(tests),
        "synthetic":True
    }
