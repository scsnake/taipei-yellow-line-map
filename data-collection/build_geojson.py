"""Build GeoJSON street polylines from parsed Taipei holiday yellow-line JSON + OSM ways."""

from __future__ import annotations

import heapq
import json
import math
import re
import time
import unicodedata
from pathlib import Path

import httpx

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw"
PROCESSED_DIR = BASE_DIR / "processed"
WEB_DATA_DIR = BASE_DIR.parent / "web" / "data"

CN_DIGITS = {"1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六", "7": "七", "8": "八", "9": "九"}
ARCGIS_URL = "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates"

DISTRICT_CENTERS = {
    "北投": (121.501, 25.132),
    "士林": (121.525, 25.095),
    "大同": (121.513, 25.063),
    "中山": (121.533, 25.069),
    "內湖": (121.588, 25.070),
    "南港": (121.607, 25.055),
    "萬華": (121.499, 25.034),
    "中正": (121.518, 25.032),
    "大安": (121.543, 25.026),
    "松山": (121.557, 25.050),
    "信義": (121.567, 25.033),
    "文山": (121.570, 24.989),
}

ROAD_ALIASES = {
    "環南2段": "環河南路二段",
    "環南二段": "環河南路二段",
    "羅斯福路2-3段": "羅斯福路",
    "研究路1段": "研究院路一段",
    "研究路一段": "研究院路一段",
}

LANDMARK_KEYWORDS = ("無門牌", "號", "門口", "郵局", "公園", "醫院", "隧道", "邊坡", "商會", "小學", "高中", "河堤", "市場")


