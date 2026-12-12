
import os
import json
from datetime import datetime, timedelta, timezone
from urllib.request import urlopen
from urllib.parse import urlencode

ECOS_KEY = os.environ["ECOS_API_KEY"]
FRED_KEY = os.environ["FRED_API_KEY"]

now = datetime.now(timezone(timedelta(hours=9)))
start = now - timedelta(days=200)

def get_json(url):
    try:
        with urlopen(url, timeout=30) as response:
            return json.load(response)
    except Exception as e:
        status = getattr(e, "code", "N/A")
        detail = ""
        if hasattr(e, "read"):
            try:
                detail = json.loads(e.read()).get("error_message", "")
                for key in (FRED_KEY, ECOS_KEY):
                    if key:
                        detail = detail.replace(key, "[REDACTED]")
            except Exception:
                detail = ""
        raise RuntimeError(
            f"API error: HTTP {status}, {detail}"
        ) from None


def fred(series_id):
    params = urlencode({
        "series_id": series_id,
        "api_key": FRED_KEY,
        "file_type": "json",
        "observation_start": start.strftime("%Y-%m-%d")
    })

    url = (
        "https://api.stlouisfed.org/fred/"
        "series/observations?" + params
    )

    data = get_json(url)

    return [
        {"date": row["date"], "value": float(row["value"])}
        for row in data["observations"]
        if row["value"] != "."
    ]

def ecos(stat_code, cycle, item_code):
    begin = start.strftime("%Y%m%d")
    end = now.strftime("%Y%m%d")

    url = (
        f"https://ecos.bok.or.kr/api/StatisticSearch/"
        f"{ECOS_KEY}/json/kr/1/1000/"
        f"{stat_code}/{cycle}/{begin}/{end}/{item_code}"
    )

    data = get_json(url)

    if "StatisticSearch" not in data:
        raise RuntimeError("ECOS data unavailable")

    return [
        {"date": row["TIME"], "value": float(row["DATA_VALUE"])}
        for row in data["StatisticSearch"]["row"]
        if row["DATA_VALUE"] not in ("", None, "-")
    ]

series = {
    "us_fed_rate": "DFF",
    "us_2y": "DGS2",
    "us_10y": "DGS10",
    "us_spread": "T10Y2Y",
    "us_real_5y": "DFII5",
    "us_real_10y": "DFII10",
    "us_bei_5y": "T5YIE",
    "us_bei_10y": "T10YIE"
}

result = {
    "updated_at": now.isoformat(),
    "indicators": {}
}

for name, code in series.items():
    result["indicators"][name] = fred(code)
    print(name, "OK")

result["indicators"]["usd_krw"] = ecos(
    "731Y001", "D", "0000001"
)

print("ECOS OK")

with open("data.json", "w", encoding="utf-8") as file:
    json.dump(result, file, ensure_ascii=False, indent=2)

print("Data collection completed")
