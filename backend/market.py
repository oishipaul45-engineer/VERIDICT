import concurrent.futures as cf
import datetime as dt
import json, sqlite3, time, math
from pathlib import Path
import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / 'data' / 'market.sqlite3'
GROUPS = {'Technology':['TCS','INFY','HCLTECH','WIPRO'], 'Financials':['HDFCBANK','ICICIBANK','SBIN','AXISBANK'], 'Energy':['RELIANCE','ONGC','NTPC','POWERGRID'], 'Healthcare':['SUNPHARMA','DRREDDY','CIPLA','DIVISLAB'], 'Consumer':['HINDUNILVR','ITC','NESTLEIND','BRITANNIA']}
UNIVERSE = {s+'.NS': sector for sector, names in GROUPS.items() for s in names}
UNIVERSE['^NSEI'] = 'Benchmark'

def fetch(symbol):
    url = 'https://query1.finance.yahoo.com/v8/finance/chart/' + symbol
    params = {'range':'2y','interval':'1d'}
    with httpx.Client(timeout=30, headers={'User-Agent':'Mozilla/5.0'}) as client:
        r = client.get(url, params=params)
        r.raise_for_status()
        result = r.json()['chart']['result'][0]
    q = result['indicators']['quote'][0]
    adj = result['indicators'].get('adjclose',[{}])[0].get('adjclose',[])
    rows = []
    for i,t in enumerate(result['timestamp']):
        c = q['close'][i]
        if c is None or not math.isfinite(c) or c <= 0: continue
        a = adj[i] if i < len(adj) else None
        rows.append((symbol,t,c,a,q['volume'][i]))
    if not rows: raise ValueError('No usable prices')
    return rows, str(r.url), dt.datetime.now(dt.timezone.utc).isoformat()

def refresh():
    DB.parent.mkdir(exist_ok=True)
    with sqlite3.connect(DB) as db:
        db.execute('CREATE TABLE IF NOT EXISTS prices(symbol TEXT, ts INTEGER, close REAL, adjusted REAL, volume INTEGER, PRIMARY KEY(symbol,ts))')
        db.execute('CREATE TABLE IF NOT EXISTS sources(symbol TEXT PRIMARY KEY, sector TEXT, url TEXT, fetched_at TEXT)')
        with cf.ThreadPoolExecutor(max_workers=3) as pool:
            futures = {pool.submit(fetch,s):s for s in UNIVERSE}
            for f in cf.as_completed(futures):
                s = futures[f]
                try:
                    rows,url,stamp = f.result()
                    db.executemany('INSERT OR REPLACE INTO prices VALUES(?,?,?,?,?)',rows)
                    db.execute('INSERT OR REPLACE INTO sources VALUES(?,?,?,?)',(s,UNIVERSE[s],url,stamp))
                    db.commit()
                    print(s, len(rows), 'records', flush=True)
                except Exception as e: print(s,'FAILED:',e,flush=True)

def snapshot():
    if not DB.exists(): return []
    out=[]
    with sqlite3.connect(DB) as db:
        for s,sector,url,stamp in db.execute('SELECT * FROM sources ORDER BY symbol'):
            rows=db.execute('SELECT ts,close,adjusted FROM prices WHERE symbol=? ORDER BY ts',(s,)).fetchall()
            if len(rows)<2: continue
            p=np.array([r[2] if r[2] is not None and r[2]>0 else r[1] for r in rows])
            ret=np.diff(np.log(p))
            out.append(dict(symbol=s,sector=sector,price=rows[-1][1],currency='INR' if s!='^NSEI' else 'index points',as_of=dt.datetime.fromtimestamp(rows[-1][0],dt.timezone.utc).isoformat(),fetched_at=stamp,source=url,records=len(rows),return_20d_pct=float((p[-1]/p[-21]-1)*100) if len(p)>20 else None,annualized_volatility_pct=float(np.std(ret[-60:])*np.sqrt(252)*100)))
    return out

if __name__=='__main__':
    refresh()
    print(json.dumps(snapshot(),indent=2))
    print('MARKET SNAPSHOT:',len(snapshot()),'symbols')
