import json
import sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from backend.market import fetch, DB, UNIVERSE

GROUPS = {
    "Banking": """
HDFCBANK ICICIBANK SBIN AXISBANK KOTAKBANK INDUSINDBK
FEDERALBNK IDFCFIRSTB YESBANK BANDHANBNK RBLBANK
KARURVYSYA SOUTHBANK BANKBARODA PNB CANBK UNIONBANK
INDIANB BANKINDIA CENTRALBK UCOBANK IOB MAHABANK PSB
""",
    "Financial services": """
BAJFINANCE BAJAJFINSV JIOFIN CHOLAFIN SHRIRAMFIN
MUTHOOTFIN MANAPPURAM LICHSGFIN PFC RECLTD
SBILIFE HDFCLIFE ICICIPRULI LICI HDFCAMC
""",
    "Technology": """
TCS INFY HCLTECH WIPRO TECHM LTIM PERSISTENT
COFORGE MPHASIS OFSS KPITTECH TATAELXSI
LTTS SONATSOFTW BSOFT
""",
    "Energy": """
RELIANCE ONGC NTPC POWERGRID IOC BPCL HINDPETRO
GAIL TATAPOWER ADANIPOWER JSWENERGY NHPC
""",
    "Healthcare": """
SUNPHARMA DRREDDY CIPLA DIVISLAB LUPIN AUROPHARMA
TORNTPHARM ZYDUSLIFE ALKEM GLENMARK BIOCON
APOLLOHOSP MAXHEALTH FORTIS LAURUSLABS
""",
    "Consumer": """
HINDUNILVR ITC NESTLEIND BRITANNIA DABUR
MARICO GODREJCP TATACONSUM COLPAL EMAMILTD
VBL RADICO
""",
    "Automobile": """
MARUTI M&M TATAMOTORS HYUNDAI BAJAJ-AUTO
HEROMOTOCO TVSMOTOR EICHERMOT ASHOKLEY
BALKRISIND MRF APOLLOTYRE EXIDEIND
MOTHERSON BOSCHLTD
""",
    "Metals and mining": """
TATASTEEL JSWSTEEL HINDALCO VEDL COALINDIA
NMDC SAIL JINDALSTEL NATIONALUM HINDZINC
MOIL RATNAMANI
""",
    "Infrastructure": """
LT ADANIPORTS GMRINFRA IRB NCC NBCC
RVNL IRCON RITES KEC KPIL GRINFRA
""",
    "Real estate": """
DLF GODREJPROP OBEROIRLTY PRESTIGE
PHOENIXLTD BRIGADE SOBHA LODHA
SUNTECK ANANTRAJ
""",
    "Telecommunications": """
BHARTIARTL IDEA INDUSTOWER TATACOM RAILTEL
""",
    "Consumer durables": """
TITAN HAVELLS VOLTAS BLUESTARCO CROMPTON
DIXON AMBER WHIRLPOOL VGUARD KAJARIACER
"""
}

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "data" / "expanded_universe.json"

universe = {
    symbol + ".NS": sector
    for sector, symbols in GROUPS.items()
    for symbol in symbols.split()
}

print("Candidate companies:", len(universe))

def download(item):
    symbol, sector = item

    try:
        rows, url, fetched_at = fetch(symbol)

        if len(rows) < 120:
            raise ValueError("Insufficient trading history")

        return {
            "symbol": symbol,
            "sector": sector,
            "rows": rows,
            "source": url,
            "fetched_at": fetched_at
        }

    except Exception as exc:
        return {
            "symbol": symbol,
            "sector": sector,
            "error": str(exc)
        }

verified = []
failed = []

with ThreadPoolExecutor(max_workers=3) as pool:
    jobs = [
        pool.submit(download, item)
        for item in universe.items()
    ]

    for job in as_completed(jobs):
        result = job.result()
        symbol = result["symbol"]

        if "error" in result:
            failed.append(result)
            print("UNAVAILABLE:", symbol, result["error"])
            continue

        # Preserve existing production sector labels.
        database_sector = UNIVERSE.get(
            symbol, result["sector"]
        )

        with sqlite3.connect(DB, timeout=30) as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO prices
                (symbol,ts,close,adjusted,volume)
                VALUES (?,?,?,?,?)
                """,
                result["rows"]
            )

            conn.execute(
                """
                INSERT OR REPLACE INTO sources
                (symbol,sector,url,fetched_at)
                VALUES (?,?,?,?)
                """,
                (
                    symbol,
                    database_sector,
                    result["source"],
                    result["fetched_at"]
                )
            )

        verified.append({
            "symbol": symbol,
            "sector": result["sector"],
            "records": len(result["rows"]),
            "source": result["source"]
        })

        print(
            "VERIFIED:",
            symbol,
            len(result["rows"]),
            "records"
        )

report = {
    "requested": len(universe),
    "verified": len(verified),
    "unavailable": len(failed),
    "companies": sorted(
        verified,
        key=lambda r:(r["sector"],r["symbol"])
    ),
    "failed": failed,
    "production_model_changed": False
}

OUTPUT.write_text(
    json.dumps(report,indent=2),
    encoding="utf-8"
)

print("\n=== EXPANSION REPORT ===")
print("Requested:", len(universe))
print("Verified:", len(verified))
print("Unavailable:", len(failed))
print("Saved:", OUTPUT)
