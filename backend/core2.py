from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from backend.market import snapshot, refresh, DB
from backend.forecast import run
from backend.security.sentinel import inspect
import json, threading, sqlite3, numpy as np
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
        failed=[x['symbol'] for x in after if before.get(x['symbol'])==x['fetched_at']]
        if len(after)!=21 or failed: raise HTTPException(503,{'message':'Partial refresh; forecasts not updated','unchanged':failed})
        result=run(); path=DB.parent/'forecasts.json'; tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(result),encoding='utf-8'); tmp.replace(path)
        return {'updated':len(after),'fetched_at':max(x['fetched_at'] for x in after)}
    finally: lock.release()
@router.get('/risk')
def risk():
    with sqlite3.connect(DB) as c: rows=c.execute('SELECT symbol,ts,adjusted FROM prices WHERE adjusted>0 ORDER BY ts').fetchall()
    data={}
    for s,t,v in rows: data.setdefault(s,{})[t]=v
    stocks=sorted(s for s in data if s!='^NSEI'); dates=sorted(set.intersection(*(set(data[s]) for s in stocks)))
    if len(dates)<61: raise HTTPException(503,'Insufficient aligned history')
    r=np.diff(np.log([[data[s][t] for t in dates] for s in stocks]),axis=1); r=np.expm1(r); cov=np.cov(r[:,-60:])*252
    w=np.ones(len(stocks))/len(stocks); daily=w@r; wealth=np.cumprod(1+daily); dd=1-wealth/np.maximum.accumulate(np.r_[1,wealth])[1:]
    return {'symbols':stocks,'weights':w.tolist(),'annual_volatility':float(np.sqrt(w@cov@w)),'historical_drawdown':float(dd.max()),'sessions':len(daily),'method':'Equal-weight daily rebalanced paper portfolio; 60-session covariance; no fees'}