def norm_road(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").replace(" ", "").replace("台", "臺")
    s = ROAD_ALIASES.get(s, s)
    s = re.sub(r"([1-9])段", lambda m: CN_DIGITS[m.group(1)] + "段", s)
    return ROAD_ALIASES.get(s, s)


def base_road(s: str) -> str:
    s = norm_road(s)
    return re.split(r"[一二三四五六七八九十]+段|\d+(?:-\d+)?段|\d+巷", s)[0]


def clean_ref(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").strip()
    s = re.sub(
        r"(路口|巷口|口|旁|對面|側|中)$",
        lambda m: "路" if m.group(1) == "路口" else ("巷" if m.group(1) == "巷口" else ""),
        s,
    )
    return s.strip()


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def project_point_to_segment(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> tuple[float, float, float]:
    """Return (proj_lon, proj_lat, dist_m) on segment AB."""
    cos_lat = math.cos(math.radians(py))
    dx = (bx - ax) * cos_lat
    dy = by - ay
    denom = dx * dx + dy * dy
    if denom == 0.0:
        return ax, ay, haversine_m(px, py, ax, ay)
    t = ((px - ax) * cos_lat * dx + (py - ay) * dy) / denom
    t = max(0.0, min(1.0, t))
    qx = ax + t * (bx - ax)
    qy = ay + t * (by - ay)
    return qx, qy, haversine_m(px, py, qx, qy)


def load_osm_index(extra_files: list[Path] | None = None) -> tuple[list[dict], dict[str, list[dict]], dict[str, list[dict]]]:
    ways = json.loads((RAW_DIR / "taipei_osm_ways.json").read_text(encoding="utf-8"))
    seen_ids = {w["id"] for w in ways}
    for path in extra_files or []:
        if path.exists():
            for w in json.loads(path.read_text(encoding="utf-8")):
                if w["id"] not in seen_ids:
                    ways.append(w)
                    seen_ids.add(w["id"])
    by_exact: dict[str, list[dict]] = {}
    by_base: dict[str, list[dict]] = {}
    for w in ways:
        name = w.get("tags", {}).get("name", "")
        if not name:
            continue
        nr = norm_road(name)
        br = base_road(name)
        by_exact.setdefault(nr, []).append(w)
        by_base.setdefault(br, []).append(w)
    return ways, by_exact, by_base


def ways_for_road(road_name: str, by_exact: dict[str, list[dict]], by_base: dict[str, list[dict]]) -> list[dict]:
    nr = norm_road(road_name)
    # If road specifies 巷 or 弄, prefer exact alley match
    if "巷" in nr or "弄" in nr:
        if nr in by_exact:
            return by_exact[nr]
        lane_prefix = re.split(r"\d+弄", nr)[0]
        hits = [w for k, ws in by_exact.items() if k.startswith(lane_prefix) for w in ws]
        return hits or by_base.get(base_road(nr), [])

    # If road specifies 段 (e.g. 大安路一段), match exact section (or parent road without 巷/弄)
    if "段" in nr:
        if nr in by_exact:
            return by_exact[nr]
        br = base_road(nr)
        return [w for w in by_base.get(br, []) if "巷" not in w["tags"]["name"] and "弄" not in w["tags"]["name"]]

    # Road without 段 or 巷 (e.g. 仁愛路, 環河北路, 松山路): include main road + all 段 sections, exclude 巷/弄
    br = base_road(nr)
    main_ways = [
        w
        for w in by_base.get(br, [])
        if "巷" not in w["tags"].get("name", "")
        and "弄" not in w["tags"].get("name", "")
        and "匝道" not in w["tags"].get("name", "")
    ]
    return main_ways or by_exact.get(nr, [])


def find_osm_intersection(
    road_ways: list[dict],
    ref_text: str,
    by_exact: dict[str, list[dict]],
    by_base: dict[str, list[dict]],
    district_center: tuple[float, float],
) -> tuple[float, float] | None:
    cr = clean_ref(ref_text)
    if not cr or any(k in cr for k in LANDMARK_KEYWORDS):
        return None
    ref_ways = ways_for_road(cr, by_exact, by_base)
    if not ref_ways:
        return None

    road_nodes: dict[int, tuple[float, float]] = {}
    for w in road_ways:
        for nid, pt in zip(w.get("nodes", []), w.get("geometry", [])):
            road_nodes[nid] = (pt["lon"], pt["lat"])

    shared: list[tuple[float, float]] = []
    for w in ref_ways:
        for nid, pt in zip(w.get("nodes", []), w.get("geometry", [])):
            if nid in road_nodes:
                shared.append((pt["lon"], pt["lat"]))

    # Proximity fallback (up to 75m for bridges / divided intersections like 東華橋)
    if not shared:
        best_d = 75.0
        best_pt = None
        ref_pts = [(pt["lon"], pt["lat"]) for w in ref_ways for pt in w.get("geometry", [])]
        for rlon, rlat in road_nodes.values():
            for flon, flat in ref_pts:
                d = haversine_m(rlon, rlat, flon, flat)
                if d < best_d:
                    best_d = d
                    best_pt = (rlon, rlat)
        if best_pt:
            shared.append(best_pt)

    if not shared:
        return None
    shared.sort(key=lambda p: haversine_m(p[0], p[1], district_center[0], district_center[1]))
    return shared[0]


def geocode_arcgis(client: httpx.Client, cache: dict, query: str) -> tuple[float, float] | None:
    if query in cache:
        return tuple(cache[query]) if cache[query] else None
    try:
        r = client.get(
            ARCGIS_URL,
            params={
                "SingleLine": query,
                "f": "json",
                "maxLocations": 1,
                "searchExtent": "121.44,24.95,121.67,25.22",
                "countryCode": "TWN",
            },
        )
        r.raise_for_status()
        cands = r.json().get("candidates", [])
        if cands and cands[0].get("score", 0) >= 70:
            loc = cands[0]["location"]
            pt = (float(loc["x"]), float(loc["y"]))
            cache[query] = list(pt)
            return pt
    except Exception:
        pass
    cache[query] = None
    return None


def extract_addr_query(district: str, road: str, ref: str, addr: str) -> list[str]:
    queries = []
    clean_a = unicodedata.normalize("NFKC", addr or "").strip()
    clean_a = re.sub(r"^(?:東側|西側|南側|北側)\s*[:：]\s*", "", clean_a)
    clean_a = re.sub(r"(?:旁|對面|前|口|邊坡)$", "", clean_a).strip()
    if clean_a and clean_a not in ("無門牌號碼", "–", "-") and re.search(r"\d+號|\d+巷|橋|高中|醫院|郵局|公園|小學|商會|市場", clean_a):
        if not any(clean_a.startswith(x) for x in (road[:2], "臺北", "台北")) and re.match(r"^\d+(?:號|巷)", clean_a):
            queries.append(f"台北市{district}區{road}{clean_a}")
        else:
            queries.append(f"台北市{district}區{clean_a}")

    cr = clean_ref(ref)
    if cr and cr != clean_ref(road) and not re.match(r"^\d+巷$", cr):
        queries.append(f"台北市{district}區{road} & {cr}")
        queries.append(f"台北市{district}區{cr}")
    elif clean_a and clean_a not in ("無門牌號碼", "–", "-"):
        queries.append(f"台北市{district}區{road} {clean_a}")
    return queries


def build_road_graph(road_ways: list[dict]) -> tuple[dict[int, tuple[float, float]], list[tuple[int, int]], dict[int, list[tuple[int, float]]]]:
    nodes: dict[int, tuple[float, float]] = {}
    edges: list[tuple[int, int]] = []
    adj: dict[int, list[tuple[int, float]]] = {}
    for w in road_ways:
        nids = w.get("nodes", [])
        geom = w.get("geometry", [])
        for nid, pt in zip(nids, geom):
            nodes[nid] = (pt["lon"], pt["lat"])
            adj.setdefault(nid, [])
        for a, b in zip(nids, nids[1:]):
            if a in nodes and b in nodes:
                d = haversine_m(nodes[a][0], nodes[a][1], nodes[b][0], nodes[b][1])
                edges.append((a, b))
                adj[a].append((b, d))
                adj[b].append((a, d))
    return nodes, edges, adj


def project_onto_graph(
    pt: tuple[float, float],
    virtual_id: int,
    nodes: dict[int, tuple[float, float]],
    edges: list[tuple[int, int]],
    adj: dict[int, list[tuple[int, float]]],
) -> float:
    """Insert virtual_id onto the closest edge of the road graph; return snap error in meters."""
    best_dist = float("inf")
    best_edge = None
    best_proj = pt

    for a, b in edges:
        ax, ay = nodes[a]
        bx, by = nodes[b]
        qx, qy, d = project_point_to_segment(pt[0], pt[1], ax, ay, bx, by)
        if d < best_dist:
            best_dist = d
            best_edge = (a, b)
            best_proj = (qx, qy)

    if best_edge is None:
        return float("inf")

    a, b = best_edge
    nodes[virtual_id] = best_proj
    adj[virtual_id] = []
    da = haversine_m(best_proj[0], best_proj[1], nodes[a][0], nodes[a][1])
    db = haversine_m(best_proj[0], best_proj[1], nodes[b][0], nodes[b][1])
    adj[virtual_id].append((a, da))
    adj[a].append((virtual_id, da))
    adj[virtual_id].append((b, db))
    adj[b].append((virtual_id, db))
    return best_dist


def run_dijkstra(s_node: int, e_node: int, nodes: dict[int, tuple[float, float]], adj: dict[int, list[tuple[int, float]]]) -> list[list[float]] | None:
    dist = {s_node: 0.0}
    prev: dict[int, int] = {}
    pq: list[tuple[float, int]] = [(0.0, s_node)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == e_node:
            break
        if d > dist.get(u, float("inf")):
            continue
        for v, w in adj.get(u, []):
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))

    if e_node not in prev and s_node != e_node:
        return None
    path = []
    cur = e_node
    while cur != s_node:
        path.append([nodes[cur][0], nodes[cur][1]])
        cur = prev[cur]
    path.append([nodes[s_node][0], nodes[s_node][1]])
    path.reverse()
    return path


def slice_road_geometry(
    road_ways: list[dict],
    start_pt: tuple[float, float],
    end_pt: tuple[float, float],
) -> tuple[dict, float, bool]:
    """Return (GeoJSON geometry, snap_error_m, path_ok). Never returns a cross-city straight fallback."""
    if not road_ways:
        return {"type": "Point", "coordinates": [start_pt[0], start_pt[1]]}, 999.0, False

    nodes, edges, adj = build_road_graph(road_ways)
    if not edges:
        return {"type": "Point", "coordinates": [start_pt[0], start_pt[1]]}, 999.0, False

    s_id, e_id = -1, -2
    s_snap = project_onto_graph(start_pt, s_id, nodes, edges, adj)
    e_snap = project_onto_graph(end_pt, e_id, nodes, edges, adj)
    snap_err = max(s_snap, e_snap)

    # If both endpoints are very close (<25m) to each other on the road, show as a Point marker
    if s_snap <= 200 and e_snap <= 200 and haversine_m(nodes[s_id][0], nodes[s_id][1], nodes[e_id][0], nodes[e_id][1]) < 15.0:
        return {"type": "Point", "coordinates": [nodes[s_id][0], nodes[s_id][1]]}, snap_err, True

    if s_snap > 250 or e_snap > 250:
        # Pick whichever endpoint actually snapped well onto the road, else start_pt
        anchor = nodes[s_id] if s_snap <= e_snap and s_snap <= 250 else (nodes[e_id] if e_snap <= 250 else start_pt)
        return {"type": "Point", "coordinates": [anchor[0], anchor[1]]}, snap_err, False

    # Connect virtual nodes directly if they landed on the exact same OSM edge
    s_neighbors = {v for v, _ in adj[s_id]}
    e_neighbors = {v for v, _ in adj[e_id]}
    if s_neighbors == e_neighbors and len(s_neighbors) == 2:
        d_se = haversine_m(nodes[s_id][0], nodes[s_id][1], nodes[e_id][0], nodes[e_id][1])
        adj[s_id].append((e_id, d_se))
        adj[e_id].append((s_id, d_se))

    path = run_dijkstra(s_id, e_id, nodes, adj)
    if path is None:
        # Bridge tiny crosswalk/carriageway gaps up to 80m between real OSM nodes
        real_nodes = [(nid, xy) for nid, xy in nodes.items() if nid > 0]
        for i in range(len(real_nodes)):
            nid1, (x1, y1) = real_nodes[i]
            for j in range(i + 1, len(real_nodes)):
                nid2, (x2, y2) = real_nodes[j]
                if abs(x1 - x2) < 0.0009 and abs(y1 - y2) < 0.0009:
                    d = haversine_m(x1, y1, x2, y2)
                    if d <= 80.0:
                        adj[nid1].append((nid2, d + 5.0))
                        adj[nid2].append((nid1, d + 5.0))
        path = run_dijkstra(s_id, e_id, nodes, adj)

    if path is None:
        return {"type": "Point", "coordinates": [nodes[s_id][0], nodes[s_id][1]]}, snap_err + 100.0, False

    # Guard against wildly detoured paths (> 4.5 km span)
    span_m = haversine_m(path[0][0], path[0][1], path[-1][0], path[-1][1])
    if span_m > 4500:
        return {"type": "Point", "coordinates": [nodes[s_id][0], nodes[s_id][1]]}, snap_err, False

    return {"type": "LineString", "coordinates": path}, snap_err, True


def main() -> None:
    rows = json.loads((PROCESSED_DIR / "taipei_holiday_yellow.json").read_text(encoding="utf-8"))
    manifest = json.loads((RAW_DIR / "manifest.json").read_text(encoding="utf-8"))
    _, by_exact, by_base = load_osm_index()

    cache_path = PROCESSED_DIR / "geocode_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    flat_segments = []
    for r in rows:
        flat_segments.append(
            {
                "seg_id": str(r["id"]),
                "row_id": r["id"],
                "district": r["district"],
                "road": r["road"],
                "direction": r["direction"],
                "start_ref": r["start_ref"],
                "start_addr": r["start_addr"],
                "end_ref": r["end_ref"],
                "end_addr": r["end_addr"],
                "open_hours": r["open_hours"],
                "note": r["note"],
            }
        )
        for idx, sub in enumerate(r["sub_segments"], start=1):
            flat_segments.append(
                {
                    "seg_id": f"{r['id']}.{idx}",
                    "row_id": r["id"],
                    "district": r["district"],
                    "road": r["road"],
                    "direction": sub["direction"],
                    "start_ref": sub["start_ref"],
                    "start_addr": sub["start_addr"],
                    "end_ref": sub["end_ref"],
                    "end_addr": sub["end_addr"],
                    "open_hours": sub["open_hours"],
                    "note": sub["note"],
                }
            )

    features = []
    stats = {"osm_both": 0, "mixed_or_arcgis": 0, "needs_review": 0, "failed": 0, "points": 0, "lines": 0}

    with httpx.Client(timeout=15.0) as client:
        for seg in flat_segments:
            dist_center = DISTRICT_CENTERS.get(seg["district"], (121.535, 25.05))
            road_ways = ways_for_road(seg["road"], by_exact, by_base)

            def resolve_endpoint(ref: str, addr: str) -> tuple[tuple[float, float] | None, str]:
                cr = clean_ref(ref)
                if re.match(r"^\d+巷$", cr):
                    cr = base_road(seg["road"]) + cr

                osm_pt = None
                if road_ways and cr != clean_ref(seg["road"]):
                    osm_pt = find_osm_intersection(road_ways, cr, by_exact, by_base, dist_center)

                has_house_num = bool(re.search(r"\d+號", addr or ""))
                if has_house_num:
                    for q in extract_addr_query(seg["district"], seg["road"], cr, addr):
                        pt = geocode_arcgis(client, cache, q)
                        if pt and haversine_m(pt[0], pt[1], dist_center[0], dist_center[1]) < 12000:
                            if osm_pt and haversine_m(pt[0], pt[1], osm_pt[0], osm_pt[1]) > 450:
                                return osm_pt, "osm_intersection"
                            return pt, "arcgis"

                if osm_pt:
                    return osm_pt, "osm_intersection"

                for q in extract_addr_query(seg["district"], seg["road"], cr, addr):
                    pt = geocode_arcgis(client, cache, q)
                    if pt and haversine_m(pt[0], pt[1], dist_center[0], dist_center[1]) < 12000:
                        return pt, "arcgis"
                return None, "unresolved"

            s_pt, s_src = resolve_endpoint(seg["start_ref"], seg["start_addr"])
            e_pt, e_src = resolve_endpoint(seg["end_ref"], seg["end_addr"])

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
                        **seg,
                        "city": "臺北市",
                        "rule_type": "holiday_yellow_allowed",
                        "start_source": s_src,
                        "end_source": e_src,
                        "snap_error_m": round(snap_err, 1),
                        "span_m": round(span_m, 1),
                        "confidence": confidence,
                        "center": mid,
                    },
                }
            )

    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    geojson = {
        "type": "FeatureCollection",
        "metadata": {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source_label": manifest["sources"]["taipei_holiday_yellow"]["link_label"],
            "source_url": manifest["sources"]["taipei_holiday_yellow"]["landing_page"],
            "source_pdf_url": manifest["sources"]["taipei_holiday_yellow"]["url"],
            "source_sha256": manifest["sources"]["taipei_holiday_yellow"]["sha256"],
            "disclaimer": "本表僅供參考，實際開放黃線假日停車路段仍以現場標誌標示範圍為準",
            "stats": stats,
            "total_features": len(features),
        },
        "features": features,
    }

    (PROCESSED_DIR / "taipei_holiday_yellow.geojson").write_text(
        json.dumps(geojson, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    (WEB_DATA_DIR / "taipei_holiday_yellow.geojson").write_text(
        json.dumps(geojson, ensure_ascii=False), encoding="utf-8"
    )
    print("Stats:", json.dumps(stats, ensure_ascii=False))
    for f in features:
        p = f["properties"]
        if p["confidence"] == "needs_review":
            print("REVIEW:", p["seg_id"], f["geometry"]["type"], p["district"], p["road"], p["start_ref"], "->", p["end_ref"], f"snap={p['snap_error_m']}m")


if __name__ == "__main__":
    main()
