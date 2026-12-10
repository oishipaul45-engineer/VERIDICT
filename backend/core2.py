import sqlite3
import threading

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.market import DB, refresh, snapshot
from backend.security.sentinel import inspect

router=APIRouter(prefix="/api/core")
lock=threading.Lock()
class Text(BaseModel):
    text:str=Field(min_length=1,max_length=20000)
@router.post('/sentinel')
def sentinel(body:Text): return inspect(body.text)
@router.post('/refresh')
def update():
    if not lock.acquire(False): raise HTTPException(409,'Refresh already running')
    try:
        before={x['symbol']:x['fetched_at'] for x in snapshot()}; refresh(); after=snapshot()
        updated=[x for x in after if before.get(x['symbol'])!=x['fetched_at']]
        if not updated: raise HTTPException(503,'Market data refresh failed; no symbols updated')
        return {'updated':len(updated),'market_symbols':len(after),
                'fetched_at':max(x['fetched_at'] for x in updated),
                'forecast_changed':False}
    finally: lock.release()
@router.get('/risk')
def risk():
    if not DB.is_file(): raise HTTPException(503,'Market history unavailable; initialise market data first')
    try:
        with sqlite3.connect(DB) as c: rows=c.execute('SELECT symbol,ts,adjusted FROM prices WHERE adjusted>0 ORDER BY ts').fetchall()
    except sqlite3.OperationalError:
        raise HTTPException(503,'Market history database is not initialised') from None
    data={}
    for s,t,v in rows: data.setdefault(s,{})[t]=v
    stocks=sorted(s for s in data if s!='^NSEI')
    if not stocks: raise HTTPException(503,'No portfolio price history available')
    dates=sorted(set.intersection(*(set(data[s]) for s in stocks)))
    if len(dates)<61: raise HTTPException(503,'Insufficient aligned history')
    r=np.diff(np.log([[data[s][t] for t in dates] for s in stocks]),axis=1); r=np.expm1(r); cov=np.cov(r[:,-60:])*252
    w=np.ones(len(stocks))/len(stocks); daily=w@r; wealth=np.cumprod(1+daily); dd=1-wealth/np.maximum.accumulate(np.r_[1,wealth])[1:]
    return {'symbols':stocks,'weights':w.tolist(),'annual_volatility':float(np.sqrt(w@cov@w)),'historical_drawdown':float(dd.max()),'sessions':len(daily),'method':'Equal-weight daily rebalanced paper portfolio; 60-session covariance; no fees'}
