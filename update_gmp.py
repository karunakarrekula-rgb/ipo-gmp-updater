import os
import re
from datetime import datetime, timezone
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from supabase import create_client, Client
from supabase.client import ClientOptions

raw_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
parsed_url = urlparse(raw_url)
print(f"SUPABASE debug -> scheme={parsed_url.scheme} host={parsed_url.netloc} path={parsed_url.path}")

SUPABASE_URL = raw_url
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip()
options = ClientOptions(schema="public")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY, options=options)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

REGISTRAR_MAP = {
    "kfintech": ("KFin Technologies", "https://ipostatus.kfintech.com/"),
    "kfin": ("KFin Technologies", "https://ipostatus.kfintech.com/"),
    "mufg": ("MUFG Intime", "https://in.mpms.mufg.com/Initial_Offer/public-issues.html"),
    "link intime": ("MUFG Intime", "https://in.mpms.mufg.com/Initial_Offer/public-issues.html"),
    "bigshare": ("Bigshare Services", "https://ipo.bigshareonline.com/IPO_Status.html"),
    "bse": ("BSE India", "https://www.bseindia.com/investors/appli_check.aspx"),
}

def clean_number(text: str) -> float:
    if not text:
        return 0.0
    match = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return float(match.group(0)) if match else 0.0

def detect_registrar(text: str):
    low = (text or "").lower()
    for key, (name, url) in REGISTRAR_MAP.items():
        if key in low:
            return name, url
    return "BSE India", "https://www.bseindia.com/investors/appli_check.aspx"

def fetch_ipo_gmp_data():
    url = "https://www.investorgain.com/report/live-ipo-gmp/331/"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table")
    if not table:
        print("No table found on page.")
        return []

    records = []
    rows = table.find_all("tr")[1:]

    for row in rows:
        cols = [td.get_text(" ", strip=True) for td in row.find_all("td")]
        if len(cols) < 5:
            continue

        raw_name = cols[0]
        category = "SME" if "SME" in raw_name.upper() else "Mainboard"
        clean_name = re.sub(
            r"\s*(BSE SME|NSE SME|SME|Mainboard|IPO)\s*", " ", raw_name, flags=re.I
        ).strip()
        if not clean_name:
            continue

        price_band = cols[1]
        issue_price = clean_number(price_band)
        gmp = clean_number(cols[2])

        est_listing_price = round(issue_price + gmp, 2) if issue_price else 0
        est_listing_gain_pct = (
            round((gmp / issue_price) * 100, 2) if issue_price else 0
        )

        row_text = " ".join(cols).lower()
        if "listed" in row_text:
            status = "Listed"
        elif "open" in row_text:
            status = "Live"
        elif "close" in row_text:
            status = "Closed"
        else:
            status = "Upcoming"

        registrar_name, allotment_url = detect_registrar(row_text)

        records.append({
            "name": clean_name,
            "category": category,
            "status": status,
            "price_band": price_band,
            "issue_price": issue_price,
            "gmp": gmp,
            "est_listing_price": est_listing_price,
            "est_listing_gain_pct": est_listing_gain_pct,
            "registrar_name": registrar_name,
            "allotment_url": allotment_url,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

    return records

def sync_to_supabase(records):
    if not records:
        print("No records to sync.")
        return
    unique_records = {r["name"]: r for r in records if r.get("name")}
    payload = list(unique_records.values())
    supabase.table("ipos").upsert(payload, on_conflict="name").execute()
    print(f"Synced {len(payload)} IPO records successfully.")

if __name__ == "__main__":
    data = fetch_ipo_gmp_data()
    sync_to_supabase(data)
