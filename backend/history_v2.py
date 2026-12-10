import datetime as dt
import json
import logging
import math
from pathlib import Path

import httpx
import numpy as np
from fastapi import APIRouter, HTTPException, Query

from backend.market import UNIVERSE
from backend.research import history

router = APIRouter(prefix="/api/history")

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "quant_v3_cache"
CACHE.mkdir(parents=True, exist_ok=True)

PERIODS = {
    "1M":31,
    "6M":183,
    "1Y":365,
    "3Y":1096,
    "5Y":1827,
    "10Y":3653
}


def date_string(value):
    if isinstance(value,(int,float)):
        return dt.datetime.fromtimestamp(
            value,dt.UTC
        ).date().isoformat()

    return dt.date.fromisoformat(
        str(value)[:10]
    ).isoformat()


def parse_cache(path):
    raw = json.loads(
        path.read_text(encoding="utf-8-sig")
    )

    if isinstance(raw,dict):
        raw = raw.get("rows",raw.get("data",[]))

    result = {}

    for row in raw:
        try:
            if isinstance(row,dict):
                date = row.get("date",row.get("ts"))
                price = row.get(
                    "adjusted",row.get("close")
                )
            else:
                date,price = row[:2]

            price = float(price)

            if price>0 and math.isfinite(price):
                result[date_string(date)] = price

        except (ValueError,TypeError,KeyError,IndexError):
            continue

    return result


def fetch_long_history(symbol):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        +symbol
    )

    with httpx.Client(
        timeout=30,
        headers={"User-Agent":"Mozilla/5.0"}
    ) as client:

        response = client.get(
            url,
            params={
                "range":"10y",
                "interval":"1d"
            }
        )

        response.raise_for_status()

    obj = response.json()["chart"]["result"][0]

    timestamps = obj["timestamp"]

    indicators = obj["indicators"]

    adjusted = indicators.get(
        "adjclose",[{}]
    )[0].get("adjclose")

    if not adjusted:
        raise ValueError(
            "Adjusted prices unavailable"
        )

    volumes = indicators["quote"][0].get(
        "volume",[]
    )

    rows = []

    for i,(timestamp,price) in enumerate(
        zip(timestamps,adjusted, strict=False)
    ):
        if price is None:
            continue

        if not math.isfinite(float(price)) or price<=0:
            continue

        rows.append([
            date_string(timestamp),
            float(price),
            volumes[i] if i<len(volumes) else None
        ])

    if not rows:
        raise ValueError("No historical data")

    path = CACHE / (symbol+".json")

    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(rows),encoding="utf-8")
    temp.replace(path)

    return {
        row[0]:row[1]
        for row in rows
    }


def long_history(symbol):
    candidates = [
        CACHE / (symbol+".json"),
        CACHE / (symbol.replace("^","")+".json"),
        CACHE / (symbol.replace("^","_")+".json"),
        CACHE / (symbol.replace(".","_")+".json")
    ]

    for path in candidates:
        if path.exists():
            try:
                data = parse_cache(path)

                if len(data)>=60:
                    return data,"V3 historical cache"

            except (OSError, ValueError, TypeError) as exc:
                logging.getLogger(__name__).warning("Ignoring invalid history cache %s: %s", path.name, type(exc).__name__)

    try:
        return fetch_long_history(symbol),"Yahoo Finance"

    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RuntimeError, OverflowError):
        try:
            recent = {
                date_string(k):float(v)
                for k,v in history(symbol).items()
            }

            if recent:
                return recent,"Recent database fallback"

        except (OSError, ValueError, TypeError, HTTPException) as exc:
            logging.getLogger(__name__).warning("Recent history fallback unavailable for %s: %s", symbol, type(exc).__name__)

    raise HTTPException(
        503,"Historical data unavailable for "+symbol
    )



def select_replay_dates(dates, period, year, start_date, end_date):
    end = dt.date.fromisoformat(dates[-1])

    cutoff = (
        end-dt.timedelta(days=PERIODS[period])
    ).isoformat()

    dates = [
        d for d in dates if d>=cutoff
    ]

    if year is not None:
        dates=[d for d in dates if d.startswith(str(year)+"-")]


    if start_date or end_date:
        try:
            first=dt.date.fromisoformat(start_date).isoformat() if start_date else dates[0]
            last=dt.date.fromisoformat(end_date).isoformat() if end_date else dates[-1]
        except (ValueError,IndexError):
            raise HTTPException(422,"Invalid date range") from None

        if first>last:
            raise HTTPException(422,"Start date must precede end date")

        dates=[d for d in dates if first<=d<=last]

    if len(dates)<2:
        raise HTTPException(
            503,"Insufficient data for selected range"
        )

    return dates

@router.get("/{symbol}")
def replay(
    symbol:str,
    period:str="10Y",
    start_date: str | None = None,
    end_date: str | None = None,

    year: int | None = None,
    investment:float=Query(
        default=10000,
        ge=1,
        le=100000000
    )
):
    symbol = symbol.upper()
    period = period.upper()

    if symbol not in UNIVERSE or symbol=="^NSEI":
        raise HTTPException(404,"Unknown company")

    if period not in PERIODS:
        raise HTTPException(422,"Invalid time range")

    stock,stock_source = long_history(symbol)
    market,market_source = long_history("^NSEI")

    dates = sorted(
        set(stock).intersection(market)
    )

    if len(dates)<2:
        raise HTTPException(
            503,"Insufficient overlapping history"
        )

    dates = select_replay_dates(dates, period, year, start_date, end_date)

    s = np.array(
        [stock[d] for d in dates],dtype=float
    )

    m = np.array(
        [market[d] for d in dates],dtype=float
    )

    sn = s/s[0]*100
    mn = m/m[0]*100

    stock_return = (s[-1]/s[0]-1)*100
    market_return = (m[-1]/m[0]-1)*100

    peaks = np.maximum.accumulate(s)
    drawdowns = s/peaks-1

    trough = int(np.argmin(drawdowns))
    peak = int(np.argmax(s[:trough+1]))

    recovered = next(
        (
            dates[i]
            for i in range(trough+1,len(s))
            if s[i]>=s[peak]
        ),
        None
    )

    return {
        "symbol":symbol,
        "period":period,
        "start":dates[0],
        "end":dates[-1],
        "sessions":len(dates),
        "investment":investment,
        "company_value":float(
            investment*s[-1]/s[0]
        ),
        "market_value":float(
            investment*m[-1]/m[0]
        ),
        "company_return_pct":float(stock_return),
        "market_return_pct":float(market_return),
        "highest_adjusted_price":float(np.max(s)),
        "lowest_adjusted_price":float(np.min(s)),
        "highest_date":dates[int(np.argmax(s))],
        "lowest_date":dates[int(np.argmin(s))],
        "largest_decline":{
            "pct":float(drawdowns[trough]*100),
            "peak_date":dates[peak],
            "lowest_date":dates[trough],
            "recovery_date":recovered
        },
        "sources":{
            "company":stock_source,
            "market":market_source,
            "provider":"Yahoo Finance"
        },
        "observations":[
            {
                "date":d,
                "company":float(sn[i]),
                "market":float(mn[i]),
                "adjusted_price":float(s[i]),
                "company_value":float(
                    investment*sn[i]/100
                ),
                "market_value":float(
                    investment*mn[i]/100
                )
            }
            for i,d in enumerate(dates)
        ],
        "limitations":(
            "Historical adjusted-price comparison. "
            "Nifty 50 is a market index, not a directly "
            "purchasable investment. Taxes, fees and "
            "execution costs are excluded. "
            "Index dividends may not be represented."
        )
    }
