import datetime as dt
import json
import sqlite3

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .market import DB

H=20


def prepare_training_rows(series):
    """Construct features and forward labels on common trading dates."""
    benchmark=series['^NSEI']; rows=[]; latest=[]
    for s,prices in series.items():
        if s=='^NSEI': continue
        dates=sorted(prices.keys() & benchmark.keys())
        p=np.array([prices[d] for d in dates]); b=np.array([benchmark[d] for d in dates]); rel=np.log(p/b)
        for i in range(60,len(dates)):
            x=[rel[i]-rel[i-k] for k in (5,20,60)] + [float(np.std(np.diff(np.log(p[i-20:i+1])))),float(np.std(np.diff(rel[i-20:i+1]))),float(np.log(b[i]/b[i-20]))]
            if i+H<len(dates): rows.append((dates[i],dates[i+H],x,int(rel[i+H]>rel[i])))
            if i==len(dates)-1: latest.append((s,dates[i],x))
    return rows, latest


def run():
    with sqlite3.connect(DB) as db:
        sources={s:(sector,url,stamp) for s,sector,url,stamp in db.execute('SELECT * FROM sources')}
        series={}
        for s,t,c,a in db.execute('SELECT symbol,ts,close,adjusted FROM prices ORDER BY ts'):
            p=a if a is not None and a>0 else c
            if p>0 and np.isfinite(p):
                series.setdefault(s,{})[dt.datetime.fromtimestamp(t,dt.UTC).date().isoformat()]=p
    rows, latest = prepare_training_rows(series)
    days=sorted({r[0] for r in rows}); cut1=days[int(len(days)*.6)]; cut2=days[int(len(days)*.8)]
    train=[r for r in rows if r[1]<cut1]; cal=[r for r in rows if r[0]>=cut1 and r[1]<cut2]; test=[r for r in rows if r[0]>=cut2]
    def xy(rs): return np.array([r[2] for r in rs]),np.array([r[3] for r in rs])
    X,y=xy(train); model=make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000)); model.fit(X,y)
    Xc,yc=xy(cal); calibrator=LogisticRegression(max_iter=1000).fit(model.decision_function(Xc).reshape(-1,1),yc)
    def predict(x): return calibrator.predict_proba(model.decision_function(np.asarray(x)).reshape(-1,1))[:,1]
    Xt,yt=xy(test); probs=predict(Xt); base=float(np.mean(y)); forecasts=[]
    for s,d,x in latest:
        prob=float(predict([x])[0]); sector,url,stamp=sources[s]
        forecasts.append({'symbol': s,'sector': sector,'as_of': d,'horizon_sessions': H,'probability_outperform': prob,'direction': 'outperform' if prob>=.5 else 'underperform','source': url,'benchmark_source': sources['^NSEI'][1],'fetched_at': stamp,'relative_return_20d': float(np.expm1(x[1]))})
    return {'model': 'Pooled logistic regression + chronological sigmoid calibration','target': '20-session relative adjusted-price return vs Nifty 50','train_rows': len(train),'calibration_rows': len(cal),'test_rows': len(test),'calibration_start': cut1,'test_start': cut2,'brier': float(brier_score_loss(yt,probs)),'baseline_brier': float(np.mean((yt-base)**2)),'accuracy': float(np.mean((probs>=.5)==yt)),'limitations': 'Overlapping outcomes; selected current universe; historical adjusted data may be revised; price-only model, not investment advice.','forecasts': sorted(forecasts,key=lambda r:r['symbol'])}

if __name__=='__main__':
    result=run(); path=DB.parent/'forecasts.json'; path.write_text(json.dumps(result,indent=2),encoding='utf-8'); print(json.dumps({k:v for k,v in result.items() if k!='forecasts'},indent=2)); print('FORECASTS:',len(result['forecasts']))
