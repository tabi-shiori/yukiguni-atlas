#!/usr/bin/env python3
"""
Fetch real winter snow photographs from Wikimedia Commons for Yukiguni Atlas 36 spots,
crop/resize to 1280x800 (16:10, JPEG quality 83), update image_credit in data/spots.json,
and generate a 6x6 labeled thumbnail contact sheet for visual verification.
"""

from __future__ import annotations

import html
import io
import json
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPOTS_PATH = ROOT / "data" / "spots.json"
OUT_DIR = ROOT / "assets" / "spots"
CONTACT_PATH = pathlib.Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/5607d9f6-8c33-4862-b981-58bfbebb5fa0/scratch/contact_sheet.jpg"
)
UA = "YukiguniAtlasBot/1.0 (https://github.com/tabi-shiori/yukiguni-atlas)"

QUERIES: dict[str, list[str]] = {
    "yukiguni-01": ["Lake Yogo snow winter", "余呉湖 雪", "余呉湖 冬"],
    "yukiguni-02": ["Metasequoia Avenue Makino snow", "メタセコイア並木 雪", "マキノ メタセコイア 冬"],
    "yukiguni-03": ["Hosen-in snow Kyoto", "宝泉院 雪", "大原 宝泉院 冬"],
    "yukiguni-04": ["Ryoan-ji snow Kyoto", "龍安寺 雪", "龍安寺 石庭 雪"],
    "yukiguni-05": ["Shisen-do snow Kyoto", "詩仙堂 雪", "詩仙堂 冬"],
    "yukiguni-06": ["Miyama Kayabuki no Sato snow", "美山 かやぶきの里 雪", "美山かやぶきの里 冬"],
    "yukiguni-07": ["Echigo-Yuzawa winter snow", "越後湯沢 雪", "越後湯沢駅 冬"],
    "yukiguni-08": ["Matsudai snow Tokamachi", "まつだい 棚田 雪", "越後妻有 棚田 冬"],
    "yukiguni-09": ["Obuse Nagano winter snow", "小布施 雪", "小布施 冬"],
    "yukiguni-10": ["Iiyama kamakura snow", "飯山 かまくらの里", "飯山 千曲川 雪"],
    "yukiguni-11": ["Daio Wasabi Farm winter snow", "大王わさび農場 雪", "安曇野 水車 冬"],
    "yukiguni-12": ["Matsumoto Castle snow winter", "松本城 雪", "Matsumoto Castle winter"],
    "yukiguni-13": ["Karuizawa winter snow stream", "軽井沢 雪", "湯川 軽井沢 冬"],
    "yukiguni-14": ["Nagamachi Kanazawa snow", "長町武家屋敷 雪", "金沢 長町 冬"],
    "yukiguni-15": ["D.T. Suzuki Museum snow Kanazawa", "鈴木大拙館 雪", "鈴木大拙館 冬"],
    "yukiguni-16": ["Amaharashi Coast Tateyama winter snow", "雨晴海岸 立山 雪", "雨晴海岸 冬"],
    "yukiguni-17": ["Shogawa Gorge winter snow", "庄川峡 雪", "庄川峡遊覧船 冬"],
    "yukiguni-18": ["Gokayama Ainokura snow winter", "五箇山 相倉 雪", "菅沼合掌造り集落 雪"],
    "yukiguni-19": ["Hida-Furukawa Setogawa snow winter", "飛騨古川 瀬戸川 雪", "飛騨古川 白壁土蔵街 冬"],
    "yukiguni-20": ["Shinhotaka Ropeway winter snow", "新穂高ロープウェイ 雪", "西穂高口 冬"],
    "yukiguni-21": ["Okuhida Hirayu onsen snow", "平湯温泉 雪", "福地温泉 雪"],
    "yukiguni-22": ["Yunokami Onsen Station snow", "湯野上温泉駅 雪", "只見線 雪"],
    "yukiguni-23": ["Zao snow monsters juhyo", "蔵王 樹氷", "Zao juhyo winter"],
    "yukiguni-24": ["Osawa Onsen Hanamaki snow", "大沢温泉 雪", "大沢温泉 冬"],
    "yukiguni-25": ["Nyuto Onsen Tsurunoyu snow", "鶴の湯温泉 雪", "乳頭温泉郷 雪"],
    "yukiguni-26": ["Kakunodate samurai district snow", "角館 武家屋敷 雪", "桧木内川 雪"],
    "yukiguni-27": ["Oirase Gorge winter snow ice", "奥入瀬渓流 冬", "奥入瀬渓流 氷瀑"],
    "yukiguni-28": ["Tsugaru Railway stove train snow", "津軽鉄道 ストーブ列車", "芦野公園駅 雪"],
    "yukiguni-29": ["Gono Line Resort Shirakami winter snow", "五能線 雪", "千畳敷 青森 冬"],
    "yukiguni-30": ["Asari Station Otaru winter snow", "朝里駅 雪", "銭函 海岸 雪"],
    "yukiguni-31": ["Nakajima Park Hoheikan snow Sapporo", "中島公園 豊平館 雪", "豊平館 冬"],
    "yukiguni-32": ["Jozankei Onsen snow winter", "定山渓 雪", "定山渓温泉 冬"],
    "yukiguni-33": ["Higashikawa Daisetsuzan snow Hokkaido", "東川町 雪", "旭岳 東川 冬"],
    "yukiguni-34": ["Lake Shikotsu winter snow", "支笏湖 冬", "支笏湖 雪"],
    "yukiguni-35": ["Lake Kussharo Sunayu swans winter", "屈斜路湖 砂湯 白鳥", "屈斜路湖 冬"],
    "yukiguni-36": ["Kitahama Station drift ice Abashiri", "北浜駅 流氷", "網走 北浜駅 冬"],
}

