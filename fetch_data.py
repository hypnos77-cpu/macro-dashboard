
import os
import json
from datetime import datetime, timedelta, timezone
from urllib.request import urlopen
from urllib.parse import urlencode

ECOS_KEY = os.environ["ECOS_API_KEY"].strip()
FRED_KEY = os.environ["FRED_API_KEY"].strip()

now = datetime.now(timezone(timedelta(hours=9)))
start = now - timedelta(days=730)


def get_json(url):
    try:
        with urlopen(url, timeout=30) as response:
            return json.load(response)
    except Exception as e:
        status = getattr(e, "code", "N/A")
        detail = ""
        if hasattr(e, "read"):
            try:
                detail = json.loads(e.read()).get(
                    "error_message", ""
                )
                for key in (FRED_KEY, ECOS_KEY):
                    if key:
                        detail = detail.replace(
                            key, "[REDACTED]"
                        )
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

    rows = [
        {"date": row["date"], "value": float(row["value"])}
        for row in data["observations"]
        if row["value"] != "."
    ]

    if not rows:
        raise RuntimeError(f"No FRED data: {series_id}")

    return sorted(rows, key=lambda row: row["date"])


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
        code = data.get("RESULT", {}).get("CODE", "UNKNOWN")
        raise RuntimeError(
            f"ECOS error: {stat_code}/{item_code}: {code}"
        )

    rows = []

    for row in data["StatisticSearch"]["row"]:
        try:
            value = float(row["DATA_VALUE"])
            date = datetime.strptime(
                row["TIME"], "%Y%m%d"
            ).strftime("%Y-%m-%d")

            rows.append({
                "date": date,
                "value": value
            })
        except (ValueError, TypeError):
            continue

    if not rows:
        raise RuntimeError(
            f"No ECOS data: {stat_code}/{item_code}"
        )

    return sorted(rows, key=lambda row: row["date"])


def find_kr_1y():
    url = (
        f"https://ecos.bok.or.kr/api/StatisticItemList/"
        f"{ECOS_KEY}/json/kr/1/1000/817Y002"
    )

    data = get_json(url)

    rows = data.get(
        "StatisticItemList", {}
    ).get("row", [])

    for row in rows:
        name = row.get("ITEM_NAME", "").replace(" ", "")

        if name in ("국고채(1년)", "국고채1년"):
            return row["ITEM_CODE"]

    raise RuntimeError("Korean 1Y bond item not found")


def spread(long_rows, short_rows):
    long_map = {
        row["date"]: row["value"]
        for row in long_rows
    }

    short_map = {
        row["date"]: row["value"]
        for row in short_rows
    }

    dates = sorted(
        set(long_map) & set(short_map)
    )

    if not dates:
        raise RuntimeError("No matching spread dates")

    return [
        {
            "date": date,
            "value": round(
                (long_map[date] - short_map[date]) * 100,
                2
            )
        }
        for date in dates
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

indicators = result["indicators"]

for name, code in series.items():
    indicators[name] = fred(code)
    print(name, "OK")

kr_series = {
    "usd_krw": ("731Y001", "D", "0000001"),
    "kr_base_rate": ("722Y001", "D", "0101000"),
    "kr_1y": ("817Y002", "D", find_kr_1y()),
    "kr_3y": ("817Y002", "D", "010200000"),
    "kr_10y": ("817Y002", "D", "010210000"),
    "kr_corp_aa_3y": ("817Y002", "D", "010300000")
}

for name, codes in kr_series.items():
    indicators[name] = ecos(*codes)
    print(name, "OK")

indicators["kr_spread"] = spread(
    indicators["kr_10y"],
    indicators["kr_1y"]
)

print("kr_spread OK")

indicators["kr_credit_spread"] = spread(
    indicators["kr_corp_aa_3y"],
    indicators["kr_3y"]
)

print("kr_credit_spread OK")
# US Dollar Index (DXY)
try:
    from urllib.request import Request
    from zoneinfo import ZoneInfo
    from math import isfinite

    params = urlencode({
        "period1": int(start.timestamp()),
        "period2": int(now.timestamp()),
        "interval": "1d"
    })

    url = (
        "https://query1.finance.yahoo.com/v8/"
        "finance/chart/DX-Y.NYB?" + params
    )

    request = Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urlopen(request, timeout=30) as response:
        dxy_data = json.load(response)

    chart = dxy_data["chart"]["result"][0]
    timestamps = chart["timestamp"]
    prices = chart["indicators"]["quote"][0]["close"]

    rows = {}

    for ts, price in zip(timestamps, prices):
        if price is not None and isfinite(float(price)):
            date = datetime.fromtimestamp(
                ts, ZoneInfo("America/New_York")
            ).strftime("%Y-%m-%d")

            rows[date] = round(float(price), 4)

    if not rows:
        raise RuntimeError("No DXY data")

    indicators["us_dxy"] = [
        {"date": date, "value": value}
        for date, value in sorted(rows.items())
    ]

    print("us_dxy OK")

except Exception as e:
    print("us_dxy WARNING:", type(e).__name__)

    try:
        with open("data.json", encoding="utf-8") as file:
            previous = json.load(file)

        indicators["us_dxy"] = previous.get(
            "indicators", {}
        ).get("us_dxy", [])

    except (OSError, ValueError):
        indicators["us_dxy"] = []
with open("data.json", "w", encoding="utf-8") as file:
    json.dump(
        result,
        file,
        ensure_ascii=False,
        indent=2
    )

print("Data collection completed")
