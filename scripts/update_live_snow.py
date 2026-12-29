#!/usr/bin/env python3
"""
YUKIGUNI ATLAS — JMA AMeDAS 5-Tier Snow Condition Patrol Engine (stdlib only).
1. Fetches live JMA AMeDAS latest timestamp & station observations (snow, snow24h, snow6h, temp, wind).
   Automatically falls back 1 hour if top-of-hour snow ingestion is incomplete (< 200 stations).
2. Fetches JMA Kyoto (260000) & Shiga (250000) forecasts to detect overnight '明朝・雪化粧予報'.
3. Applies optional manual overrides from data/overrides.json (never committed publicly if sensitive).
4. Computes the 5-Tier Snow Condition for all 36 spots and writes data/live-snow.json with smart-diff guard.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import pathlib
import urllib.request
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPOTS_PATH = ROOT / "data" / "spots.json"
LIVE_PATH = ROOT / "data" / "live-snow.json"
OVERRIDES_PATH = ROOT / "data" / "overrides.json"

JST = ZoneInfo("Asia/Tokyo")
UA = "YukiguniAtlasBot/1.0"

AMEDAS_LATEST_URL = "https://www.jma.go.jp/bosai/amedas/data/latest_time.txt"
AMEDAS_TABLE_URL = "https://www.jma.go.jp/bosai/amedas/const/amedastable.json"
AMEDAS_MAP_TPL = "https://www.jma.go.jp/bosai/amedas/data/map/{ts}.json"
FORECAST_KYOTO_URL = "https://www.jma.go.jp/bosai/forecast/data/forecast/260000.json"
FORECAST_SHIGA_URL = "https://www.jma.go.jp/bosai/forecast/data/forecast/250000.json"

TIER_META = {
    "fresh_peak": {
        "label": "新雪・掛枝見頃",
        "short": "新雪見頃",
        "advice": "底雪丰厚且近 24h 有蓬松新雪补给，树梢屋檐挂雪饱满，正值颜值巅峰。",
    },
    "clear_silver": {
        "label": "晴雪・銀世界",
        "short": "晴雪銀界",
        "advice": "积雪稳固且风浪平稳，铁道准点率高，极适合临木窗静看晴雪。",
    },
    "morning_frost": {
        "label": "明朝・雪化粧予報",
        "short": "明朝雪化粧",
        "advice": "古都淡雪限时机会：今夜低温可能伴随降雪，建议次日 07:00–09:30 融化前抵达。",
    },
    "thin_thaw": {
        "label": "淡雪・残雪注意",
        "short": "淡雪残雪",
        "advice": "当前无积雪或处于融雪泥泞期，建议一键切换右下「穿隧追雪 B 计划」。",
    },
    "blizzard_alert": {
        "label": "吹雪・鉄道運休警戒",
        "short": "吹雪警戒",
        "advice": "检测到强风或短时急降雪，山区巴士及沿海支线或有延误，推荐切至同圈市内消雪平路点。",
    },
}


def fetch_text(url: str, timeout: int = 18) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def fetch_json(url: str, timeout: int = 18):
    return json.loads(fetch_text(url, timeout=timeout))


def parse_val(obs_dict: dict | None, key: str):
    if not obs_dict or key not in obs_dict:
        return None
    raw = obs_dict[key]
    if isinstance(raw, list) and raw:
        return raw[0]
    return None


def st_latlng(info: dict) -> tuple[float, float]:
    return (info["lat"][0] + info["lat"][1] / 60.0, info["lon"][0] + info["lon"][1] / 60.0)


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def load_amedas_obs() -> tuple[str, dict, dict]:
    table = fetch_json(AMEDAS_TABLE_URL)
    latest_iso = fetch_text(AMEDAS_LATEST_URL).strip()
    latest_dt = dt.datetime.fromisoformat(latest_iso)
    # Try top of latest hour, fall back 1 hour earlier if snow telemetry is sparse
    base_hour = latest_dt.replace(minute=0, second=0, microsecond=0)
    chosen_obs = {}
    chosen_ts = ""
    for offset_h in (0, 1, 2):
        cand = base_hour - dt.timedelta(hours=offset_h)
        ts = cand.strftime("%Y%m%d%H%M%S")
        try:
            obs = fetch_json(AMEDAS_MAP_TPL.format(ts=ts))
            snow_count = sum(1 for v in obs.values() if parse_val(v, "snow") is not None)
            if snow_count >= 180 or offset_h == 2:
                chosen_obs = obs
                chosen_ts = cand.astimezone(JST).strftime("%Y-%m-%d %H:%M JST")
                break
        except Exception:
            continue
    return chosen_ts, table, chosen_obs


def check_kansai_morning_snow(url: str) -> dict:
    res = {"snow_chance": False, "min_temp_c": None, "max_pop": 0, "summary": ""}
    try:
        data = fetch_json(url)
        ts_list = data[0].get("timeSeries", [])
        if len(ts_list) >= 1:
            areas = ts_list[0].get("areas", [])
            if areas:
                weathers = areas[0].get("weathers", [])[:2]
                joined = " / ".join(w.replace("　", " ").strip() for w in weathers if w)
                res["summary"] = joined
                if "雪" in joined:
                    res["snow_chance"] = True
        if len(ts_list) >= 2:
            areas = ts_list[1].get("areas", [])
            if areas:
                pops = [int(p) for p in areas[0].get("pops", [])[:6] if str(p).isdigit()]
                if pops:
                    res["max_pop"] = max(pops)
        if len(ts_list) >= 3:
            areas = ts_list[2].get("areas", [])
            if areas:
                temps = [float(t) for t in areas[0].get("temps", [])[:4] if str(t).replace("-", "").replace(".", "").isdigit()]
                if temps:
                    res["min_temp_c"] = min(temps)
        if res["min_temp_c"] is not None and res["min_temp_c"] <= 2.0 and res["max_pop"] >= 55:
            res["snow_chance"] = True
    except Exception:
        pass
    return res


def classify_tier(
    corridor_id: str,
    snow_cm: int,
    snow24h_cm: int,
    snow6h_cm: int,
    temp_c: float | None,
    wind_ms: float | None,
    morning_snow_chance: bool,
) -> str:
    w = wind_ms if wind_ms is not None else 0.0
    t = temp_c if temp_c is not None else 0.0

    if snow6h_cm >= 25 or w >= 12.0:
        return "blizzard_alert"
    if (corridor_id == "kansai" and snow_cm >= 3 and snow24h_cm >= 3) or (
        corridor_id != "kansai" and snow_cm >= 20 and snow24h_cm >= 8
    ):
        return "fresh_peak"
    if (corridor_id == "kansai" and snow_cm >= 4) or (
        corridor_id != "kansai" and snow_cm >= 20
    ) or (snow_cm >= 6 and t <= 2.5):
        return "clear_silver"
    if corridor_id == "kansai" and snow_cm < 3 and morning_snow_chance:
        return "morning_frost"
    return "thin_thaw"


def nearest_snow_fallback(lat: float, lng: float, table: dict, obs: dict) -> tuple[str | None, dict | None]:
    best = None
    for sid, info in table.items():
        st_obs = obs.get(sid)
        if not st_obs or parse_val(st_obs, "snow") is None:
            continue
        sla, sln = st_latlng(info)
        d = haversine(lat, lng, sla, sln)
        if best is None or d < best[0]:
            best = (d, sid, st_obs)
    if best:
        return best[1], best[2]
    return None, None


def main() -> None:
    now_jst = dt.datetime.now(JST)
    today_str = now_jst.date().isoformat()
    spots_db = json.loads(SPOTS_PATH.read_text(encoding="utf-8"))
    spots = spots_db["spots"]

    overrides: dict[str, str] = {}
    if OVERRIDES_PATH.exists():
        try:
            loaded = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                overrides = {str(k): str(v) for k, v in loaded.items() if v in TIER_META}
        except Exception:
            pass

    obs_time_jst, table, obs = load_amedas_obs()
    kyoto_fc = check_kansai_morning_snow(FORECAST_KYOTO_URL)
    shiga_fc = check_kansai_morning_snow(FORECAST_SHIGA_URL)

    out_spots: dict[str, dict] = {}
    counts = {k: 0 for k in TIER_META}
    corridor_good: dict[str, int] = {}

    for sp in spots:
        sid = sp["id"]
        cid = sp["corridor_id"]
        snow_sid = sp["amedas_snow_id"]
        wx_sid = sp["amedas_weather_id"]
        snow_obs = obs.get(snow_sid)
        wx_obs = obs.get(wx_sid)

        used_sid = snow_sid
        if parse_val(snow_obs, "snow") is None:
            fb_sid, fb_obs = nearest_snow_fallback(sp["coords"]["lat"], sp["coords"]["lng"], table, obs)
            if fb_obs is not None:
                snow_obs = fb_obs
                used_sid = fb_sid or snow_sid

        snow_cm = int(round(parse_val(snow_obs, "snow") or 0))
        snow24h_cm = int(round(parse_val(snow_obs, "snow24h") or 0))
        snow6h_cm = int(round(parse_val(snow_obs, "snow6h") or 0))

        temp_val = parse_val(snow_obs, "temp")
        if temp_val is None:
            temp_val = parse_val(wx_obs, "temp")
        temp_c = round(float(temp_val), 1) if temp_val is not None else None

        wind_val = parse_val(snow_obs, "wind")
        if wind_val is None:
            wind_val = parse_val(wx_obs, "wind")
        wind_ms = round(float(wind_val), 1) if wind_val is not None else None

        fc = shiga_fc if sp["order"] in (1, 2) else kyoto_fc
        morning_chance = bool(fc.get("snow_chance"))

        if sid in overrides:
            code = overrides[sid]
            source = "manual_override"
        else:
            code = classify_tier(cid, snow_cm, snow24h_cm, snow6h_cm, temp_c, wind_ms, morning_chance)
            source = "jma_amedas"

        counts[code] += 1
        if code in ("fresh_peak", "clear_silver", "morning_frost"):
            corridor_good[cid] = corridor_good.get(cid, 0) + 1
        else:
            corridor_good.setdefault(cid, 0)

        meta = TIER_META[code]
        st_name = table.get(used_sid, {}).get("kjName", sp["amedas_label"])
        out_spots[sid] = {
            "code": code,
            "label": meta["label"],
            "short": meta["short"],
            "advice": meta["advice"],
            "snow_cm": snow_cm,
            "snow24h_cm": snow24h_cm,
            "snow6h_cm": snow6h_cm,
            "temp_c": temp_c,
            "wind_ms": wind_ms,
            "station_id": used_sid,
            "station_name": st_name,
            "source": source,
        }

    # Smart-diff guard: avoid noisy commits when date unchanged and snow shifts < 2 cm
    if LIVE_PATH.exists():
        try:
            prev = json.loads(LIVE_PATH.read_text(encoding="utf-8"))
            if prev.get("updated_date_jst") == today_str:
                prev_spots = prev.get("spots", {})
                meaningful = False
                for sid, cur in out_spots.items():
                    old = prev_spots.get(sid)
                    if not old:
                        meaningful = True
                        break
                    if (
                        old.get("code") != cur["code"]
                        or abs(int(old.get("snow_cm", 0)) - cur["snow_cm"]) >= 2
                        or abs(int(old.get("snow24h_cm", 0)) - cur["snow24h_cm"]) >= 2
                    ):
                        meaningful = True
                        break
                if not meaningful and len(prev_spots) == len(out_spots):
                    print(f"[yukiguni-sync] {today_str} JST | no meaningful delta (<2cm, same tiers) -> kept previous live-snow.json")
                    return
        except Exception:
            pass

    payload = {
        "updated_date_jst": today_str,
        "observed_at_jst": obs_time_jst or now_jst.strftime("%Y-%m-%d %H:%M JST"),
        "synced_at_jst": now_jst.strftime("%Y-%m-%d %H:%M JST"),
        "source": "JMA AMeDAS + JMA Prefecture Forecast",
        "kansai_forecast": {
            "kyoto": kyoto_fc,
            "shiga": shiga_fc,
        },
        "summary_counts": counts,
        "corridor_good_counts": corridor_good,
        "spots": out_spots,
    }
    LIVE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[yukiguni-sync] {today_str} JST | obs={obs_time_jst} | "
        f"spots={len(out_spots)} | counts={counts} | kyoto_snow={kyoto_fc['snow_chance']} shiga_snow={shiga_fc['snow_chance']}"
    )


if __name__ == "__main__":
    main()