BAD_TITLE_RE = re.compile(
    r"(map|logo|icon|diagram|plan|chart|flag|stamp|sign|poster|leaflet|timetable|menu|pdf|svg|"
    r"portrait|person|autumn|momiji|koyo|sakura|cherry|blossom|summer|green|lavender|sunflower|"
    r"紅葉|桜|新緑|夏|秋|地図|案内図|時刻表)",
    re.I,
)
GOOD_TITLE_RE = re.compile(r"(snow|winter|ice|juhyo|drift|frost|雪|冬|氷|樹氷|流氷|白鳥|かまくら|ストーブ列車)", re.I)


def strip_html(text: str) -> str:
    clean = re.sub(r"<[^>]+>", "", text or "")
    return html.unescape(clean).strip()


def api_search(query: str) -> list[dict]:
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"{query} filetype:bitmap",
            "gsrnamespace": "6",
            "gsrlimit": "12",
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": "1280",
            "format": "json",
        }
    )
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    pages = list(data.get("query", {}).get("pages", {}).values())
    scored = []
    for p in pages:
        title = p.get("title", "")
        iis = p.get("imageinfo", [])
        if not iis:
            continue
        ii = iis[0]
        mime = ii.get("mime", "")
        if mime not in ("image/jpeg", "image/png"):
            continue
        w = ii.get("width", 0)
        h = ii.get("height", 0)
        if w < 700 or h < 450 or h > w * 1.15:
            continue
        meta = ii.get("extmetadata", {})
        desc = strip_html(meta.get("ImageDescription", {}).get("value", ""))
        cats = strip_html(meta.get("Categories", {}).get("value", ""))
        hay = f"{title} {desc} {cats}"
        if BAD_TITLE_RE.search(title):
            continue
        score = 0
        if GOOD_TITLE_RE.search(title):
            score += 6
        if GOOD_TITLE_RE.search(desc) or GOOD_TITLE_RE.search(cats):
            score += 3
        if w >= 1200 and w / max(h, 1) >= 1.25 and w / max(h, 1) <= 1.85:
            score += 2
        if re.search(r"(summer|autumn|foliage|sakura|cherry|maple|紅葉|桜)", desc, re.I):
            score -= 5
        if score < 3:
            continue
        img_url = ii.get("thumburl") or ii.get("url")
        author = strip_html(meta.get("Artist", {}).get("value", "")) or "Wikimedia Commons"
        author = author.split("\n")[0][:40]
        lic = strip_html(meta.get("LicenseShortName", {}).get("value", "")) or "CC"
        scored.append((score, w, img_url, title, f"{author} ({lic})"))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return scored


def crop_save(img_bytes: bytes, dest: pathlib.Path) -> None:
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    tw, th = 1280, 800
    target_ratio = tw / th
    w, h = im.size
    ratio = w / h
    if ratio > target_ratio:
        nw = int(h * target_ratio)
        left = (w - nw) // 2
        im = im.crop((left, 0, left + nw, h))
    else:
        nh = int(w / target_ratio)
        top = (h - nh) // 2
        im = im.crop((0, top, w, top + nh))
    im = im.resize((tw, th), Image.Resampling.LANCZOS)
    im.save(dest, format="JPEG", quality=83, optimize=True)


def build_contact_sheet(spots: list[dict]) -> None:
    CONTACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tw, th = 320, 200
    cols, rows = 6, 6
    canvas = Image.new("RGB", (cols * tw, rows * th), (14, 23, 38))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 16)
    except Exception:
        font = ImageFont.load_default()
    for i, sp in enumerate(spots[:36]):
        r, c = divmod(i, cols)
        p = OUT_DIR / f"{sp['id']}.jpg"
        if p.exists():
            tile = Image.open(p).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            canvas.paste(tile, (c * tw, r * th))
        draw.rectangle([c * tw, r * th, c * tw + 96, r * th + 24], fill=(14, 23, 38))
        draw.text((c * tw + 6, r * th + 3), f"#{sp['order']:02d}", fill=(232, 155, 72), font=font)
    canvas.save(CONTACT_PATH, format="JPEG", quality=88)
    print(f"[contact] saved {CONTACT_PATH}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    db = json.loads(SPOTS_PATH.read_text(encoding="utf-8"))
    spots = db["spots"]
    if "--contact-only" in sys.argv:
        build_contact_sheet(spots)
        return

    only_ids = set(a for a in sys.argv[1:] if a.startswith("yukiguni-"))
    missing = []
    for sp in spots:
        sid = sp["id"]
        if only_ids and sid not in only_ids:
            continue
        dest = OUT_DIR / f"{sid}.jpg"
        if dest.exists() and not only_ids and sp.get("image_credit"):
            continue
        found = False
        for q in QUERIES.get(sid, []):
            try:
                cands = api_search(q)
            except Exception as exc:
                print(f"  [err] {sid} query='{q}': {exc}")
                continue
            for score, w, url, title, credit in cands[:3]:
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA})
                    data = urllib.request.urlopen(req, timeout=20).read()
                    crop_save(data, dest)
                    sp["image_credit"] = credit
                    print(f"[ok] {sid} <- '{title}' ({credit}, score={score})")
                    found = True
                    break
                except Exception as exc:
                    print(f"  [dl-err] {sid} {url}: {exc}")
            if found:
                break
            time.sleep(0.15)
        if not found:
            missing.append(sid)
            print(f"[MISS] {sid} ({sp['name_zh']})")

    SPOTS_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    build_contact_sheet(spots)
    print(f"[summary] missing={len(missing)} {missing}")


if __name__ == "__main__":
    main()
