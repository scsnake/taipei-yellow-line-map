"""Fetch official Taipei and New Taipei parking files and inspect structure/parsing."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import httpx
import pdfplumber
import shapefile
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw"
PROCESSED_DIR = BASE_DIR / "processed"

BOTE_HOLIDAY_PAGE = "https://bote.gov.taipei/cp.aspx?n=9701958ED38A3052&s=1CEDB4F571AD028A"
BOTE_EXTEND_PDF = (
    "https://www-ws.gov.taipei/001/Upload/public/MMO/ENGBOTE/"
    "%E7%A6%81%E5%81%9C%E7%B4%85%E9%BB%83%E7%B7%9A%E5%BB%B6%E9%95%B7"
    "%EF%BC%88%E6%88%96%E7%B8%AE%E7%9F%AD%EF%BC%89%E7%AE%A1%E5%88%B6"
    "%E8%B7%AF%E6%AE%B5%E5%BD%99%E6%95%B4%E8%A1%A8.pdf"
)
TAIPEI_SHP_URL = (
    "https://data.taipei/api/frontstage/tpeod/dataset/resource.download"
    "?rid=48d59dbf-7056-42e2-94b1-41f41169b886"
)
NTPC_STATS_PAGE = (
    "https://www.traffic.ntpc.gov.tw/home.jsp"
    "?act=be4f48068b2b0031&dataserno=28dc758349377e0963181974dee499ce&id=ae62173b3896f185"
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def download_file(client: httpx.Client, url: str, dest: Path) -> dict:
    resp = client.get(url, follow_redirects=True)
    resp.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(resp.content)
    return {
        "url": str(resp.url),
        "requested_url": url,
        "bytes": len(resp.content),
        "sha256": sha256_bytes(resp.content),
        "last_modified": resp.headers.get("last-modified"),
        "content_type": resp.headers.get("content-type"),
        "file": str(dest.relative_to(BASE_DIR)),
    }


def find_bote_holiday_pdf(client: httpx.Client) -> tuple[str, str]:
    resp = client.get(BOTE_HOLIDAY_PAGE, follow_redirects=True)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for a in soup.find_all("a", href=True):
        txt = a.get_text(" ", strip=True)
        href = a["href"]
        if "假日開放黃線停車路段" in txt and ".pdf" in href.lower():
            return urljoin(BOTE_HOLIDAY_PAGE, href), txt
    raise RuntimeError("Could not find 假日開放黃線停車路段 PDF link on BOTE page")


def find_ntpc_night_red_pdf(client: httpx.Client) -> tuple[str, str]:
    resp = client.get(NTPC_STATS_PAGE, follow_redirects=True)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "uploaddowndoc" in href.lower() and "pdf" in href.lower():
            return urljoin(NTPC_STATS_PAGE, href), a.get_text(" ", strip=True) or href
    raise RuntimeError("Could not find NTPC night red-line PDF link")


def clean_cell(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", val)).strip()


def parse_taipei_holiday_pdf(pdf_path: Path) -> list[dict]:
    """Extract all rows from BOTE 假日開放黃線停車路段 PDF, merging wrapped sub-rows."""
    rows: list[dict] = []
    current: dict | None = None
    with pdfplumber.open(pdf_path) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            tables = page.extract_tables()
            for table in tables:
                for raw_row in table:
                    cells = [clean_cell(c) for c in raw_row]
                    if not any(cells):
                        continue
                    if cells[0] == "編號" or cells[0].startswith("表二十三"):
                        continue
                    while len(cells) < 10:
                        cells.append("")
                    col_id = cells[0]
                    if col_id.isdigit():
                        current = {
                            "id": int(col_id),
                            "page": page_idx,
                            "district": cells[1],
                            "road": cells[2],
                            "direction": cells[3],
                            "start_ref": cells[4],
                            "start_addr": cells[5],
                            "end_ref": cells[6],
                            "end_addr": cells[7],
                            "open_hours": cells[8],
                            "note": cells[9],
                            "sub_segments": [],
                        }
                        rows.append(current)
                    elif cells[1] and cells[2] and current is not None:
                        # Row with missing border in col 0 (e.g. row 57 on page 5)
                        current = {
                            "id": current["id"] + 1,
                            "page": page_idx,
                            "district": cells[1],
                            "road": cells[2],
                            "direction": cells[3],
                            "start_ref": cells[4],
                            "start_addr": cells[5],
                            "end_ref": cells[6],
                            "end_addr": cells[7],
                            "open_hours": cells[8],
                            "note": cells[9],
                            "sub_segments": [],
                        }
                        rows.append(current)
                    elif current is not None:
                        # Skip phantom empty continuation rows at page breaks
                        if not any(cells[3:]):
                            continue
                        sub = {
                            "direction": cells[3] or current["direction"],
                            "start_ref": cells[4] or current["start_ref"],
                            "start_addr": cells[5],
                            "end_ref": cells[6] or current["end_ref"],
                            "end_addr": cells[7],
                            "open_hours": cells[8] or current["open_hours"],
                            "note": cells[9],
                        }
                        current["sub_segments"].append(sub)
    return rows


def inspect_taipei_shp(zip_path: Path) -> dict:
    extract_dir = RAW_DIR / "taipei_shp"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(extract_dir)
    shp_files = list(extract_dir.rglob("*.shp"))
    if not shp_files:
        return {"error": "No .shp file found"}
    shp_path = shp_files[0]
    prj_path = shp_path.with_suffix(".prj")
    prj_text = prj_path.read_text(encoding="utf-8", errors="replace") if prj_path.exists() else ""

    # Try big5/cp950 and utf-8 for dbf
    for enc in ("utf-8", "cp950"):
        try:
            sf = shapefile.Reader(str(shp_path), encoding=enc)
            fields = [f[0] for f in sf.fields[1:]]
            total = len(sf)
            patype_counts: dict[str, int] = {}
            holiday_hits = []
            holiday_count = 0
            samples = []
            for idx, rec in enumerate(sf.iterRecords()):
                d = dict(zip(fields, rec))
                pt = str(d.get("PATYPE", ""))
                patype_counts[pt] = patype_counts.get(pt, 0) + 1
                memo = str(d.get("MEMO", "") or "")
                if idx < 3:
                    samples.append(d)
                if any(k in memo for k in ("假日", "開放", "例假")):
                    holiday_count += 1
                    if len(holiday_hits) < 10:
                        holiday_hits.append(d)
            return {
                "encoding": enc,
                "shp_file": shp_path.name,
                "prj": prj_text[:200],
                "fields": fields,
                "total_records": total,
                "patype_counts": patype_counts,
                "holiday_memo_total": holiday_count,
                "holiday_memo_samples": holiday_hits,
                "first_3_samples": samples,
            }
        except UnicodeDecodeError:
            continue
    return {"error": "Failed to decode DBF"}


def inspect_simple_pdf(pdf_path: Path, max_sample: int = 5) -> dict:
    with pdfplumber.open(pdf_path) as pdf:
        pages = len(pdf.pages)
        rows = []
        headers = None
        for p in pdf.pages:
            for t in p.extract_tables():
                for r in t:
                    cells = [clean_cell(c) for c in r]
                    if not any(cells):
                        continue
                    if headers is None and any(k in "".join(cells) for k in ("編號", "行政區", "路段")):
                        headers = cells
                    else:
                        rows.append(cells)
        return {
            "pages": pages,
            "headers": headers,
            "row_count": len(rows),
            "sample_rows": rows[:max_sample],
        }


def main(refresh: bool = False) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    manifest_path = RAW_DIR / "manifest.json"
    if not refresh and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        with httpx.Client(timeout=60.0, verify=False, headers={"User-Agent": "Mozilla/5.0"}) as client:
            bote_pdf_url, bote_label = find_bote_holiday_pdf(client)
            ntpc_pdf_url, ntpc_label = find_ntpc_night_red_pdf(client)

            manifest = {
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "sources": {
                    "taipei_holiday_yellow": {
                        "landing_page": BOTE_HOLIDAY_PAGE,
                        "link_label": bote_label,
                        **download_file(client, bote_pdf_url, RAW_DIR / "taipei_holiday_yellow.pdf"),
                    },
                    "taipei_extend_shorten": {
                        **download_file(client, BOTE_EXTEND_PDF, RAW_DIR / "taipei_extend_shorten.pdf"),
                    },
                    "taipei_red_yellow_shp": {
                        **download_file(client, TAIPEI_SHP_URL, RAW_DIR / "taipei_red_yellow_shp.zip"),
                    },
                    "ntpc_night_red": {
                        "landing_page": NTPC_STATS_PAGE,
                        "link_label": ntpc_label,
                        **download_file(client, ntpc_pdf_url, RAW_DIR / "ntpc_night_red.pdf"),
                    },
                },
            }

        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    taipei_rows = parse_taipei_holiday_pdf(RAW_DIR / "taipei_holiday_yellow.pdf")
    (PROCESSED_DIR / "taipei_holiday_yellow.json").write_text(
        json.dumps(taipei_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    ids = [r["id"] for r in taipei_rows]
    missing_ids = sorted(set(range(1, 100)) - set(ids))

    shp_report = inspect_taipei_shp(RAW_DIR / "taipei_red_yellow_shp.zip")
    ntpc_report = inspect_simple_pdf(RAW_DIR / "ntpc_night_red.pdf")
    extend_report = inspect_simple_pdf(RAW_DIR / "taipei_extend_shorten.pdf")

    report = {
        "taipei_holiday_yellow": {
            "label": manifest["sources"]["taipei_holiday_yellow"]["link_label"],
            "rows_parsed": len(taipei_rows),
            "expected_ids_1_to_99_missing": missing_ids,
            "with_sub_segments": sum(1 for r in taipei_rows if r["sub_segments"]),
            "sample_rows": taipei_rows[:3],
        },
        "taipei_shp": shp_report,
        "ntpc_night_red": ntpc_report,
        "taipei_extend_shorten": extend_report,
    }
    (PROCESSED_DIR / "inspection_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    import sys

    main(refresh="--refresh" in sys.argv)
