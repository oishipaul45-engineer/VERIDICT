import datetime as dt

from fastapi import APIRouter, HTTPException
from backend.history_v2 import long_history
from backend.market import UNIVERSE

router = APIRouter(prefix="/api/calendar")


def records(symbol):
    symbol = symbol.upper()

    if symbol not in UNIVERSE or symbol == "^NSEI":
        raise HTTPException(404,"Unknown company")

    stock, stock_source = long_history(symbol)
    market, market_source = long_history("^NSEI")

    dates = sorted(set(stock).intersection(market))

    if not dates:
        raise HTTPException(503,"Historical data unavailable")

    return stock,market,dates,stock_source,market_source


@router.get("/available/{symbol}")
def available(symbol:str):
    stock,market,dates,ss,ms = records(symbol)

    return {
        "start":dates[0],
        "end":dates[-1],
        "years":sorted(set(d[:4] for d in dates)),
        "months":sorted(set(d[:7] for d in dates)),
        "sessions":len(dates)
    }


@router.get("/day/{symbol}")
def day(symbol:str,date:dt.date):
    stock,market,dates,ss,ms = records(symbol)

    requested = date.isoformat()

    if requested < dates[0] or requested > dates[-1]:
        raise HTTPException(422,"Date outside available history")

    eligible = [d for d in dates if d<=requested]
    actual = eligible[-1]

    i = dates.index(actual)
    previous = dates[i-1] if i>0 else None

    return {
        "requested_date":requested,
        "trading_date":actual,
        "previous_trading_day_used":actual!=requested,
        "adjusted_share_price":stock[actual],
        "market_index_value":market[actual],
        "company_change_pct":(
            (stock[actual]/stock[previous]-1)*100
            if previous else None
        ),
        "market_change_pct":(
            (market[actual]/market[previous]-1)*100
            if previous else None
        ),
        "source":"Yahoo Finance",
        "limitations":"Historical adjusted closing prices. No historical AI prediction is reconstructed."
    }
