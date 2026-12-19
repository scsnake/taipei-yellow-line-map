const map = L.map("map", { zoomControl: true }).setView([25.048, 121.53], 12);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(map);

const layerGroup = L.layerGroup().addTo(map);
const arrowLayerGroup = L.layerGroup();
let userMarker = null;
let allFeatures = [];
let userPos = null;

function updateArrowVisibility() {
  if (map.getZoom() >= 15) {
    if (!map.hasLayer(arrowLayerGroup)) arrowLayerGroup.addTo(map);
  } else if (map.hasLayer(arrowLayerGroup)) {
    map.removeLayer(arrowLayerGroup);
  }
}
map.on("zoomend", updateArrowVisibility);

const searchInput = document.getElementById("search-input");
const districtSelect = document.getElementById("district-select");
const confidenceSelect = document.getElementById("confidence-select");
const locateBtn = document.getElementById("locate-btn");
const listToggleBtn = document.getElementById("list-toggle-btn");
const closeListBtn = document.getElementById("close-list-btn");
const listPanel = document.getElementById("list-panel");
const segmentListEl = document.getElementById("segment-list");
const statusBar = document.getElementById("status-bar");
const metaDateEl = document.getElementById("meta-date");

const chkTaipeiYellow = document.getElementById("layer-taipei-yellow");
const chkTaipeiExtend = document.getElementById("layer-taipei-extend");
const chkNtpcRed = document.getElementById("layer-ntpc-red");
const timePresetSelect = document.getElementById("time-preset");
const dayOverrideSelect = document.getElementById("day-override");
const timeBadgeEl = document.getElementById("time-badge");

let holidayCal = null;

const LAYER_STYLES = {
  holiday_yellow_allowed: {
    label: "台北假日黃線",
    pillClass: "pill-hours",
    color: "#f59e0b",
    casing: "#78350f",
    pointFill: "#ef4444",
    pointStroke: "#991b1b",
  },
  taipei_extend_shorten: {
    label: "延長/縮短禁停警示",
    pillClass: "pill-extend",
    color: "#9333ea",
    casing: "#581c87",
    pointFill: "#a855f7",
    pointStroke: "#581c87",
  },
  ntpc_night_red_allowed: {
    label: "新北夜間紅線",
    pillClass: "pill-ntpc",
    color: "#e11d48",
    casing: "#881337",
    pointFill: "#fb7185",
    pointStroke: "#881337",
  },
};

