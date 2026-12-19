(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TimeRules = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  const WEEKDAYS_ZH = ["日", "一", "二", "三", "四", "五", "六"];

  function pad2(n) {
    return String(n).padStart(2, "0");
  }

  function getTaipeiParts(dateObj) {
    const tpe = new Date(dateObj.getTime() + 8 * 3600000);
    const year = tpe.getUTCFullYear();
    const month = tpe.getUTCMonth() + 1;
    const day = tpe.getUTCDate();
    const hour = tpe.getUTCHours();
    const minute = tpe.getUTCMinutes();
    const weekday = tpe.getUTCDay();
    const ymd = `${year}${pad2(month)}${pad2(day)}`;
    const minutesOfDay = hour * 60 + minute;
    const label = `${month}/${day}(${WEEKDAYS_ZH[weekday]}) ${pad2(hour)}:${pad2(minute)}`;
    return { year, ymd, month, day, hour, minute, minutesOfDay, weekday, label };
  }

  function checkHoliday(parts, calendarData, overrideMode) {
    if (overrideMode === "holiday") {
      return { isHoliday: true, desc: "手動指定假日" };
    }
    if (overrideMode === "weekday") {
      return { isHoliday: false, desc: "手動指定平日" };
    }
    if (calendarData && Array.isArray(calendarData.years) && calendarData.years.includes(parts.year)) {
      const hSet =
        calendarData.holidaySet instanceof Set
          ? calendarData.holidaySet
          : new Set(calendarData.holidays || []);
      const isHoliday = hSet.has(parts.ymd);
      const desc =
        (calendarData.descriptions && calendarData.descriptions[parts.ymd]) ||
        (isHoliday ? "例假日" : "平日");
      return { isHoliday, desc };
    }
    const isHoliday = parts.weekday === 0 || parts.weekday === 6;
    return { isHoliday, desc: isHoliday ? "例假日" : "平日" };
  }

  function parseTimeWindows(rawStr) {
    if (!rawStr) return null;
    const s = String(rawStr).trim();
    // Reject prose/weekday text or official typo strings (e.g. 周五108~周一~06)
    if (/[周週\u4e00-\u9fff]/.test(s)) return null;

    const norm = s.replace(/[~～]/g, "-").replace(/\s*-\s*/g, "-");
    const tokens = norm.split(/[\s,]+/).filter(Boolean);
    const re = /^(\d{1,2})(?::(\d{2}))?-(\d{1,2})(?::(\d{2}))?$/;
    const windows = [];
    for (const tok of tokens) {
      const match = re.exec(tok);
      if (!match) return null;
      const h1 = Number(match[1]);
      const m1 = match[2] ? Number(match[2]) : 0;
      const h2 = Number(match[3]);
      const m2 = match[4] ? Number(match[4]) : 0;
      if (h1 > 24 || h2 > 24 || m1 >= 60 || m2 >= 60) {
        return null;
      }
      windows.push({ startMin: h1 * 60 + m1, endMin: h2 * 60 + m2 });
    }
    return windows.length > 0 ? windows : null;
  }

  function isInWindows(minutesOfDay, windows) {
    if (!windows || windows.length === 0) return false;
    for (const w of windows) {
      if (w.startMin === 0 && w.endMin === 1440) return true;
      if (w.startMin < w.endMin) {
        if (minutesOfDay >= w.startMin && minutesOfDay < w.endMin) return true;
      } else if (w.startMin > w.endMin) {
        // Overnight span (e.g. 22:00-07:00)
        if (minutesOfDay >= w.startMin || minutesOfDay < w.endMin) return true;
      }
    }
    return false;
  }

  function evaluateParkingStatus(props, ctx) {
    if (ctx && ctx.mode === "all") {
      return {
        state: "all",
        openNow: true,
        badgeText: "不限時段顯示",
        badgeClass: "pill-time-all",
      };
    }

    if (props.rule_type === "taipei_extend_shorten") {
      return {
        state: "warning",
        openNow: false,
        badgeText: "⚠ 延長/縮短禁停警示",
        badgeClass: "pill-extend",
      };
    }

    if (props.rule_type === "holiday_yellow_allowed") {
      if (ctx.isHoliday) {
        const windows = parseTimeWindows(props.open_hours);
        if (windows && isInWindows(ctx.minutesOfDay, windows)) {
          return {
            state: "open",
            openNow: true,
            badgeText: "🟢 目前可停（假日開放中）",
            badgeClass: "pill-time-open",
          };
        }
        return {
          state: "closed",
          openNow: false,
          badgeText: `🕒 目前非開放時段（假日 ${props.open_hours}）`,
          badgeClass: "pill-time-closed",
        };
      }
      // Weekday: standard yellow line opens 20:00-07:00 unless extended ban applies
      if (ctx.minutesOfDay >= 1200 || ctx.minutesOfDay < 420) {
        return {
          state: "open_night",
          openNow: true,
          badgeText: "🟢 目前可停（一般黃線夜間 20~07；留意延長牌面）",
          badgeClass: "pill-time-open",
        };
      }
      return {
        state: "closed",
        openNow: false,
        badgeText: "🕒 非目前時段（平日 20:00 後或假日開放）",
        badgeClass: "pill-time-closed",
      };
    }

    if (props.rule_type === "ntpc_night_red_allowed") {
      const windows = parseTimeWindows(props.open_hours);
      if (!windows) {
        return {
          state: "unknown",
          openNow: false,
          badgeText: "⚠ 官方時段文字異常，請依現場附牌",
          badgeClass: "pill-time-unknown",
        };
      }
      if (isInWindows(ctx.minutesOfDay, windows)) {
        return {
          state: "open",
          openNow: true,
          badgeText: `🟢 目前可停（夜間紅線 ${props.open_hours}）`,
          badgeClass: "pill-time-open",
        };
      }
      return {
        state: "closed",
        openNow: false,
        badgeText: `🕒 非目前時段（開放 ${props.open_hours}）`,
        badgeClass: "pill-time-closed",
      };
    }

    return {
      state: "all",
      openNow: true,
      badgeText: "顯示中",
      badgeClass: "pill-time-all",
    };
  }

  return {
    getTaipeiParts,
    checkHoliday,
    parseTimeWindows,
    isInWindows,
    evaluateParkingStatus,
  };
});
