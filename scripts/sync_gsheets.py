#!/usr/bin/env python3
"""
YUKIGUNI ATLAS — Private Cloud Google Sheets Bidirectional Sync Engine.
Reads YUKIGUNI_GSHEET_ID from environment or gitignored .env.local (never hardcoded).
1. If tab '全境36景总库' is empty, seeds all 36 spots (A1:O37), formats header & freezes pane.
2. Otherwise reads Column A (id) & Column O (live_override) -> writes data/overrides.json.
3. Runs scripts/update_live_snow.py so overrides take immediate effect in data/live-snow.json.
4. Writes refreshed snow depth & 5-tier status back to M2:N37 using narrowest range batch write.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPOTS_PATH = ROOT / "data" / "spots.json"
LIVE_PATH = ROOT / "data" / "live-snow.json"
OVERRIDES_PATH = ROOT / "data" / "overrides.json"
ENV_LOCAL = ROOT / ".env.local"
SHEET_TAB = "全境36景总库"

OVERRIDE_MAP = {
    "fresh_peak": "fresh_peak",
    "新雪": "fresh_peak",
    "見頃": "fresh_peak",
    "见顷": "fresh_peak",
    "clear_silver": "clear_silver",
    "晴雪": "clear_silver",
    "銀世界": "clear_silver",
    "银世界": "clear_silver",
    "morning_frost": "morning_frost",
    "明朝": "morning_frost",
    "雪化粧": "morning_frost",
    "thin_thaw": "thin_thaw",
    "淡雪": "thin_thaw",
    "残雪": "thin_thaw",
    "无雪": "thin_thaw",
    "blizzard_alert": "blizzard_alert",
    "吹雪": "blizzard_alert",
    "運休": "blizzard_alert",
    "停运": "blizzard_alert",
}


def load_sheet_id() -> str:
    sid = os.environ.get("YUKIGUNI_GSHEET_ID", "").strip()
    if sid:
        return sid
    if ENV_LOCAL.exists():
        for line in ENV_LOCAL.read_text(encoding="utf-8").splitlines():
            if line.startswith("YUKIGUNI_GSHEET_ID="):
                return line.split("=", 1)[1].strip()
    raise RuntimeError("Missing YUKIGUNI_GSHEET_ID in env or .env.local")


def run_gsheets(args: list[str]) -> str:
    proc = subprocess.run(["gsheets", *args], capture_output=True, text=True, check=True)
    return proc.stdout


def main() -> None:
    spreadsheet_id = load_sheet_id()
    spots_db = json.loads(SPOTS_PATH.read_text(encoding="utf-8"))
    spots = spots_db["spots"]

    raw = run_gsheets(["readonly", "read", spreadsheet_id, f"{SHEET_TAB}!A1:O40", "--json"])
    rows = json.loads(raw) if raw.strip() else []
    if not isinstance(rows, list):
        rows = []
    batch_file = ROOT / "data" / ".gsheets_batch_tmp.json"

    if len(rows) < 2:
        # First-time seed
        subprocess.run([sys.executable, str(ROOT / "scripts" / "update_live_snow.py")], check=True)
        live_db = json.loads(LIVE_PATH.read_text(encoding="utf-8"))
        live_spots = live_db.get("spots", {})

        header = [
            "id",
            "order",
            "corridor_no",
            "name_zh",
            "name_ja",
            "positioning",
            "replaces_hotspot",
            "transit_note",
            "footwear_note",
            "warm_shelter_name",
            "warm_shelter_category",
            "pitfall_warning",
            "今日積雪cm",
            "今日五階雪況",
            "live_override",
        ]
        data_rows = [header]
        for sp in spots:
            lv = live_spots.get(sp["id"], {})
            ws = sp["warm_shelter"]
            data_rows.append([
                sp["id"],
                str(sp["order"]),
                sp["corridor_no"],
                sp["name_zh"],
                sp["name_ja"],
                sp["positioning"],
                sp["replaces_hotspot"] or "",
                sp["transit_note"],
                sp["footwear_note"],
                ws["name"],
                ws["category"],
                ws["pitfall_warning"] or "",
                f"{lv.get('snow_cm', 0)}cm (+{lv.get('snow24h_cm', 0)}cm)",
                lv.get("label", "—"),
                "",
            ])

        batch_payload = [{"op": "write", "range": f"{SHEET_TAB}!A1:O{len(data_rows)}", "data": data_rows}]
        batch_file.write_text(json.dumps(batch_payload, ensure_ascii=False), encoding="utf-8")
        try:
            run_gsheets(["mutate", "batch", spreadsheet_id, "-f", str(batch_file)])
        finally:
            if batch_file.exists():
                batch_file.unlink()

        run_gsheets([
            "mutate", "format", spreadsheet_id,
            "--sheet-id", "0",
            "--start-row", "0", "--end-row", "1",
            "--start-col", "0", "--end-col", "15",
            "--bold", "--bg-color", "#0E1726", "--fg-color", "#EEF2F6", "--align", "CENTER", "--wrap",
        ])
        run_gsheets(["mutate", "freeze", spreadsheet_id, "--sheet-id", "0", "--rows", "1", "--cols", "1"])
        print(f"[gsheets-sync] Seeded {len(spots)} spots into {SHEET_TAB}!")
        return

    # Bidirectional sync on subsequent runs
    overrides: dict[str, str] = {}
    sheet_ids: list[str] = []
    for row in rows[1:]:
        if not row or not str(row[0]).strip():
            continue
        sid = str(row[0]).strip()
        sheet_ids.append(sid)
        ov_raw = str(row[14]).strip() if len(row) > 14 else ""
        if ov_raw:
            for k, code in OVERRIDE_MAP.items():
                if k in ov_raw.lower() or k in ov_raw:
                    overrides[sid] = code
                    break

    OVERRIDES_PATH.write_text(json.dumps(overrides, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "update_live_snow.py")], check=True)
    live_db = json.loads(LIVE_PATH.read_text(encoding="utf-8"))
    live_spots = live_db.get("spots", {})

    update_rows = []
    for sid in sheet_ids:
        lv = live_spots.get(sid, {})
        update_rows.append([
            f"{lv.get('snow_cm', 0)}cm (+{lv.get('snow24h_cm', 0)}cm)",
            lv.get("label", "—"),
        ])

    if update_rows:
        batch_payload = [{"op": "write", "range": f"{SHEET_TAB}!M2:N{1 + len(update_rows)}", "data": update_rows}]
        batch_file.write_text(json.dumps(batch_payload, ensure_ascii=False), encoding="utf-8")
        try:
            run_gsheets(["mutate", "batch", spreadsheet_id, "-f", str(batch_file)])
        finally:
            if batch_file.exists():
                batch_file.unlink()
    print(f"[gsheets-sync] Synced {len(update_rows)} rows, overrides={len(overrides)}.")


if __name__ == "__main__":
    main()
