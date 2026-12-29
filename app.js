/* ============================================================================
   雪国抄｜YUKIGUNI ATLAS — Interactive Engine
   Single-rAF Powder Snow + Smooth SVG ViewBox Fly-To + Web Audio Hearth
   ============================================================================ */

(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const state = {
    spots: [],
    mapData: null,
    liveData: null,
    activeIndex: 0,
    zoomMode: "corridor", // "corridor" | "all"
    theme: localStorage.getItem("yukiguni-theme") || "bluehour",
    soundOn: false,
    filters: {
      query: "",
      goodSnowOnly: false,
      railDirectOnly: false,
      flatClearedOnly: false,
      shelter: "all",
    },
    currentViewBox: [0, 0, 460, 360],
    targetViewBox: [0, 0, 460, 360],
    flakes: [],
    windTarget: 0.35,
    snowDensityTarget: 42,
    audioCtx: null,
    hearthGain: null,
  };

  const els = {};

  function cacheElements() {
    const ids = [
      "powderSnowCanvas", "headerCoords", "syncTicker", "soundToggleBtn", "soundBtnLabel",
      "themeToggleBtn", "indexOpenBtn", "indexCloseBtn", "corridorTabs", "brandHomeBtn",
      "mobileMapToggle", "mobileSnowQuick", "mapCompassPanel", "mapCorridorLabel",
      "mapRailLabel", "zoomCorridorBtn", "zoomAllBtn", "japanSnowSvg", "svgGridLayer",
      "svgLandLayer", "svgSnowBeltLayer", "svgRailLayer", "svgNodesLayer",
      "corridorStationStrip", "telSnowCm", "telSnow24h", "telTierBadge", "telTemp",
      "telWind", "telElev", "telStation", "telAdvice", "spineCorridor", "spineTitle",
      "spotHeroImg", "spotPositioningNote", "spotImageCredit", "spotTitle", "spotTitleJa",
      "spotProse", "spotTransit", "spotFootwear", "spotLight", "shelterMeta",
      "shelterName", "shelterDesc", "shelterPitfall", "planBBtn", "planBLabel",
      "planBText", "prevSpotBtn", "nextSpotBtn", "pagerCounter", "mPrevBtn",
      "mNextBtn", "mPlanBBtn", "drawerBackdrop", "indexDrawer", "drawerResultCount",
      "drawerSearch", "fltGoodSnow", "fltRailDirect", "fltFlatCleared", "fltShelterGroup",
      "drawerSpotList",
    ];
    for (const id of ids) els[id] = document.getElementById(id);
  }

  /* ------------------ Map Projection (Mercator-like linear) ------------------ */
  const PROJ_REF_LAT = 39.5;
  const COS_LAT = Math.cos((PROJ_REF_LAT * Math.PI) / 180);

  function proj(lng, lat) {
    // Flip Y for SVG so north is up
    return [lng * COS_LAT * 100, -lat * 100];
  }

  function bboxToViewBox(bbox) {
    const [minLng, minLat, maxLng, maxLat] = bbox;
    const [x1, y2] = proj(minLng, minLat);
    const [x2, y1] = proj(maxLng, maxLat);
    const w = x2 - x1;
    const h = y2 - y1;
    return [x1, y1, w, h];
  }

  function svgEl(tag, attrs = {}) {
    const n = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  }

  function ringToPath(ring) {
    if (!ring || !ring.length) return "";
    const parts = ring.map((pt, i) => {
      const [x, y] = proj(pt[0], pt[1]);
      return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    });
    return parts.join("") + "Z";
  }

  function lineToPath(pts) {
    return pts
      .map((pt, i) => {
        const [x, y] = proj(pt[0], pt[1]);
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join("");
  }

  function tierColor(code) {
    const isHosho = document.documentElement.getAttribute("data-theme") === "hosho";
    if (code === "fresh_peak") return isHosho ? "#C83E2B" : "#E89B48";
    if (code === "clear_silver") return isHosho ? "#2B6CB0" : "#7CC4FA";
    if (code === "morning_frost") return isHosho ? "#63B3ED" : "#CFE7FF";
    if (code === "blizzard_alert") return isHosho ? "#B83227" : "#E56B55";
    return isHosho ? "#8896A4" : "#6C7D92";
  }

  function buildStaticMap() {
    if (!state.mapData) return;
    els.svgGridLayer.innerHTML = "";
    els.svgLandLayer.innerHTML = "";
    els.svgSnowBeltLayer.innerHTML = "";
    els.svgRailLayer.innerHTML = "";

    // Graticule grid
    for (let lng = 132; lng <= 148; lng += 1) {
      const [x] = proj(lng, 30);
      const [, y1] = proj(lng, 47);
      const [, y2] = proj(lng, 30);
      els.svgGridLayer.appendChild(svgEl("line", { x1: x, y1, x2: x, y2, class: "map-grid-line" }));
    }
    for (let lat = 31; lat <= 46; lat += 1) {
      const [x1, y] = proj(132, lat);
      const [x2] = proj(148, lat);
      els.svgGridLayer.appendChild(svgEl("line", { x1, y1: y, x2, y2: y, class: "map-grid-line" }));
    }

    // Japan landmass
    for (const pref of state.mapData.prefectures) {
      const d = pref.r.map(ringToPath).join(" ");
      els.svgLandLayer.appendChild(svgEl("path", { d, class: "map-land-poly" }));
    }

    // Snow belt shading
    for (const poly of state.mapData.snow_belt_polygons) {
      els.svgSnowBeltLayer.appendChild(svgEl("path", { d: ringToPath(poly), class: "map-snow-belt" }));
    }

    // Scenic snow railway spines
    for (const c of state.mapData.corridors) {
      for (const line of c.railway_lines) {
        els.svgRailLayer.appendChild(
          svgEl("path", {
            d: lineToPath(line),
            class: "map-rail-line",
            "data-corridor": c.id,
          })
        );
      }
    }

    const active = getActiveSpot();
    const initialBox = getTargetViewBox(active.corridor_id);
    state.currentViewBox = [...initialBox];
    state.targetViewBox = [...initialBox];
    applyViewBox(state.currentViewBox);
  }

  function getTargetViewBox(corridorId) {
    if (!state.mapData) return [0, 0, 460, 360];
    if (state.zoomMode === "all") return bboxToViewBox(state.mapData.all_bbox);
    const cor = state.mapData.corridors.find((c) => c.id === corridorId);
    return bboxToViewBox(cor ? cor.bbox : state.mapData.all_bbox);
  }

  function applyViewBox(vb) {
    els.japanSnowSvg.setAttribute("viewBox", vb.map((v) => v.toFixed(2)).join(" "));
  }

  function renderMapNodes() {
    if (!state.mapData) return;
    const active = getActiveSpot();
    const vbW = state.targetViewBox[2];
    const scale = vbW / 460;

    // Highlight active railway corridor
    els.svgRailLayer.querySelectorAll(".map-rail-line").forEach((line) => {
      const match = state.zoomMode === "all" || line.getAttribute("data-corridor") === active.corridor_id;
      line.classList.toggle("corridor-active", match && line.getAttribute("data-corridor") === active.corridor_id);
    });

    els.svgNodesLayer.innerHTML = "";
    const sorted = [...state.spots].sort((a, b) => (a.id === active.id ? 1 : b.id === active.id ? -1 : 0));

    for (const sp of sorted) {
      const lv = getLive(sp.id);
      const isCur = sp.id === active.id;
      const inCor = sp.corridor_id === active.corridor_id;
      const [x, y] = proj(sp.coords.lng, sp.coords.lat);
      const fill = tierColor(lv.code);

      const g = svgEl("g", {
        class: "map-node-group",
        opacity: state.zoomMode === "all" || inCor ? "1" : "0.28",
      });
      g.addEventListener("click", () => selectSpotById(sp.id));

      if (isCur) {
        const ring = svgEl("circle", {
          cx: x,
          cy: y,
          r: (11 * scale).toFixed(2),
          fill: "none",
          stroke: "var(--accent-warm)",
          "stroke-width": "1.6",
          "vector-effect": "non-scaling-stroke",
          filter: "url(#amberGlow)",
        });
        g.appendChild(ring);
      }

      const r = (isCur ? 5.6 : inCor ? 3.8 : 2.8) * scale;
      const dot = svgEl("circle", {
        cx: x,
        cy: y,
        r: r.toFixed(2),
        fill: isCur ? "var(--accent-warm)" : fill,
        stroke: "var(--map-water)",
        "stroke-width": "1.2",
        "vector-effect": "non-scaling-stroke",
        class: "map-node-dot",
      });
      g.appendChild(dot);

      if (isCur || (state.zoomMode === "corridor" && inCor)) {
        const shortName = getShortLabel(sp);
        // Smart anchor offsets for tight clusters so labels never collide
        let dx = isCur ? 9 : 6;
        let dy = 3;
        let anchor = "start";
        if (sp.order === 4) { dx = -7; dy = 4; anchor = "end"; }
        else if (sp.order === 5) { dx = 7; dy = 11; anchor = "start"; }
        else if (sp.order === 3) { dx = 6; dy = -4; anchor = "start"; }
        else if (sp.order === 14) { dx = -7; dy = -2; anchor = "end"; }
        else if (sp.order === 15) { dx = 6; dy = 12; anchor = "start"; }
        else if (sp.order === 20) { dx = -7; dy = -5; anchor = "end"; }
        else if (sp.order === 21) { dx = -7; dy = 11; anchor = "end"; }
        else if (sp.order === 30) { dx = -7; dy = -4; anchor = "end"; }
        else if (sp.order === 31) { dx = 7; dy = 4; anchor = "start"; }
        else if (sp.order === 32) { dx = -7; dy = 10; anchor = "end"; }
        else if (sp.order === 11) { dx = -7; dy = -4; anchor = "end"; }
        else if (sp.order === 12) { dx = 7; dy = 10; anchor = "start"; }

        const txt = svgEl("text", {
          x: (x + dx * scale).toFixed(2),
          y: (y + dy * scale).toFixed(2),
          "text-anchor": anchor,
          "font-size": ((isCur ? 10.6 : 9.2) * scale).toFixed(2),
          "font-weight": isCur ? "600" : "400",
          class: "map-node-label",
        });
        txt.textContent = `${String(sp.order).padStart(2, "0")} ${shortName}`;
        g.appendChild(txt);
      }

      els.svgNodesLayer.appendChild(g);
    }
  }

  /* ------------------ Data Helpers ------------------ */
  function getActiveSpot() {
    return state.spots[state.activeIndex] || state.spots[0];
  }

  function getLive(spotId) {
    return (
      state.liveData?.spots?.[spotId] || {
        code: "thin_thaw",
        label: "淡雪・残雪注意",
        short: "淡雪残雪",
        advice: "气象数据同步中。",
        snow_cm: 0,
        snow24h_cm: 0,
        temp_c: null,
        wind_ms: null,
        station_name: "--",
      }
    );
  }

  /* ------------------ Rendering UI ------------------ */
  function renderCorridorRibbon() {
    if (!state.mapData) return;
    const active = getActiveSpot();
    els.corridorTabs.innerHTML = "";
    for (const c of state.mapData.corridors) {
      const corSpots = state.spots.filter((s) => s.corridor_id === c.id);
      const goodCount = corSpots.filter((s) =>
        ["fresh_peak", "clear_silver", "morning_frost"].includes(getLive(s.id).code)
      ).length;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = "corridor-tab" + (c.id === active.corridor_id ? " active" : "");
      btn.setAttribute("aria-selected", String(c.id === active.corridor_id));
      btn.innerHTML = `<span class="ctab-main">${c.no} · ${c.title}</span><span class="ctab-count tabular">${goodCount}/${corSpots.length}</span>`;
      btn.addEventListener("click", () => {
        const firstIdx = state.spots.findIndex((s) => s.corridor_id === c.id);
        if (firstIdx >= 0) {
          state.zoomMode = "corridor";
          updateZoomButtons();
          selectSpot(firstIdx);
        }
      });
      els.corridorTabs.appendChild(btn);
    }
  }

  function updateZoomButtons() {
    els.zoomCorridorBtn.classList.toggle("active", state.zoomMode === "corridor");
    els.zoomAllBtn.classList.toggle("active", state.zoomMode === "all");
  }

  const SHORT_LABELS = {
    1: "余吴湖", 2: "牧野水杉", 3: "大原宝泉院", 4: "龙安寺", 5: "诗仙堂", 6: "美山茅葺",
    7: "越后汤泽", 8: "松代农舞台", 9: "小布施", 10: "饭山雪屋", 11: "安昙野蓼川", 12: "松本城", 13: "中轻井泽",
    14: "长町武家", 15: "铃木大拙馆", 16: "雨晴海岸", 17: "庄川峡", 18: "五箇山", 19: "飞驒古川", 20: "新穗高", 21: "平汤・福地",
    22: "汤野上・只见", 23: "藏王树冰", 24: "大泽温泉", 25: "乳头温泉", 26: "角馆雪堤", 27: "奥入濑", 28: "津轻暖炉", 29: "五能线",
    30: "朝里・钱函", 31: "札幌森彦", 32: "定山溪", 33: "东川町", 34: "支笏湖", 35: "屈斜路湖", 36: "北滨站流冰",
  };

  function getShortLabel(sp) {
    return SHORT_LABELS[sp.order] || sp.name_zh.split("·")[1]?.trim().slice(0, 5) || sp.name_zh.slice(0, 5);
  }

  function renderCorridorStations(active) {
    els.corridorStationStrip.innerHTML = "";
    const peers = state.spots.filter((s) => s.corridor_id === active.corridor_id);
    for (const sp of peers) {
      const lv = getLive(sp.id);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "station-chip tabular" + (sp.id === active.id ? " active" : "");
      btn.textContent = `${String(sp.order).padStart(2, "0")} ${getShortLabel(sp)} · ${lv.snow_cm}cm`;
      btn.addEventListener("click", () => selectSpotById(sp.id));
      els.corridorStationStrip.appendChild(btn);
    }
  }

  function renderActiveSpot(triggerFade = true) {
    const sp = getActiveSpot();
    if (!sp) return;
    const lv = getLive(sp.id);
    const cor = state.mapData?.corridors.find((c) => c.id === sp.corridor_id);

    // Header coordinates
    els.headerCoords.textContent = `${sp.coords.lat.toFixed(4)}°N · ${sp.coords.lng.toFixed(4)}°E`;

    // Corridor labels
    els.mapCorridorLabel.textContent = `${sp.corridor_no} · ${sp.corridor_name}`;
    els.mapRailLabel.textContent = cor ? cor.rail_label : sp.transit_note;
    renderCorridorRibbon();
    renderCorridorStations(sp);

    // Target viewBox Fly-To
    state.targetViewBox = getTargetViewBox(sp.corridor_id);
    if (REDUCED_MOTION) {
      state.currentViewBox = [...state.targetViewBox];
      applyViewBox(state.currentViewBox);
    }
    renderMapNodes();

    // Telemetry
    els.telSnowCm.textContent = String(lv.snow_cm ?? 0);
    els.telSnow24h.textContent = `+${lv.snow24h_cm ?? 0}cm / 24h`;
    els.telTierBadge.textContent = lv.label;
    els.telTierBadge.setAttribute("data-tier", lv.code);
    els.telTemp.textContent = lv.temp_c !== null && lv.temp_c !== undefined ? `${lv.temp_c.toFixed(1)}°C` : "欠測";
    els.telWind.textContent = lv.wind_ms !== null && lv.wind_ms !== undefined ? `${lv.wind_ms.toFixed(1)} m/s` : "欠測";
    els.telElev.textContent = `${sp.elevation_m}m`;
    els.telStation.textContent = `${lv.station_name} (${lv.station_id || "--"})`;
    els.telAdvice.textContent = lv.advice;
    els.mobileSnowQuick.textContent = `${lv.snow_cm ?? 0}cm · ${lv.short}`;

    // Adjust ambient powder snow canvas physics smoothly
    state.snowDensityTarget = Math.min(86, Math.max(18, 18 + (lv.snow24h_cm || 0) * 2.1));
    state.windTarget = Math.min(2.6, Math.max(0.25, (lv.wind_ms || 2.0) * 0.22));

    // Tategaki spine
    els.spineCorridor.textContent = `${sp.corridor_no} · ${sp.corridor_name}`;
    els.spineTitle.textContent = sp.tategaki_title;

    // Plate crossfade
    const swapImg = () => {
      els.spotHeroImg.src = sp.image;
      els.spotHeroImg.alt = sp.name_zh;
      els.spotHeroImg.classList.remove("is-switching");
    };
    if (triggerFade && !REDUCED_MOTION) {
      els.spotHeroImg.classList.add("is-switching");
      window.setTimeout(swapImg, 90);
    } else {
      swapImg();
    }

    els.spotPositioningNote.textContent =
      sp.positioning === "平替" && sp.replaces_hotspot
        ? `清静平替 · 避开「${sp.replaces_hotspot}」`
        : "孤品收录 · 无可替代的冬日水岸与雪村绝景";
    els.spotImageCredit.textContent = sp.image_credit || "";

    // Narrative
    els.spotTitle.textContent = sp.name_zh;
    els.spotTitleJa.textContent = sp.name_ja;
    els.spotProse.innerHTML = sp.narrative.map((p) => `<p>${escapeHtml(p)}</p>`).join("");
    els.spotTransit.textContent = sp.transit_note;
    els.spotFootwear.textContent = sp.footwear_note;
    els.spotLight.textContent = sp.best_light_window;

    // Warm Shelter
    const ws = sp.warm_shelter;
    els.shelterMeta.textContent = `${ws.category} · ${ws.distance_label}`;
    els.shelterName.textContent = ws.name;
    els.shelterDesc.textContent = ws.description;
    if (ws.pitfall_warning) {
      els.shelterPitfall.textContent = ws.pitfall_warning;
      els.shelterPitfall.classList.remove("hidden");
    } else {
      els.shelterPitfall.classList.add("hidden");
    }

    // Dual-Mode Plan-B Strip
    const isBlizzard = lv.code === "blizzard_alert";
    const isThaw = lv.code === "thin_thaw";
    els.planBBtn.classList.toggle("is-alert", isBlizzard);
    if (sp.corridor_id === "kansai" && lv.code === "morning_frost") {
      els.planBLabel.textContent = "明朝・雪化粧レーダー";
    } else if (isBlizzard) {
      els.planBLabel.textContent = "暴雪運休・退避 B 計画";
    } else if (isThaw) {
      els.planBLabel.textContent = "穿隧追雪 B 計画";
    } else {
      els.planBLabel.textContent = sp.plan_b.label;
    }
    els.planBText.textContent = `${sp.plan_b.condition}：${sp.plan_b.action_text}`;

    // Pager counter
    els.pagerCounter.textContent = `${String(sp.order).padStart(2, "0")} / ${state.spots.length}`;

    // Update URL hash quietly for shareability
    if (history.replaceState) {
      history.replaceState(null, "", `#${sp.id}`);
    }

    if (!els.indexDrawer.classList.contains("hidden")) renderDrawerList();
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function selectSpot(idx) {
    const total = state.spots.length;
    if (!total) return;
    state.activeIndex = ((idx % total) + total) % total;
    renderActiveSpot(true);
    playSnowStepTick();
  }

  function selectSpotById(id) {
    const idx = state.spots.findIndex((s) => s.id === id);
    if (idx >= 0) selectSpot(idx);
  }

  /* ------------------ Index Drawer ------------------ */
  function openDrawer() {
    els.drawerBackdrop.classList.remove("hidden");
    els.indexDrawer.classList.remove("hidden");
    els.indexOpenBtn.setAttribute("aria-expanded", "true");
    renderDrawerList();
    els.drawerSearch.focus();
  }

  function closeDrawer() {
    els.drawerBackdrop.classList.add("hidden");
    els.indexDrawer.classList.add("hidden");
    els.indexOpenBtn.setAttribute("aria-expanded", "false");
  }

  function renderDrawerList() {
    const q = state.filters.query.trim().toLowerCase();
    const active = getActiveSpot();
    const filtered = state.spots.filter((sp) => {
      const lv = getLive(sp.id);
      if (state.filters.goodSnowOnly && !["fresh_peak", "clear_silver", "morning_frost"].includes(lv.code)) {
        return false;
      }
      if (state.filters.railDirectOnly && sp.transit_tier !== "rail_direct") return false;
      if (state.filters.flatClearedOnly && sp.walkability !== "flat_cleared") return false;
      if (state.filters.shelter !== "all" && sp.warm_shelter.category !== state.filters.shelter) return false;
      if (q) {
        const hay = `${sp.name_zh} ${sp.name_ja} ${sp.corridor_name} ${sp.replaces_hotspot || ""} ${sp.transit_note} ${sp.warm_shelter.name}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    els.drawerResultCount.textContent = `命中 ${filtered.length} / ${state.spots.length} 处平缓雪景`;
    els.drawerSpotList.innerHTML = "";

    for (const sp of filtered) {
      const lv = getLive(sp.id);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "drawer-item" + (sp.id === active.id ? " active" : "");
      btn.innerHTML = `
        <span class="di-num tabular">${String(sp.order).padStart(2, "0")}</span>
        <span class="di-main">
          <div class="di-name">${escapeHtml(sp.name_zh)}</div>
          <div class="di-sub">${escapeHtml(sp.warm_shelter.name)} · ${escapeHtml(sp.corridor_no)}</div>
        </span>
        <span class="di-right tabular">
          <div class="di-cm">${lv.snow_cm}cm</div>
          <div class="di-tier">${escapeHtml(lv.short)}</div>
        </span>
      `;
      btn.addEventListener("click", () => {
        state.zoomMode = "corridor";
        updateZoomButtons();
        selectSpotById(sp.id);
        closeDrawer();
      });
      els.drawerSpotList.appendChild(btn);
    }
  }

  /* ------------------ Theme Toggle ------------------ */
  function applyTheme(theme) {
    state.theme = theme === "hosho" ? "hosho" : "bluehour";
    document.documentElement.setAttribute("data-theme", state.theme);
    localStorage.setItem("yukiguni-theme", state.theme);
    els.themeToggleBtn.textContent = state.theme === "bluehour" ? "晴雪・奉書紙" : "暮色・藍調灯";
    renderMapNodes();
  }

  /* ------------------ Web Audio: Snow Step & Hearth ------------------ */
  function toggleSound() {
    state.soundOn = !state.soundOn;
    els.soundToggleBtn.setAttribute("aria-pressed", String(state.soundOn));
    els.soundBtnLabel.textContent = state.soundOn ? "雪踏・囲炉裏：鳴" : "雪踏・囲炉裏：静";

    if (state.soundOn) {
      if (!state.audioCtx) {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        state.audioCtx = new AudioCtx();
        // Gentle filtered brown-ish noise hearth bed
        const bufSize = state.audioCtx.sampleRate * 2;
        const buffer = state.audioCtx.createBuffer(1, bufSize, state.audioCtx.sampleRate);
        const data = buffer.getChannelData(0);
        let last = 0;
        for (let i = 0; i < bufSize; i++) {
          const white = Math.random() * 2 - 1;
          last = (last + 0.02 * white) / 1.02;
          data[i] = last * 1.4;
        }
        const noise = state.audioCtx.createBufferSource();
        noise.buffer = buffer;
        noise.loop = true;
        const filter = state.audioCtx.createBiquadFilter();
        filter.type = "lowpass";
        filter.frequency.value = 340;
        state.hearthGain = state.audioCtx.createGain();
        state.hearthGain.gain.value = 0.0;
        noise.connect(filter);
        filter.connect(state.hearthGain);
        state.hearthGain.connect(state.audioCtx.destination);
        noise.start();
      }
      if (state.audioCtx.state === "suspended") state.audioCtx.resume();
      state.hearthGain.gain.setTargetAtTime(0.06, state.audioCtx.currentTime, 0.25);
      playSnowStepTick();
    } else if (state.hearthGain && state.audioCtx) {
      state.hearthGain.gain.setTargetAtTime(0.0, state.audioCtx.currentTime, 0.18);
    }
  }

  function playSnowStepTick() {
    if (!state.soundOn || !state.audioCtx) return;
    const now = state.audioCtx.currentTime;
    const len = Math.floor(state.audioCtx.sampleRate * 0.065);
    const buf = state.audioCtx.createBuffer(1, len, state.audioCtx.sampleRate);
    const out = buf.getChannelData(0);
    for (let i = 0; i < len; i++) {
      const env = Math.sin((i / len) * Math.PI);
      out[i] = (Math.random() * 2 - 1) * env * 0.35;
    }
    const src = state.audioCtx.createBufferSource();
    src.buffer = buf;
    const bp = state.audioCtx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 1850 + Math.random() * 400;
    bp.Q.value = 1.2;
    const gain = state.audioCtx.createGain();
    gain.gain.value = 0.09;
    src.connect(bp);
    bp.connect(gain);
    gain.connect(state.audioCtx.destination);
    src.start(now);
  }

  /* ------------------ Single-rAF Loop: Snow Particles + SVG Fly-To ------------------ */
  function resizeCanvas() {
    const c = els.powderSnowCanvas;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    c.width = window.innerWidth * dpr;
    c.height = window.innerHeight * dpr;
    c.style.width = `${window.innerWidth}px`;
    c.style.height = `${window.innerHeight}px`;
    const ctx = c.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function seedFlakes() {
    state.flakes = [];
    for (let i = 0; i < 86; i++) {
      state.flakes.push({
        x: Math.random() * window.innerWidth,
        y: Math.random() * window.innerHeight,
        r: 0.9 + Math.random() * 1.9,
        vy: 0.32 + Math.random() * 0.58,
        phase: Math.random() * Math.PI * 2,
        alpha: 0.2 + Math.random() * 0.45,
      });
    }
  }

  function frameLoop() {
    // 1. Smooth SVG viewBox Fly-To interpolation
    let moved = false;
    for (let i = 0; i < 4; i++) {
      const diff = state.targetViewBox[i] - state.currentViewBox[i];
      if (Math.abs(diff) > 0.05) {
        state.currentViewBox[i] += diff * 0.14;
        moved = true;
      } else {
        state.currentViewBox[i] = state.targetViewBox[i];
      }
    }
    if (moved) applyViewBox(state.currentViewBox);

    // 2. Ambient powder snow canvas
    if (!REDUCED_MOTION) {
      const ctx = els.powderSnowCanvas.getContext("2d");
      const w = window.innerWidth;
      const h = window.innerHeight;
      ctx.clearRect(0, 0, w, h);
      const isHosho = state.theme === "hosho";
      const count = Math.round(state.snowDensityTarget);

      for (let i = 0; i < count; i++) {
        const f = state.flakes[i];
        f.phase += 0.012;
        f.y += f.vy;
        f.x += state.windTarget + Math.sin(f.phase) * 0.28;
        if (f.y > h + 6) {
          f.y = -6;
          f.x = Math.random() * w;
        }
        if (f.x > w + 6) f.x = -6;
        if (f.x < -6) f.x = w + 6;
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fillStyle = isHosho
          ? `rgba(43, 108, 176, ${(f.alpha * 0.34).toFixed(3)})`
          : `rgba(230, 240, 252, ${(f.alpha * 0.72).toFixed(3)})`;
        ctx.fill();
      }
    }

    window.requestAnimationFrame(frameLoop);
  }

  /* ------------------ Event Binding ------------------ */
  function bindEvents() {
    els.themeToggleBtn.addEventListener("click", () => applyTheme(state.theme === "bluehour" ? "hosho" : "bluehour"));
    els.soundToggleBtn.addEventListener("click", toggleSound);
    els.indexOpenBtn.addEventListener("click", openDrawer);
    els.indexCloseBtn.addEventListener("click", closeDrawer);
    els.drawerBackdrop.addEventListener("click", closeDrawer);

    els.brandHomeBtn.addEventListener("click", (e) => {
      e.preventDefault();
      state.zoomMode = "corridor";
      updateZoomButtons();
      selectSpot(0);
    });

    els.zoomCorridorBtn.addEventListener("click", () => {
      state.zoomMode = "corridor";
      updateZoomButtons();
      state.targetViewBox = getTargetViewBox(getActiveSpot().corridor_id);
      renderMapNodes();
    });
    els.zoomAllBtn.addEventListener("click", () => {
      state.zoomMode = "all";
      updateZoomButtons();
      state.targetViewBox = getTargetViewBox(getActiveSpot().corridor_id);
      renderMapNodes();
    });

    els.prevSpotBtn.addEventListener("click", () => selectSpot(state.activeIndex - 1));
    els.nextSpotBtn.addEventListener("click", () => selectSpot(state.activeIndex + 1));
    els.mPrevBtn.addEventListener("click", () => selectSpot(state.activeIndex - 1));
    els.mNextBtn.addEventListener("click", () => selectSpot(state.activeIndex + 1));

    const triggerPlanB = () => {
      const targetId = getActiveSpot()?.plan_b?.target_spot_id;
      if (targetId) {
        state.zoomMode = "corridor";
        updateZoomButtons();
        selectSpotById(targetId);
      }
    };
    els.planBBtn.addEventListener("click", triggerPlanB);
    els.mPlanBBtn.addEventListener("click", triggerPlanB);

    els.mobileMapToggle.addEventListener("click", () => {
      const open = els.mapCompassPanel.classList.toggle("mobile-open");
      els.mobileMapToggle.setAttribute("aria-expanded", String(open));
      els.mobileMapToggle.textContent = open ? "收起雪廊地図" : "展開雪廊地図・気象遥測";
    });

    els.drawerSearch.addEventListener("input", (e) => {
      state.filters.query = e.target.value;
      renderDrawerList();
    });
    els.fltGoodSnow.addEventListener("change", (e) => {
      state.filters.goodSnowOnly = e.target.checked;
      renderDrawerList();
    });
    els.fltRailDirect.addEventListener("change", (e) => {
      state.filters.railDirectOnly = e.target.checked;
      renderDrawerList();
    });
    els.fltFlatCleared.addEventListener("change", (e) => {
      state.filters.flatClearedOnly = e.target.checked;
      renderDrawerList();
    });
    els.fltShelterGroup.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        els.fltShelterGroup.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.filters.shelter = btn.getAttribute("data-shelter");
        renderDrawerList();
      });
    });

    window.addEventListener("keydown", (e) => {
      if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") {
        if (e.key === "Escape") closeDrawer();
        return;
      }
      if (e.key === "Escape") closeDrawer();
      if (e.key === "ArrowLeft") selectSpot(state.activeIndex - 1);
      if (e.key === "ArrowRight") selectSpot(state.activeIndex + 1);
    });

    window.addEventListener("resize", resizeCanvas);
  }

  /* ------------------ Bootstrap ------------------ */
  async function init() {
    cacheElements();
    applyTheme(state.theme);
    bindEvents();
    resizeCanvas();
    seedFlakes();

    const [spotsRes, mapRes, liveRes] = await Promise.all([
      fetch("./data/spots.json"),
      fetch("./data/japan-map.json"),
      fetch("./data/live-snow.json"),
    ]);

    const spotsJson = await spotsRes.json();
    state.spots = spotsJson.spots || [];
    state.mapData = await mapRes.json();
    state.liveData = await liveRes.json();

    const obsLabel = state.liveData?.observed_at_jst || "気象庁 AMeDAS";
    els.syncTicker.textContent = `AMeDAS ${obsLabel}`;

    const hashId = window.location.hash.replace("#", "").trim();
    const initialIdx = state.spots.findIndex((s) => s.id === hashId);
    state.activeIndex = initialIdx >= 0 ? initialIdx : 0;

    buildStaticMap();
    renderActiveSpot(false);
    window.requestAnimationFrame(frameLoop);
  }

  document.addEventListener("DOMContentLoaded", () => {
    init().catch((err) => {
      console.error("[yukiguni-atlas] boot error:", err);
      if (els.syncTicker) els.syncTicker.textContent = "数据加载失败";
    });
  });
})();
