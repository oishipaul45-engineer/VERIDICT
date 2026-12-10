"""Isolated regression checks for the original forecast and deterministic tribunal."""
import datetime as dt
import json
import sqlite3

import numpy as np
import pytest
from fastapi import HTTPException

from backend import forecast, tribunal


def test_original_forecast_chronological_calibration(tmp_path, monkeypatch):
    db = tmp_path / 'market.sqlite3'
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE sources(symbol, sector, url, fetched_at)')
        conn.execute('CREATE TABLE prices(symbol, ts, close, adjusted)')
        for symbol, phase in [('^NSEI', 0), ('HDFCBANK.NS', 1), ('TCS.NS', 2)]:
            conn.execute('INSERT INTO sources VALUES(?,?,?,?)', (symbol, 'fixture', 'https://example.invalid', 'fixture'))
            for i in range(500):
                stamp = int((dt.datetime(2023, 1, 1, tzinfo=dt.UTC) + dt.timedelta(days=i)).timestamp())
                price = float(100 * np.exp(.0005*i + (0 if phase == 0 else .08*np.sin(i/12+phase))))
                conn.execute('INSERT INTO prices VALUES(?,?,?,?)', (symbol, stamp, price, price if i % 2 else None))
    monkeypatch.setattr(forecast, 'DB', db)
    result = forecast.run()
    assert result['calibration_start'] < result['test_start']
    assert all(result[k] > 0 for k in ('train_rows','calibration_rows','test_rows'))
    assert all(0 <= result[k] <= 1 for k in ('brier','baseline_brier','accuracy'))
    assert [f['symbol'] for f in result['forecasts']] == ['HDFCBANK.NS','TCS.NS']
    for row in result['forecasts']:
        assert 0 <= row['probability_outperform'] <= 1
        assert row['horizon_sessions'] == 20
        assert row['as_of'] == (dt.date(2023,1,1)+dt.timedelta(days=499)).isoformat()
        assert row['direction'] == ('outperform' if row['probability_outperform'] >= .5 else 'underperform')
    assert not (tmp_path / 'forecasts.json').exists()


@pytest.mark.parametrize('votes,expected', [([None,1],'INCONCLUSIVE'),([1,1],'UPSIDE THESIS'),([-1,-1],'DOWNSIDE THESIS'),([1,-1],'CONTESTED')])
def test_adjudication(votes, expected):
    assert tribunal.adjudicate([{'vote':v} for v in votes]) == expected


@pytest.fixture
def evidence_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(tribunal,'ROOT',tmp_path)
    (tmp_path/'data').mkdir()
    rows = [{'symbol':s,'as_of':'2024-01-01','fetched_at':'fixture','source':'https://example.invalid','annualized_volatility_pct':v} for s,v in [('HDFCBANK.NS',25),('^NSEI',15)]]
    report = {'model':'fixture','limitations':'synthetic','forecasts':[{'symbol':'HDFCBANK.NS','as_of':'2024-01-01','fetched_at':'fixture','probability_outperform':.7,'relative_return_20d':.03,'source':'https://example.invalid','benchmark_source':'https://example.invalid','horizon_sessions':20}]}
    path=tmp_path/'data'/'forecasts.json'
    path.write_text(json.dumps(report),encoding='utf-8')
    monkeypatch.setattr(tribunal,'snapshot',lambda:rows)
    return rows,report,path


@pytest.mark.parametrize('p,relative,verdict',[(.7,.03,'UPSIDE THESIS'),(.3,-.03,'DOWNSIDE THESIS'),(.7,-.03,'CONTESTED')])
def test_tribunal_evidence_and_ablation(evidence_fixture,p,relative,verdict):
    _rows,report,path=evidence_fixture
    report['forecasts'][0].update(probability_outperform=p,relative_return_20d=relative)
    path.write_text(json.dumps(report),encoding='utf-8')
    result=tribunal.tribunal('hdfcbank')
    assert result['verdict']==verdict
    assert result['judge']['contradiction']==(verdict=='CONTESTED')
    assert result['evidence'][2]['vote'] is None
    assert len(result['survival'])==3
    assert result['stability']==pytest.approx(1/3)
    assert len(result['audit_id'])==16


@pytest.mark.parametrize('case,status',[('unknown',404),('market',503),('file',503),('forecast',503),('stale',409)])
def test_tribunal_rejects_unavailable_evidence(evidence_fixture,case,status):
    rows,report,path=evidence_fixture
    symbol='HDFCBANK.NS'
    if case=='unknown': symbol='UNKNOWN_FIXTURE.NS'
    elif case=='market': rows.pop()
    elif case=='file': path.unlink()
    elif case=='forecast':
        report['forecasts']=[]
        path.write_text(json.dumps(report),encoding='utf-8')
    elif case=='stale': rows[0]['fetched_at']='different'
    with pytest.raises(HTTPException) as exc:
        tribunal.tribunal(symbol)
    assert exc.value.status_code==status