function escapeHtml(text) {
  return String(text || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatDistrict(d) {
  return d && d.endsWith("區") ? d : `${d}區`;
}

function haversineMeters(lat1, lon1, lat2, lon2) {
  const R = 6371000;
  const toRad = (d) => (d * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

function streetViewUrl(lat, lon) {
  return `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${lat},${lon}`;
}

function mapsSearchUrl(lat, lon) {
  return `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`;
}

function confidenceBadge(p) {
  if (p.confidence === "needs_review") {
    return `<span class="pill pill-review">待現場確認 (誤差 ${p.snap_error_m}m)</span>`;
  }
  if (p.confidence === "high") {
    return `<span class="pill pill-ok">OSM路口對齊</span>`;
  }
  return `<span class="pill pill-ok">門牌/路口比對</span>`;
}

function hasExceptionNote(p) {
  return Boolean(p.note && /(取消|除外|禁停)/.test(p.note));
}

function hoursSummary(p) {
  if (p.rule_type === "taipei_extend_shorten") return `管制 ${p.restrict_hours}`;
  if (p.rule_type === "ntpc_night_red_allowed") return `夜間開放 ${p.open_hours}`;
  return hasExceptionNote(p) ? `假日 ${p.open_hours} (部分除外)` : `假日 ${p.open_hours}`;
}

function buildOfficialRowsHtml(p) {
  if (p.rule_type === "ntpc_night_red_allowed") {
    return `
      <div class="official-box">
        <div class="official-box-title">官方清冊原文（新北市夜間開放紅線統計表 114.12.31）</div>
        <table class="official-table">
          <tr><th>編號</th><td>${escapeHtml(p.seg_id)}</td><th>行政區</th><td>${escapeHtml(p.district)}</td></tr>
          <tr><th>路段</th><td colspan="3">${escapeHtml(p.segment)}</td></tr>
          <tr><th>開放時間</th><td colspan="3"><b>${escapeHtml(p.open_hours)}</b></td></tr>
        </table>
      </div>
    `;
  }
  if (p.rule_type === "taipei_extend_shorten") {
    return `
      <div class="official-box">
        <div class="official-box-title">官方清冊原文（禁停紅黃線延長或縮短管制路段彙整表）</div>
        <table class="official-table">
          <tr><th>編號</th><td>${escapeHtml(p.seg_id)}</td><th>行政區</th><td>${escapeHtml(p.district)}</td></tr>
          <tr><th>路段名</th><td>${escapeHtml(p.road)}</td><th>方向</th><td>${escapeHtml(p.direction || "—")}</td></tr>
          <tr><th>起點</th><td colspan="3">${escapeHtml(p.start_ref || "—")}</td></tr>
          <tr><th>迄點</th><td colspan="3">${escapeHtml(p.end_ref || "—")}</td></tr>
          <tr><th>管制時間</th><td colspan="3"><b>${escapeHtml(p.restrict_hours || "—")}</b></td></tr>
          <tr><th>備註</th><td colspan="3">${escapeHtml(p.note || "—")}</td></tr>
        </table>
      </div>
    `;
  }
  return `
    <div class="official-box">
      <div class="official-box-title">官方清冊原文（表二十三 假日開放黃線停車路段表）</div>
      <table class="official-table">
        <tr><th>編號</th><td>${escapeHtml(p.seg_id)}</td><th>行政區</th><td>${escapeHtml(p.district)}</td></tr>
        <tr><th>路段名</th><td>${escapeHtml(p.road)}</td><th>方向</th><td>${escapeHtml(p.direction || "—")}</td></tr>
        <tr><th>起點</th><td colspan="3">${escapeHtml(p.start_ref || "—")}</td></tr>
        <tr><th>起點門牌</th><td colspan="3">${escapeHtml(p.start_addr || "—")}</td></tr>
        <tr><th>迄點</th><td colspan="3">${escapeHtml(p.end_ref || "—")}</td></tr>
        <tr><th>迄點門牌</th><td colspan="3">${escapeHtml(p.end_addr || "—")}</td></tr>
        <tr><th>開放時間</th><td colspan="3"><b>${escapeHtml(p.open_hours || "—")}</b></td></tr>
        ${p.note ? `<tr class="note-warn-row"><th>⚠ 備註</th><td colspan="3"><b>${escapeHtml(p.note)}</b></td></tr>` : ""}
      </table>
    </div>
  `;
}

function getEvalContext() {
  const preset = timePresetSelect.value;
  dayOverrideSelect.disabled = preset !== "now";

  if (preset === "all") {
    timeBadgeEl.textContent = "全部時段顯示";
    timeBadgeEl.classList.remove("is-holiday");
    return { mode: "all", minutesOfDay: 0, isHoliday: true };
  }
  if (preset === "tonight22") {
    timeBadgeEl.textContent = "預覽：平日今晚 22:00";
    timeBadgeEl.classList.remove("is-holiday");
    return { mode: "preview", minutesOfDay: 22 * 60, isHoliday: false };
  }
  if (preset === "holiday10") {
    timeBadgeEl.textContent = "預覽：假日白天 10:00";
    timeBadgeEl.classList.add("is-holiday");
    return { mode: "preview", minutesOfDay: 10 * 60, isHoliday: true };
  }
  if (preset === "weekday14") {
    timeBadgeEl.textContent = "預覽：平日下午 14:00";
    timeBadgeEl.classList.remove("is-holiday");
    return { mode: "preview", minutesOfDay: 14 * 60, isHoliday: false };
  }

  const parts = TimeRules.getTaipeiParts(new Date());
  const hol = TimeRules.checkHoliday(parts, holidayCal, dayOverrideSelect.value);
  timeBadgeEl.textContent = `${parts.label} · ${hol.desc}`;
  timeBadgeEl.classList.toggle("is-holiday", hol.isHoliday);
  return { mode: "now", minutesOfDay: parts.minutesOfDay, isHoliday: hol.isHoliday };
}

function buildTooltipHtml(p, timeStatus) {
  const style = LAYER_STYLES[p.rule_type] || LAYER_STYLES.holiday_yellow_allowed;
  const sideRule = SideRules.classifySideRule(p);
  const timeBanner = `<div class="tooltip-time"><span class="pill ${timeStatus.badgeClass}">${escapeHtml(timeStatus.badgeText)}</span></div>`;
  const sideBanner = `<div class="tooltip-side"><span class="pill ${sideRule.badgeClass}">${escapeHtml(sideRule.badgeText)}</span></div>`;
  if (p.rule_type === "ntpc_night_red_allowed") {
    return `
      <div class="tooltip-card">
        <div class="tooltip-head">[${style.label}] #${escapeHtml(p.seg_id)} ${escapeHtml(p.district)}</div>
        ${timeBanner}
        ${sideBanner}
        <div><b>路段：</b>${escapeHtml(p.segment)}</div>
        <div><b>開放時間：</b>${escapeHtml(p.open_hours)}</div>
      </div>
    `;
  }
  if (p.rule_type === "taipei_extend_shorten") {
    return `
      <div class="tooltip-card">
        <div class="tooltip-head">[${style.label}] #${escapeHtml(p.seg_id)} ${escapeHtml(p.district)} ${escapeHtml(p.road)}（${escapeHtml(p.direction)}）</div>
        ${timeBanner}
        ${sideBanner}
        <div><b>起訖：</b>${escapeHtml(p.start_ref)} → ${escapeHtml(p.end_ref)}</div>
        <div><b>管制時間：</b>${escapeHtml(p.restrict_hours)}（${escapeHtml(p.note)}）</div>
      </div>
    `;
  }
  const startLine = [p.start_ref, p.start_addr].filter(Boolean).join("｜");
  const endLine = [p.end_ref, p.end_addr].filter(Boolean).join("｜");
  const noteLine = p.note
    ? `<div class="${hasExceptionNote(p) ? "tooltip-warn" : ""}"><b>⚠ 備註（例外路段）：</b>${escapeHtml(p.note)}</div>`
    : "";
  return `
    <div class="tooltip-card">
      <div class="tooltip-head">[${style.label}] #${escapeHtml(p.seg_id)} ${escapeHtml(p.district)} ${escapeHtml(p.road)}（${escapeHtml(p.direction || "—")}）</div>
      ${timeBanner}
      ${sideBanner}
      <div><b>起點：</b>${escapeHtml(startLine || "—")}</div>
      <div><b>迄點：</b>${escapeHtml(endLine || "—")}</div>
      <div><b>假日開放時間：</b>${escapeHtml(p.open_hours || "—")}${hasExceptionNote(p) ? ' <span class="pill pill-review">部分除外</span>' : ""}</div>
      ${noteLine}
    </div>
  `;
}

function buildPopupHtml(p, timeStatus) {
  const [lon, lat] = p.center;
  const style = LAYER_STYLES[p.rule_type] || LAYER_STYLES.holiday_yellow_allowed;
  const sideRule = SideRules.classifySideRule(p);
  return `
    <div class="popup-card">
      <div class="popup-title">${escapeHtml(p.city || "")} ${escapeHtml(formatDistrict(p.district))} ${escapeHtml(p.road)}</div>
      <div class="popup-time-banner"><span class="pill ${timeStatus.badgeClass}">${escapeHtml(timeStatus.badgeText)}</span></div>
      <div class="popup-side-banner"><span class="pill ${sideRule.badgeClass}">${escapeHtml(sideRule.badgeText)}</span></div>
      <div class="popup-badges">
        <span class="pill ${style.pillClass}">${escapeHtml(hoursSummary(p))}</span>
        ${hasExceptionNote(p) ? '<span class="pill pill-review">⚠ 含例外禁停（看備註）</span>' : ""}
        ${p.direction ? `<span class="pill">${escapeHtml(p.direction)}</span>` : ""}
        ${confidenceBadge(p)}
      </div>
      ${buildOfficialRowsHtml(p)}
      <div class="popup-actions">
        <a class="popup-btn btn-sv" href="${streetViewUrl(lat, lon)}" target="_blank" rel="noopener">查看街景附牌</a>
        <a class="popup-btn btn-nav" href="${mapsSearchUrl(lat, lon)}" target="_blank" rel="noopener">Google 地圖</a>
      </div>
    </div>
  `;
}

function isLayerEnabled(ruleType) {
  if (ruleType === "holiday_yellow_allowed") return chkTaipeiYellow.checked;
  if (ruleType === "taipei_extend_shorten") return chkTaipeiExtend.checked;
  if (ruleType === "ntpc_night_red_allowed") return chkNtpcRed.checked;
  return true;
}

function getFilteredFeatures() {
  const q = searchInput.value.trim().toLowerCase();
  const dist = districtSelect.value;
  const conf = confidenceSelect.value;

  const list = allFeatures.filter((f) => {
    const p = f.properties;
    if (!isLayerEnabled(p.rule_type)) return false;
    if (dist && formatDistrict(p.district) !== dist) return false;
    if (conf === "verified" && p.confidence === "needs_review") return false;
    if (conf === "needs_review" && p.confidence !== "needs_review") return false;
    if (!q) return true;
    const hay = [
      p.city,
      p.seg_id,
      p.district,
      p.road,
      p.segment,
      p.direction,
      p.start_ref,
      p.start_addr,
      p.end_ref,
      p.end_addr,
      p.open_hours,
      p.restrict_hours,
      p.note,
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(q);
  });

  if (userPos) {
    list.sort((a, b) => {
      const [al, at] = a.properties.center;
      const [bl, bt] = b.properties.center;
      return (
        haversineMeters(userPos.lat, userPos.lon, at, al) -
        haversineMeters(userPos.lat, userPos.lon, bt, bl)
      );
    });
  }
  return list;
}

function drawStyledPolyline(latlngs, style, dashArray, timeState) {
  const isClosed = timeState === "closed";
  const isUnknown = timeState === "unknown";
  const casingOpacity = isClosed ? 0.08 : isUnknown ? 0.25 : 0.42;
  const lineOpacity = isClosed ? 0.25 : isUnknown ? 0.65 : 0.95;
  const lineWeight = isClosed ? 3.5 : isUnknown ? 4 : 4.5;

  L.polyline(latlngs, {
    color: style.casing,
    weight: lineWeight + 3.5,
    opacity: casingOpacity,
    dashArray,
  }).addTo(layerGroup);
  return L.polyline(latlngs, {
    color: style.color,
    weight: lineWeight,
    opacity: lineOpacity,
    dashArray,
  }).addTo(layerGroup);
}

function drawOrderWeight(state) {
  if (state === "closed") return 0;
  if (state === "unknown") return 1;
  if (state === "warning") return 2;
  return 3;
}

function render(shouldFitBounds = false) {
  layerGroup.clearLayers();
  arrowLayerGroup.clearLayers();
  segmentListEl.innerHTML = "";

  const ctx = getEvalContext();
  const filtered = getFilteredFeatures().map((f) => ({
    feature: f,
    timeStatus: TimeRules.evaluateParkingStatus(f.properties, ctx),
  }));

  // Draw closed (semi-transparent) underneath and open segments on top
  const mapOrdered = [...filtered].sort(
    (a, b) => drawOrderWeight(a.timeStatus.state) - drawOrderWeight(b.timeStatus.state)
  );
  const bounds = [];
  const listEntries = [];

  for (const { feature: f, timeStatus } of mapOrdered) {
    const p = f.properties;
    const isReview = p.confidence === "needs_review";
    const style = LAYER_STYLES[p.rule_type] || LAYER_STYLES.holiday_yellow_allowed;
    const sideRule = SideRules.classifySideRule(p);
    const isClosed = timeStatus.state === "closed";
    const isUnknown = timeStatus.state === "unknown";
    const interactiveLayers = [];

    if (f.geometry.type === "Point") {
      const [lon, lat] = f.geometry.coordinates;
      const pt = [lat, lon];
      bounds.push(pt);
      const marker = L.circleMarker(pt, {
        radius: isClosed ? 6 : isReview ? 8 : 7,
        color: isReview ? "#991b1b" : style.casing,
        weight: isClosed ? 1.5 : 2,
        opacity: isClosed ? 0.35 : isUnknown ? 0.7 : 1,
        fillColor: isReview ? style.pointFill : style.color,
        fillOpacity: isClosed ? 0.22 : isUnknown ? 0.65 : 0.9,
      }).addTo(layerGroup);
      interactiveLayers.push(marker);
    } else {
      const rawLatLngs = f.geometry.coordinates.map(([lon, lat]) => [lat, lon]);
      rawLatLngs.forEach((pt) => bounds.push(pt));
      const baseDash = p.rule_type === "taipei_extend_shorten" ? "8 5" : null;

      if (sideRule.mode === "double") {
        interactiveLayers.push(
          drawStyledPolyline(SideRules.offsetLatLngs(rawLatLngs, 4.5, "double", null), style, baseDash, timeStatus.state),
          drawStyledPolyline(SideRules.offsetLatLngs(rawLatLngs, -4.5, "double", null), style, baseDash, timeStatus.state)
        );
      } else if (sideRule.mode === "dir_offset") {
        const oriented = SideRules.orientCoords(rawLatLngs, sideRule.travelDir);
        const offsetCoords = SideRules.offsetLatLngs(oriented, 5.5, "dir_offset", sideRule.compassSide);
        interactiveLayers.push(drawStyledPolyline(offsetCoords, style, baseDash, timeStatus.state));

        for (const arr of SideRules.sampleArrows(offsetCoords)) {
          const icon = L.divIcon({
            className: isClosed ? "dir-arrow-icon arrow-faded" : "dir-arrow-icon",
            html: `<svg width="14" height="14" viewBox="0 0 14 14" style="transform:rotate(${arr.deg.toFixed(1)}deg)"><path d="M7 1 L12 12 L7 9.5 L2 12 Z" fill="${style.casing}" stroke="#fff" stroke-width="1"/></svg>`,
            iconSize: [14, 14],
            iconAnchor: [7, 7],
          });
          L.marker([arr.lat, arr.lon], { icon, interactive: false }).addTo(arrowLayerGroup);
        }
      } else if (sideRule.mode === "compass_offset") {
        const offsetCoords = SideRules.offsetLatLngs(rawLatLngs, 5.5, "compass_offset", sideRule.compassSide);
        interactiveLayers.push(drawStyledPolyline(offsetCoords, style, baseDash, timeStatus.state));
      } else {
        interactiveLayers.push(drawStyledPolyline(rawLatLngs, style, baseDash || "5 5", timeStatus.state));
      }
    }

    const popupHtml = buildPopupHtml(p, timeStatus);
    const tooltipHtml = buildTooltipHtml(p, timeStatus);
    for (const lyr of interactiveLayers) {
      lyr.bindPopup(popupHtml);
      lyr.bindTooltip(tooltipHtml, {
        sticky: true,
        direction: "top",
        opacity: 0.96,
        className: "official-tooltip",
      });
      lyr.on("popupopen", () => lyr.closeTooltip());
    }
    listEntries.push({ p, timeStatus, sideRule, style, primaryLayer: interactiveLayers[0] });
  }

  // Sort list drawer: openNow first, then keep distance/original order
  listEntries.sort((a, b) => Number(b.timeStatus.openNow) - Number(a.timeStatus.openNow));
  for (const { p, timeStatus, sideRule, style, primaryLayer } of listEntries) {
    const isClosed = timeStatus.state === "closed";
    const li = document.createElement("li");
    li.className = isClosed ? "seg-item is-closed" : "seg-item";
    const distTag = userPos
      ? ` · 約 ${Math.round(haversineMeters(userPos.lat, userPos.lon, p.center[1], p.center[0]))}m`
      : "";
    const subText =
      p.rule_type === "ntpc_night_red_allowed"
        ? p.segment
        : `${p.direction || ""}｜${p.start_ref} → ${p.end_ref}`;
    li.innerHTML = `
      <div class="seg-item-title">
        <span>#${escapeHtml(p.seg_id)} ${escapeHtml(formatDistrict(p.district))} · ${escapeHtml(p.road)}</span>
        <span class="pill ${timeStatus.badgeClass}">${escapeHtml(timeStatus.openNow ? "可停" : isClosed ? "非此時段" : "留意")}</span>
      </div>
      <div class="seg-item-sub">${escapeHtml(subText)}${distTag}</div>
      <div class="seg-item-side">
        <span class="pill ${style.pillClass}">${escapeHtml(hoursSummary(p))}</span>
        <span class="pill ${sideRule.badgeClass}">${escapeHtml(sideRule.badgeText)}</span>
      </div>
    `;
    li.addEventListener("click", () => {
      listPanel.classList.add("hidden");
      if (primaryLayer.getBounds) {
        map.fitBounds(primaryLayer.getBounds(), { maxZoom: 17, padding: [36, 36] });
      } else {
        map.setView(primaryLayer.getLatLng(), 17);
      }
      primaryLayer.openPopup();
    });
    segmentListEl.appendChild(li);
  }

  updateArrowVisibility();
  const openCount = filtered.filter((x) => x.timeStatus.openNow).length;
  const closedCount = filtered.filter((x) => x.timeStatus.state === "closed").length;
  statusBar.textContent = `目前可停 ${openCount} 筆｜非此時段(半透明) ${closedCount} 筆｜共 ${filtered.length} 筆｜雙線＝雙向｜偏移＋箭頭＝單側`;

  if (shouldFitBounds && bounds.length > 0 && (searchInput.value.trim() || districtSelect.value || confidenceSelect.value)) {
    map.fitBounds(bounds, { maxZoom: 16, padding: [24, 24] });
  }
}

function locateMe() {
  if (!navigator.geolocation) {
    alert("此瀏覽器不支援 GPS 定位。");
    return;
  }
  locateBtn.textContent = "定位中…";
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      locateBtn.textContent = "📍 附近";
      userPos = { lat: pos.coords.latitude, lon: pos.coords.longitude };
      if (userMarker) map.removeLayer(userMarker);
      userMarker = L.circleMarker([userPos.lat, userPos.lon], {
        radius: 8,
        color: "#1d4ed8",
        fillColor: "#3b82f6",
        fillOpacity: 0.9,
      })
        .addTo(map)
        .bindPopup("目前位置");
      map.setView([userPos.lat, userPos.lon], 15);
      render(false);
      listPanel.classList.remove("hidden");
    },
    (err) => {
      locateBtn.textContent = "📍 附近";
      alert("無法取得定位：" + err.message);
    },
    { enableHighAccuracy: true, timeout: 10000 }
  );
}

searchInput.addEventListener("input", () => render(true));
districtSelect.addEventListener("change", () => render(true));
confidenceSelect.addEventListener("change", () => render(true));
chkTaipeiYellow.addEventListener("change", () => render(false));
chkTaipeiExtend.addEventListener("change", () => render(false));
chkNtpcRed.addEventListener("change", () => render(false));
timePresetSelect.addEventListener("change", () => render(false));
dayOverrideSelect.addEventListener("change", () => render(false));
locateBtn.addEventListener("click", locateMe);
listToggleBtn.addEventListener("click", () => listPanel.classList.toggle("hidden"));
closeListBtn.addEventListener("click", () => listPanel.classList.add("hidden"));

setInterval(() => {
  if (timePresetSelect.value === "now" && allFeatures.length > 0) {
    render(false);
  }
}, 60000);

Promise.all([
  fetch("./data/taipei_holiday_yellow.geojson").then((r) => r.json()),
  fetch("./data/taipei_extend_shorten.geojson").then((r) => r.json()),
  fetch("./data/ntpc_night_red.geojson").then((r) => r.json()),
  fetch("./data/taiwan_holidays.json").then((r) => r.json()).catch(() => null),
])
  .then(([yellowGj, extendGj, ntpcGj, holData]) => {
    if (holData && Array.isArray(holData.holidays)) {
      holidayCal = {
        ...holData,
        holidaySet: new Set(holData.holidays),
      };
    }
    const yf = yellowGj.features || [];
    const ef = extendGj.features || [];
    const nf = ntpcGj.features || [];
    allFeatures = [...yf, ...ef, ...nf];

    document.getElementById("cnt-yellow").textContent = `(${yf.length})`;
    document.getElementById("cnt-extend").textContent = `(${ef.length})`;
    document.getElementById("cnt-ntpc").textContent = `(${nf.length})`;
    metaDateEl.textContent = "北市 115.10.06｜新北 114.12.31";

    const districts = [...new Set(allFeatures.map((f) => `${f.properties.city} · ${formatDistrict(f.properties.district)}`))];
    for (const label of districts) {
      const distVal = label.split(" · ")[1];
      const opt = document.createElement("option");
      opt.value = distVal;
      opt.textContent = label;
      districtSelect.appendChild(opt);
    }
    render(false);
  })
  .catch((err) => {
    metaDateEl.textContent = "載入失敗";
    statusBar.textContent = "無法載入路段資料：" + err.message;
  });
