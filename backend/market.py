import concurrent.futures as cf
import datetime as dt
import json
import math
import os
import sqlite3
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get('VERIDICT_MARKET_DB', str(ROOT / 'data' / 'market.sqlite3')))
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
    return rows, str(r.url), dt.datetime.now(dt.UTC).isoformat()

def refresh():
    DB.parent.mkdir(parents=True, exist_ok=True)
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
        try:
            sources = db.execute('SELECT * FROM sources ORDER BY symbol').fetchall()
            for s,sector,url,stamp in sources:
                rows=db.execute('SELECT ts,close,adjusted FROM prices WHERE symbol=? ORDER BY ts',(s,)).fetchall()
                if len(rows)<2: continue
                p=np.array([r[2] if r[2] is not None and r[2]>0 else r[1] for r in rows])
                ret=np.diff(np.log(p))
                out.append({'symbol': s,'sector': sector,'price': rows[-1][1],'currency': 'INR' if s!='^NSEI' else 'index points','as_of': dt.datetime.fromtimestamp(rows[-1][0],dt.UTC).isoformat(),'fetched_at': stamp,'source': url,'records': len(rows),'return_20d_pct': float((p[-1]/p[-21]-1)*100) if len(p)>20 else None,'annualized_volatility_pct': float(np.std(ret[-60:])*np.sqrt(252)*100)})
        except sqlite3.OperationalError as exc:
            if 'no such table' not in str(exc): raise
            return []
    return out

