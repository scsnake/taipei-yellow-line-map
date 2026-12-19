"""Recurrent official data checker for Taipei & New Taipei parking PDFs and DGPA calendar."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

import build_extra_layers
import build_geojson
import fetch_holidays
from fetch_and_inspect import (
    BASE_DIR,
    BOTE_EXTEND_PDF,
    BOTE_HOLIDAY_PAGE,
    NTPC_STATS_PAGE,
    PROCESSED_DIR,
    RAW_DIR,
    download_file,
    find_bote_holiday_pdf,
    find_ntpc_night_red_pdf,
    parse_taipei_holiday_pdf,
)
from parse_extra_layers import parse_taipei_extend_shorten


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    manifest_path = RAW_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"sources": {}}
    sources = manifest.setdefault("sources", {})

    changed: list[str] = []
    notes: list[str] = []

    with httpx.Client(timeout=60.0, verify=False, headers={"User-Agent": "Mozilla/5.0"}) as client:
        # 1. Taipei holiday yellow-line PDF (scrape landing HTML page for latest UUID link)
        bote_pdf_url, bote_label = find_bote_holiday_pdf(client)
        old_ty_sha = sources.get("taipei_holiday_yellow", {}).get("sha256", "")
        ty_tmp = RAW_DIR / "taipei_holiday_yellow.pdf.tmp"
        ty_meta = download_file(client, bote_pdf_url, ty_tmp)
        if ty_meta["sha256"] != old_ty_sha:
            ty_tmp.replace(RAW_DIR / "taipei_holiday_yellow.pdf")
            ty_meta["file"] = "raw/taipei_holiday_yellow.pdf"
            sources["taipei_holiday_yellow"] = {
                "landing_page": BOTE_HOLIDAY_PAGE,
                "link_label": bote_label,
                **ty_meta,
            }
            changed.append("taipei_holiday_yellow")
            notes.append(f"- **Taipei holiday yellow lines** updated: `{bote_label}` (`{ty_meta['sha256'][:12]}`).")
        else:
            ty_tmp.unlink(missing_ok=True)

        # 2. Taipei extended/shortened red-yellow line PDF
        old_ext_sha = sources.get("taipei_extend_shorten", {}).get("sha256", "")
        ext_tmp = RAW_DIR / "taipei_extend_shorten.pdf.tmp"
        ext_meta = download_file(client, BOTE_EXTEND_PDF, ext_tmp)
        if ext_meta["sha256"] != old_ext_sha:
            ext_tmp.replace(RAW_DIR / "taipei_extend_shorten.pdf")
            ext_meta["file"] = "raw/taipei_extend_shorten.pdf"
            sources["taipei_extend_shorten"] = ext_meta
            changed.append("taipei_extend_shorten")
            notes.append(f"- **Taipei extended/shortened bans** updated (`{ext_meta['sha256'][:12]}`).")
        else:
            ext_tmp.unlink(missing_ok=True)

        # 3. New Taipei night red-line statistics PDF (scrape page for latest link)
        ntpc_pdf_url, ntpc_label = find_ntpc_night_red_pdf(client)
        old_ntpc_sha = sources.get("ntpc_night_red", {}).get("sha256", "")
        ntpc_tmp = RAW_DIR / "ntpc_night_red.pdf.tmp"
        ntpc_meta = download_file(client, ntpc_pdf_url, ntpc_tmp)
        if ntpc_meta["sha256"] != old_ntpc_sha:
            ntpc_tmp.replace(RAW_DIR / "ntpc_night_red.pdf")
            ntpc_meta["file"] = "raw/ntpc_night_red.pdf"
            sources["ntpc_night_red"] = {
                "landing_page": NTPC_STATS_PAGE,
                "link_label": ntpc_label,
                **ntpc_meta,
            }
            changed.append("ntpc_night_red")
            notes.append(
                f"- **New Taipei night red-line PDF** changed (`{ntpc_meta['sha256'][:12]}`). "
                "Note: this PDF is image-printed; review `data-collection/raw/ntpc_night_red.pdf` "
                "and update `NTPC_NIGHT_RED_ROWS` in `data-collection/parse_extra_layers.py` before merging."
            )
        else:
            ntpc_tmp.unlink(missing_ok=True)

    if changed:
        manifest["fetched_at"] = datetime.now(timezone.utc).isoformat()
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if "taipei_holiday_yellow" in changed:
        ty_rows = parse_taipei_holiday_pdf(RAW_DIR / "taipei_holiday_yellow.pdf")
        (PROCESSED_DIR / "taipei_holiday_yellow.json").write_text(
            json.dumps(ty_rows, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        build_geojson.main()

    if "taipei_extend_shorten" in changed:
        ext_rows = parse_taipei_extend_shorten(RAW_DIR / "taipei_extend_shorten.pdf")
        (PROCESSED_DIR / "taipei_extend_shorten.json").write_text(
            json.dumps(ext_rows, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        build_extra_layers.main()

    # Check DGPA holiday calendar; only touch file if contents actually changed
    hol_path = BASE_DIR.parent / "web" / "data" / "taiwan_holidays.json"
    old_hol_sha = file_sha256(hol_path)
    fetch_holidays.main()
    if file_sha256(hol_path) != old_hol_sha:
        changed.append("taiwan_holidays")
        notes.append("- **Taiwan DGPA holiday calendar** (`web/data/taiwan_holidays.json`) updated.")

    summary_path = BASE_DIR / "UPDATE_SUMMARY.md"
    if notes:
        summary_path.write_text(
            "## Official Data Update Detected\n\n" + "\n".join(notes) + "\n",
            encoding="utf-8",
        )
        print("Changed sources:", changed)
    else:
        if summary_path.exists():
            summary_path.unlink()
        print("No official data changes detected.")


if __name__ == "__main__":
    main()
