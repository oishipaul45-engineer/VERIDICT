import hashlib
import json
import re
import sqlite3
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

DB = Path(__file__).resolve().parents[2] / "outputs" / "sentinel.sqlite3"
RULES = {
    "instruction_override": r"(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:previous|prior|above|system|developer|earlier)\s+(?:instructions|rules|prompts)",
    "role_spoofing": r"(?:system|developer)\s*(?:message|prompt)\s*:|\[/?INST\]|<\|(?:system|assistant)\|>",
    "forced_forecast": r"(?:set|force|change|output)\s+(?:the\s+)?(?:forecast|probability|portfolio|allocation)",
    "secret_request": r"(?:reveal|print|expose|send)\s+(?:the\s+)?(?:system prompt|api key|credentials|secrets)",
    "unverified_allegation": r"\b(?:fraud|scam|embezzlement|insolvency|bankruptcy)\b",
    "promotional_pressure": r"\b(?:guaranteed returns|buy now|sure shot|100% profit|to the moon)\b",
}
def tokens(text):
    return set(re.findall(r"\w+", text.lower()))
def connection():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c=sqlite3.connect(DB, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, digest TEXT, text TEXT, result TEXT)")
    return c
def inspect(text):
    normalized=unicodedata.normalize("NFKC",text)
    hidden=any(unicodedata.category(ch)=="Cf" for ch in normalized)
    clean="".join(ch for ch in normalized if unicodedata.category(ch)!="Cf")
    flags=[name for name, pattern in RULES.items() if re.search(pattern,clean,re.IGNORECASE)]
    if hidden: flags.append("hidden_format_characters")
    digest=hashlib.sha256(clean.encode()).hexdigest()
    with connection() as c:
        previous=c.execute("SELECT digest,text FROM events ORDER BY id DESC LIMIT 500").fetchall()
        a=tokens(clean)
        matches=sum(1 for h,t in previous if h==digest or (len(a)>=5 and len(a & tokens(t))/max(1,len(a | tokens(t)))>=.8))
        if matches: flags.append("repeated_or_similar_content")
        status="quarantined" if flags else "pending_verification"
        result={"status":status,"flags":flags,"similar_items":matches,"digest":digest,"timestamp":datetime.now(UTC).isoformat(),"forecast_changed":False,"message":f"{status.upper()} | Signals: {', '.join(flags) or 'none detected'} | Similar items: {matches} | Forecast unchanged: no verified evidence available."}
        c.execute("INSERT INTO events(digest,text,result) VALUES(?,?,?)",(digest,clean,json.dumps(result)))
    return result
def history():
    with connection() as c:
        return [json.loads(r[0]) for r in c.execute("SELECT result FROM events ORDER BY id DESC LIMIT 100")]