# VERIDICT_EXPANDED_UNIVERSE_V9
UNIVERSE.update({'APOLLOTYRE.NS': 'Automobile', 'ASHOKLEY.NS': 'Automobile', 'BAJAJ-AUTO.NS': 'Automobile', 'BALKRISIND.NS': 'Automobile', 'BOSCHLTD.NS': 'Automobile', 'EICHERMOT.NS': 'Automobile', 'EXIDEIND.NS': 'Automobile', 'HEROMOTOCO.NS': 'Automobile', 'HYUNDAI.NS': 'Automobile', 'M&M.NS': 'Automobile', 'MARUTI.NS': 'Automobile', 'MOTHERSON.NS': 'Automobile', 'MRF.NS': 'Automobile', 'TVSMOTOR.NS': 'Automobile', 'AXISBANK.NS': 'Banking', 'BANDHANBNK.NS': 'Banking', 'BANKBARODA.NS': 'Banking', 'BANKINDIA.NS': 'Banking', 'CANBK.NS': 'Banking', 'CENTRALBK.NS': 'Banking', 'FEDERALBNK.NS': 'Banking', 'HDFCBANK.NS': 'Banking', 'ICICIBANK.NS': 'Banking', 'IDFCFIRSTB.NS': 'Banking', 'INDIANB.NS': 'Banking', 'INDUSINDBK.NS': 'Banking', 'IOB.NS': 'Banking', 'KARURVYSYA.NS': 'Banking', 'KOTAKBANK.NS': 'Banking', 'MAHABANK.NS': 'Banking', 'PNB.NS': 'Banking', 'PSB.NS': 'Banking', 'RBLBANK.NS': 'Banking', 'SBIN.NS': 'Banking', 'SOUTHBANK.NS': 'Banking', 'UCOBANK.NS': 'Banking', 'UNIONBANK.NS': 'Banking', 'YESBANK.NS': 'Banking', 'BRITANNIA.NS': 'Consumer', 'COLPAL.NS': 'Consumer', 'DABUR.NS': 'Consumer', 'EMAMILTD.NS': 'Consumer', 'GODREJCP.NS': 'Consumer', 'HINDUNILVR.NS': 'Consumer', 'ITC.NS': 'Consumer', 'MARICO.NS': 'Consumer', 'NESTLEIND.NS': 'Consumer', 'RADICO.NS': 'Consumer', 'TATACONSUM.NS': 'Consumer', 'VBL.NS': 'Consumer', 'AMBER.NS': 'Consumer durables', 'BLUESTARCO.NS': 'Consumer durables', 'CROMPTON.NS': 'Consumer durables', 'DIXON.NS': 'Consumer durables', 'HAVELLS.NS': 'Consumer durables', 'KAJARIACER.NS': 'Consumer durables', 'TITAN.NS': 'Consumer durables', 'VGUARD.NS': 'Consumer durables', 'VOLTAS.NS': 'Consumer durables', 'WHIRLPOOL.NS': 'Consumer durables', 'ADANIPOWER.NS': 'Energy', 'BPCL.NS': 'Energy', 'GAIL.NS': 'Energy', 'HINDPETRO.NS': 'Energy', 'IOC.NS': 'Energy', 'JSWENERGY.NS': 'Energy', 'NHPC.NS': 'Energy', 'NTPC.NS': 'Energy', 'ONGC.NS': 'Energy', 'POWERGRID.NS': 'Energy', 'RELIANCE.NS': 'Energy', 'TATAPOWER.NS': 'Energy', 'BAJAJFINSV.NS': 'Financial services', 'BAJFINANCE.NS': 'Financial services', 'CHOLAFIN.NS': 'Financial services', 'HDFCAMC.NS': 'Financial services', 'HDFCLIFE.NS': 'Financial services', 'JIOFIN.NS': 'Financial services', 'LICHSGFIN.NS': 'Financial services', 'LICI.NS': 'Financial services', 'MANAPPURAM.NS': 'Financial services', 'MUTHOOTFIN.NS': 'Financial services', 'PFC.NS': 'Financial services', 'RECLTD.NS': 'Financial services', 'SBILIFE.NS': 'Financial services', 'SHRIRAMFIN.NS': 'Financial services', 'ALKEM.NS': 'Healthcare', 'APOLLOHOSP.NS': 'Healthcare', 'AUROPHARMA.NS': 'Healthcare', 'BIOCON.NS': 'Healthcare', 'CIPLA.NS': 'Healthcare', 'DIVISLAB.NS': 'Healthcare', 'DRREDDY.NS': 'Healthcare', 'FORTIS.NS': 'Healthcare', 'GLENMARK.NS': 'Healthcare', 'LAURUSLABS.NS': 'Healthcare', 'LUPIN.NS': 'Healthcare', 'MAXHEALTH.NS': 'Healthcare', 'SUNPHARMA.NS': 'Healthcare', 'TORNTPHARM.NS': 'Healthcare', 'ZYDUSLIFE.NS': 'Healthcare', 'ADANIPORTS.NS': 'Infrastructure', 'GRINFRA.NS': 'Infrastructure', 'IRB.NS': 'Infrastructure', 'IRCON.NS': 'Infrastructure', 'KEC.NS': 'Infrastructure', 'KPIL.NS': 'Infrastructure', 'LT.NS': 'Infrastructure', 'NBCC.NS': 'Infrastructure', 'NCC.NS': 'Infrastructure', 'RITES.NS': 'Infrastructure', 'RVNL.NS': 'Infrastructure', 'COALINDIA.NS': 'Metals and mining', 'HINDALCO.NS': 'Metals and mining', 'HINDZINC.NS': 'Metals and mining', 'JINDALSTEL.NS': 'Metals and mining', 'JSWSTEEL.NS': 'Metals and mining', 'MOIL.NS': 'Metals and mining', 'NATIONALUM.NS': 'Metals and mining', 'NMDC.NS': 'Metals and mining', 'RATNAMANI.NS': 'Metals and mining', 'SAIL.NS': 'Metals and mining', 'TATASTEEL.NS': 'Metals and mining', 'VEDL.NS': 'Metals and mining', 'ANANTRAJ.NS': 'Real estate', 'BRIGADE.NS': 'Real estate', 'DLF.NS': 'Real estate', 'GODREJPROP.NS': 'Real estate', 'LODHA.NS': 'Real estate', 'OBEROIRLTY.NS': 'Real estate', 'PHOENIXLTD.NS': 'Real estate', 'PRESTIGE.NS': 'Real estate', 'SOBHA.NS': 'Real estate', 'SUNTECK.NS': 'Real estate', 'BSOFT.NS': 'Technology', 'COFORGE.NS': 'Technology', 'HCLTECH.NS': 'Technology', 'INFY.NS': 'Technology', 'KPITTECH.NS': 'Technology', 'LTTS.NS': 'Technology', 'MPHASIS.NS': 'Technology', 'OFSS.NS': 'Technology', 'PERSISTENT.NS': 'Technology', 'SONATSOFTW.NS': 'Technology', 'TATAELXSI.NS': 'Technology', 'TCS.NS': 'Technology', 'TECHM.NS': 'Technology', 'WIPRO.NS': 'Technology', 'BHARTIARTL.NS': 'Telecommunications', 'IDEA.NS': 'Telecommunications', 'INDUSTOWER.NS': 'Telecommunications', 'RAILTEL.NS': 'Telecommunications'})

def main():
    refresh()
    rows = snapshot()
    print(json.dumps(rows, indent=2))
    print('MARKET SNAPSHOT:', len(rows), 'symbols')


if __name__ == '__main__':
    main()
