(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.SideRules = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  const COMPASS_MAP = {
    北側: { code: "N", target: [0, 1] },
    南側: { code: "S", target: [0, -1] },
    東側: { code: "E", target: [1, 0] },
    西側: { code: "W", target: [-1, 0] },
  };

  const DIR_RULES = [
    { re: /南[往向]北|往北/, travelDir: "N", compassSide: "E", label: "南往北（東側）" },
    { re: /北[往向]南|往南/, travelDir: "S", compassSide: "W", label: "北往南（西側）" },
    { re: /西[往向]東|往東/, travelDir: "E", compassSide: "S", label: "西往東（南側）" },
    { re: /東[往向]西|往西/, travelDir: "W", compassSide: "N", label: "東往西（北側）" },
  ];

  function classifySideRule(p) {
    const dirRaw = String(p.direction || "").replace(/\s+/g, "");
    const segRaw = String(p.segment || "").replace(/\s+/g, "");
    const combined = `${dirRaw} ${segRaw}`;

    // 1. Explicit odd/even house-number side (never guess curb offset)
    if (combined.includes("單號側")) {
      return {
        mode: "center_warn",
        travelDir: null,
        compassSide: null,
        badgeText: "⚠ 僅限單號側（對照門牌）",
        badgeClass: "pill-side-warn",
        isSingleSide: true,
      };
    }
    if (combined.includes("雙號側")) {
      return {
        mode: "center_warn",
        travelDir: null,
        compassSide: null,
        badgeText: "⚠ 僅限雙號側（對照門牌）",
        badgeClass: "pill-side-warn",
        isSingleSide: true,
      };
    }

    // 2. Taipei "雙向" rows whose address text specifies a single side (e.g. 西側:... / 東側:...)
    const addrText = `${p.start_addr || ""} ${p.end_addr || ""}`.replace(/\s+/g, "");
    const addrSides = Object.keys(COMPASS_MAP).filter((k) => addrText.includes(k));
    if ((dirRaw === "雙向" || dirRaw === "雙側") && addrSides.length === 1) {
      const sideZh = addrSides[0];
      return {
        mode: "compass_offset",
        travelDir: null,
        compassSide: COMPASS_MAP[sideZh].code,
        badgeText: `⚠ 僅限單側（${sideZh}）`,
        badgeClass: "pill-side-single",
        isSingleSide: true,
      };
    }

    // 3. True both-sides
    if (dirRaw === "雙向" || dirRaw === "雙側") {
      return {
        mode: "double",
        travelDir: null,
        compassSide: null,
        badgeText: "雙向（兩側皆有）",
        badgeClass: "pill-side-both",
        isSingleSide: false,
      };
    }

    // 4. Cardinal travel direction (right curb of travel direction)
    for (const rule of DIR_RULES) {
      if (rule.re.test(dirRaw) || rule.re.test(segRaw)) {
        return {
          mode: "dir_offset",
          travelDir: rule.travelDir,
          compassSide: rule.compassSide,
          badgeText: `⚠ 僅限單側：${rule.label}`,
          badgeClass: "pill-side-single",
          isSingleSide: true,
        };
      }
    }

    // 5. Explicit compass side without travel direction (北側/南側/東側/西側)
    for (const [sideZh, info] of Object.entries(COMPASS_MAP)) {
      if (dirRaw.includes(sideZh)) {
        return {
          mode: "compass_offset",
          travelDir: null,
          compassSide: info.code,
          badgeText: `⚠ 僅限單側（${sideZh}）`,
          badgeClass: "pill-side-single",
          isSingleSide: true,
        };
      }
    }

    // 6. Non-cardinal single side / NTPC directional / house-number spans
    const mToward = segRaw.match(/往[^、，)]+/);
    if (mToward) {
      return {
        mode: "center_warn",
        travelDir: null,
        compassSide: null,
        badgeText: `⚠ 僅限單側（${mToward[0]}，依現場附牌）`,
        badgeClass: "pill-side-warn",
        isSingleSide: true,
      };
    }
    if (/單側|側|對向|對側/.test(combined)) {
      return {
        mode: "center_warn",
        travelDir: null,
        compassSide: null,
        badgeText: "⚠ 僅限單側（依現場附牌）",
        badgeClass: "pill-side-warn",
        isSingleSide: true,
      };
    }

    return {
      mode: "center_warn",
      travelDir: null,
      compassSide: null,
      badgeText: "⚠ 依門牌與現場附牌確認側別",
      badgeClass: "pill-side-warn",
      isSingleSide: true,
    };
  }

  function orientCoords(latlngs, travelDir) {
    if (!latlngs || latlngs.length < 2 || !travelDir) return latlngs.slice();
    const first = latlngs[0];
    const last = latlngs[latlngs.length - 1];
    const dLat = last[0] - first[0];
    const dLon = last[1] - first[1];
    const shouldReverse =
      (travelDir === "N" && dLat < 0) ||
      (travelDir === "S" && dLat > 0) ||
      (travelDir === "E" && dLon < 0) ||
      (travelDir === "W" && dLon > 0);
    return shouldReverse ? latlngs.slice().reverse() : latlngs.slice();
  }

  function offsetLatLngs(latlngs, meters, mode, compassSide) {
    if (!latlngs || latlngs.length < 2 || meters === 0) return latlngs.slice();
    const meanLat = latlngs.reduce((acc, p) => acc + p[0], 0) / latlngs.length;
    const mPerDegLat = 111320.0;
    const mPerDegLon = 111320.0 * Math.cos((meanLat * Math.PI) / 180.0);

    // Determine overall chord sign when aligning to a fixed compass side
    let sign = 1;
    if (mode === "compass_offset" && compassSide) {
      const targetVec = { N: [0, 1], S: [0, -1], E: [1, 0], W: [-1, 0] }[compassSide];
      const first = latlngs[0];
      const last = latlngs[latlngs.length - 1];
      const cx = (last[1] - first[1]) * mPerDegLon;
      const cy = (last[0] - first[0]) * mPerDegLat;
      const clen = Math.hypot(cx, cy) || 1;
      const rnx = cy / clen;
      const rny = -cx / clen;
      if (rnx * targetVec[0] + rny * targetVec[1] < 0) {
        sign = -1;
      }
    }

    const out = [];
    for (let i = 0; i < latlngs.length; i++) {
      const pPrev = latlngs[Math.max(0, i - 1)];
      const pNext = latlngs[Math.min(latlngs.length - 1, i + 1)];
      const tx = (pNext[1] - pPrev[1]) * mPerDegLon;
      const ty = (pNext[0] - pPrev[0]) * mPerDegLat;
      const len = Math.hypot(tx, ty);
      if (len < 1e-6) {
        out.push(latlngs[i].slice());
        continue;
      }
      const ux = tx / len;
      const uy = ty / len;
      const nx = uy * sign;
      const ny = -ux * sign;
      out.push([
        latlngs[i][0] + (meters * ny) / mPerDegLat,
        latlngs[i][1] + (meters * nx) / mPerDegLon,
      ]);
    }
    return out;
  }

  function polylineLengthMeters(latlngs) {
    let total = 0;
    for (let i = 1; i < latlngs.length; i++) {
      const a = latlngs[i - 1];
      const b = latlngs[i];
      const cosLat = Math.cos(((a[0] + b[0]) * 0.5 * Math.PI) / 180.0);
      total += Math.hypot((b[1] - a[1]) * 111320 * cosLat, (b[0] - a[0]) * 111320);
    }
    return total;
  }

  function sampleArrows(latlngs) {
    if (!latlngs || latlngs.length < 2) return [];
    const total = polylineLengthMeters(latlngs);
    if (total < 20) return [];
    const fractions = total > 450 ? [0.25, 0.5, 0.75] : [0.5];
    const arrows = [];

    for (const frac of fractions) {
      const targetDist = total * frac;
      let acc = 0;
      for (let i = 1; i < latlngs.length; i++) {
        const a = latlngs[i - 1];
        const b = latlngs[i];
        const cosLat = Math.cos(((a[0] + b[0]) * 0.5 * Math.PI) / 180.0);
        const dx = (b[1] - a[1]) * 111320 * cosLat;
        const dy = (b[0] - a[0]) * 111320;
        const segLen = Math.hypot(dx, dy);
        if (acc + segLen >= targetDist && segLen > 0) {
          const t = (targetDist - acc) / segLen;
          const lat = a[0] + t * (b[0] - a[0]);
          const lon = a[1] + t * (b[1] - a[1]);
          const deg = (Math.atan2(dx, dy) * 180) / Math.PI;
          arrows.push({ lat, lon, deg });
          break;
        }
        acc += segLen;
      }
    }
    return arrows;
  }

  return {
    classifySideRule,
    orientCoords,
    offsetLatLngs,
    polylineLengthMeters,
    sampleArrows,
  };
});
