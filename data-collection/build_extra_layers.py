"""Build GeoJSON files for Taipei extended-ban warning layer and New Taipei night red-line layer."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import httpx

from build_geojson import (
    DISTRICT_CENTERS,
    RAW_DIR,
    PROCESSED_DIR,
    WEB_DATA_DIR,
    base_road,
    clean_ref,
    extract_addr_query,
    find_osm_intersection,
    geocode_arcgis,
    haversine_m,
    load_osm_index,
    norm_road,
    slice_road_geometry,
    ways_for_road,
)

NTPC_DISTRICT_CENTERS = {
    "三重區": (121.488, 25.061),
    "三峽區": (121.374, 24.934),
    "中和區": (121.498, 24.999),
    "五股區": (121.438, 25.084),
    "永和區": (121.516, 25.008),
    "石門區": (121.566, 25.290),
    "汐止區": (121.658, 25.067),
    "板橋區": (121.462, 25.011),
    "林口區": (121.377, 25.077),
    "泰山區": (121.431, 25.058),
    "淡水區": (121.445, 25.172),
    "新店區": (121.539, 24.967),
    "新莊區": (121.440, 25.036),
    "瑞芳區": (121.811, 25.109),
    "樹林區": (121.420, 24.990),
}


def filter_ways_near(ways: list[dict], center: tuple[float, float], max_km: float = 10.0) -> list[dict]:
    out = []
    for w in ways:
        geom = w.get("geometry", [])
        if not geom:
            continue
        pt = geom[0]
        if haversine_m(pt["lon"], pt["lat"], center[0], center[1]) <= max_km * 1000.0:
            out.append(w)
    return out


def build_taipei_extend(
    client: httpx.Client, cache: dict, by_exact: dict, by_base: dict
) -> dict:
    rows = json.loads((PROCESSED_DIR / "taipei_extend_shorten.json").read_text(encoding="utf-8"))
    features = []
    stats = {"osm_both": 0, "mixed_or_arcgis": 0, "needs_review": 0, "failed": 0, "points": 0, "lines": 0}

    for r in rows:
        dist = r["district"]
        dist_center = DISTRICT_CENTERS.get(dist, (121.535, 25.05))
        road_ways = filter_ways_near(ways_for_road(r["road"], by_exact, by_base), dist_center, max_km=12.0)

        def resolve_ep(ref: str) -> tuple[tuple[float, float] | None, str]:
            cr = clean_ref(ref)
            if re.match(r"^\d+巷$", cr):
                cr = base_road(r["road"]) + cr
            if road_ways and cr != clean_ref(r["road"]):
                osm_pt = find_osm_intersection(road_ways, cr, by_exact, by_base, dist_center)
                if osm_pt:
                    return osm_pt, "osm_intersection"
            for q in extract_addr_query(dist, r["road"], cr, ref):
                pt = geocode_arcgis(client, cache, q)
                if pt and haversine_m(pt[0], pt[1], dist_center[0], dist_center[1]) < 15000:
                    return pt, "arcgis"
            return None, "unresolved"

        s_pt, s_src = resolve_ep(r["start_ref"])
        e_pt, e_src = resolve_ep(r["end_ref"])
        if s_pt and not e_pt:
            e_pt, e_src = s_pt, "single_endpoint"
        elif e_pt and not s_pt:
            s_pt, s_src = e_pt, "single_endpoint"
        if not s_pt or not e_pt:
            stats["failed"] += 1
            continue

        geom, snap_err, path_ok = slice_road_geometry(road_ways, s_pt, e_pt)
        if geom["type"] == "Point":
            stats["points"] += 1
            mid = geom["coordinates"]
            span_m = 0.0
        else:
            stats["lines"] += 1
            coords = geom["coordinates"]
            mid = coords[len(coords) // 2]
            span_m = haversine_m(coords[0][0], coords[0][1], coords[-1][0], coords[-1][1])

        needs_review = (not path_ok) or ("single_endpoint" in (s_src, e_src))
        if needs_review:
            stats["needs_review"] += 1
            confidence = "needs_review"
        elif s_src == "osm_intersection" and e_src == "osm_intersection":
            stats["osm_both"] += 1
            confidence = "high"
        else:
            stats["mixed_or_arcgis"] += 1
            confidence = "medium"

        features.append(
            {
                "type": "Feature",
                "geometry": geom,
                "properties": {
                    "seg_id": str(r["id"]),
                    "row_id": r["id"],
                    "city": "臺北市",
                    "district": r["district"],
                    "road": r["road"],
                    "direction": r["direction"],
                    "start_ref": r["start_ref"],
                    "end_ref": r["end_ref"],
                    "restrict_hours": r["restrict_hours"],
                    "note": r["note"],
                    "rule_type": "taipei_extend_shorten",
                    "snap_error_m": round(snap_err, 1),
                    "span_m": round(span_m, 1),
                    "confidence": confidence,
                    "center": mid,
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "metadata": {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source_label": "禁停紅黃線延長（或縮短）管制路段彙整表",
            "disclaimer": "本表僅供參考，實際仍以現場標誌牌所示範圍為準",
            "stats": stats,
            "total_features": len(features),
        },
        "features": features,
    }


def parse_ntpc_segment(district: str, seg_text: str) -> tuple[str, str, str]:
    """Extract (road, start_ep, end_ep) from NTPC segment string."""
    txt = seg_text.strip()
    # Special case: embedded parenthetical in middle before 至 (e.g. row 71 三爪子坑路1號(爪峰1號抽水站)至國中新村18號)
    if "(" in txt and not txt.endswith((")", "單號側", "雙號側")):
        txt_clean = re.sub(r"\([^)]*\)", "", txt).strip()
        if "至" in txt_clean or "~" in txt_clean:
            parts = re.split(r"[~～]|至", txt_clean, maxsplit=1)
            road_only = re.sub(r"\d+(?:-\d+)?號.*$", "", parts[0]).strip()
            return road_only, parts[0].strip(), parts[1].strip()

    # Case without parentheses containing 至 (e.g. row 7 介壽路1段170號至介壽路1段174號)
    if "(" not in txt and ("至" in txt or "~" in txt):
        parts = re.split(r"[~～]|至", txt, maxsplit=1)
        road_only = re.sub(r"\d+(?:-\d+)?號.*$", "", parts[0]).strip()
        return road_only, parts[0].strip(), parts[1].strip()

    m = re.match(r"^([^(]+?)(?:\((.*)\))?(?:雙號側|單號側)?$", txt)
    raw_road = (m.group(1) if m else txt).strip()
    paren = (m.group(2) if m and m.group(2) else "").strip()

    road = re.sub(r"(單側|雙號側|單號側|往北|單行道之單側路段|內)$", "", raw_road).strip()
    road_only = re.sub(r"\d+(?:-\d+)?號.*$", "", road).strip()
    clean_p = re.sub(r"^往[^、，]+、", "", paren).strip()

    if clean_p and ("~" in clean_p or "至" in clean_p or "與" in clean_p):
        parts = re.split(r"[~～]|至|與", clean_p, maxsplit=1)
        s_ep = parts[0].strip()
        e_ep = parts[1].strip() if len(parts) > 1 else s_ep
        return road_only, s_ep, e_ep

    ep = re.sub(r"(前|旁|對面|側)$", "", road).strip()
    return road_only, ep, ep


def build_ntpc_night_red(
    client: httpx.Client, cache: dict, by_exact: dict, by_base: dict
) -> dict:
    rows = json.loads((PROCESSED_DIR / "ntpc_night_red.json").read_text(encoding="utf-8"))
    features = []
    stats = {"osm_both": 0, "mixed_or_arcgis": 0, "needs_review": 0, "failed": 0, "points": 0, "lines": 0}

    for r in rows:
        dist = r["district"]
        dist_center = NTPC_DISTRICT_CENTERS.get(dist, (121.462, 25.011))
        road_name, s_ep, e_ep = parse_ntpc_segment(dist, r["segment"])
        road_ways = filter_ways_near(ways_for_road(road_name, by_exact, by_base), dist_center, max_km=16.0)

        def resolve_ntpc_ep(ep: str) -> tuple[tuple[float, float] | None, str]:
            # Clean trailing qualifiers like "口", "底", "停車場外"
            clean_ep = re.sub(r"(?:對向|對側|旁|前|底|口)$", "", ep).strip()
            # If ep is just house number or lane on road_name (e.g. 43號, 132巷)
            if re.match(r"^\d+(?:-\d+)?(?:號|巷|弄)", clean_ep):
                full_q = f"新北市{dist}{road_name}{clean_ep}"
                osm_ref = base_road(road_name) + clean_ep if "巷" in clean_ep and "號" not in clean_ep else None
                if osm_ref and road_ways:
                    pt = find_osm_intersection(road_ways, osm_ref, by_exact, by_base, dist_center)
                    if pt:
                        return pt, "osm_intersection"
                pt = geocode_arcgis(client, cache, full_q)
                if pt and haversine_m(pt[0], pt[1], dist_center[0], dist_center[1]) < 18000:
                    return pt, "arcgis"

            # Try OSM intersection with cross-street (e.g. 漢口街, 台麗街, 民生街)
            if road_ways and clean_ref(clean_ep) != clean_ref(road_name):
                osm_pt = find_osm_intersection(road_ways, clean_ep, by_exact, by_base, dist_center)
                if osm_pt:
                    return osm_pt, "osm_intersection"

            # Fallback to ArcGIS in New Taipei + district
            for q in [f"新北市{dist}{road_name} {clean_ep}", f"新北市{dist}{clean_ep}", f"新北市{dist}{road_name}"]:
                pt = geocode_arcgis(client, cache, q)
                if pt and haversine_m(pt[0], pt[1], dist_center[0], dist_center[1]) < 18000:
                    return pt, "arcgis"
            return None, "unresolved"

        s_pt, s_src = resolve_ntpc_ep(s_ep)
        e_pt, e_src = resolve_ntpc_ep(e_ep) if e_ep != s_ep else (s_pt, s_src)
        if s_pt and not e_pt:
            e_pt, e_src = s_pt, "single_endpoint"
        elif e_pt and not s_pt:
            s_pt, s_src = e_pt, "single_endpoint"
        if not s_pt and not e_pt and road_ways:
            g = road_ways[len(road_ways) // 2].get("geometry", [])
            if g:
                s_pt = e_pt = (g[0]["lon"], g[0]["lat"])
                s_src = e_src = "single_endpoint"
        if not s_pt or not e_pt:
            stats["failed"] += 1
            continue

        geom, snap_err, path_ok = slice_road_geometry(road_ways, s_pt, e_pt)
        if geom["type"] == "Point":
            stats["points"] += 1
            mid = geom["coordinates"]
            span_m = 0.0
        else:
            stats["lines"] += 1
            coords = geom["coordinates"]
            mid = coords[len(coords) // 2]
            span_m = haversine_m(coords[0][0], coords[0][1], coords[-1][0], coords[-1][1])

        needs_review = (not path_ok) or ("single_endpoint" in (s_src, e_src))
        if needs_review:
            stats["needs_review"] += 1
            confidence = "needs_review"
        elif s_src == "osm_intersection" and e_src == "osm_intersection":
            stats["osm_both"] += 1
            confidence = "high"
        else:
            stats["mixed_or_arcgis"] += 1
            confidence = "medium"

        features.append(
            {
                "type": "Feature",
                "geometry": geom,
                "properties": {
                    "seg_id": str(r["id"]),
                    "row_id": r["id"],
                    "city": "新北市",
                    "district": r["district"],
                    "road": road_name,
                    "segment": r["segment"],
                    "open_hours": r["open_hours"],
                    "rule_type": "ntpc_night_red_allowed",
                    "snap_error_m": round(snap_err, 1),
                    "span_m": round(span_m, 1),
                    "confidence": confidence,
                    "center": mid,
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "metadata": {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source_label": "新北市夜間開放紅線停車路段統計表(114.12.31)",
            "disclaimer": "夜間開放紅線停車詳細路段範圍與時間，以現場標誌起訖點及附牌標示為準",
            "stats": stats,
            "total_features": len(features),
        },
        "features": features,
    }


def main() -> None:
    _, by_exact, by_base = load_osm_index([RAW_DIR / "extra_osm_ways.json"])
    cache_path = PROCESSED_DIR / "geocode_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    with httpx.Client(timeout=15.0) as client:
        ext_gj = build_taipei_extend(client, cache, by_exact, by_base)
        ntpc_gj = build_ntpc_night_red(client, cache, by_exact, by_base)

    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    for name, gj in [("taipei_extend_shorten.geojson", ext_gj), ("ntpc_night_red.geojson", ntpc_gj)]:
        (PROCESSED_DIR / name).write_text(json.dumps(gj, ensure_ascii=False, indent=2), encoding="utf-8")
        (WEB_DATA_DIR / name).write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")
        print(name, "->", json.dumps(gj["metadata"]["stats"], ensure_ascii=False), "total=", gj["metadata"]["total_features"])


if __name__ == "__main__":
    main()
