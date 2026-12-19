"""Fetch Taiwan DGPA 2026-2027 holiday calendar JSON for client-side holiday detection."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

BASE_DIR = Path(__file__).resolve().parent
WEB_DATA_DIR = BASE_DIR.parent / "web" / "data"
YEARS = [2026, 2027]


def main() -> None:
    holidays: list[str] = []
    descriptions: dict[str, str] = {}

    with httpx.Client(timeout=20.0) as client:
        for yr in YEARS:
            url = f"https://cdn.jsdelivr.net/gh/ruyut/TaiwanCalendar/data/{yr}.json"
            resp = client.get(url)
            resp.raise_for_status()
            days = resp.json()
            for item in days:
                if item.get("isHoliday"):
                    ymd = str(item["date"])
                    holidays.append(ymd)
                    desc = (item.get("description") or "").strip()
                    if desc:
                        descriptions[ymd] = desc

    out = {
        "source": "Taiwan DGPA via ruyut/TaiwanCalendar",
        "years": YEARS,
        "holidays": holidays,
        "descriptions": descriptions,
    }
    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = WEB_DATA_DIR / "taiwan_holidays.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {out_path} ({len(holidays)} holiday dates across {YEARS})")


if __name__ == "__main__":
    main()
