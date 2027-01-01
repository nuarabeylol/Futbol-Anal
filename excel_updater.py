import datetime
import json
import logging
import os
import re
import shutil
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import openpyxl

from config import Settings


LEAGUE_NAME_MAP = {
    17: "Premier League",
    8: "LaLiga",
    35: "Bundesliga",
    23: "Serie A",
    34: "Ligue 1",
    52: "Super Lig",
}


def slugify_team(name: str) -> str:
    text = (name or "").strip().replace("İ", "i").lower()
    replacements = {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u"}
    for k, v in replacements.items():
        text = text.replace(k, v)
    text = unicodedata.normalize("NFKD", text)
    text = re.sub(r"\s+", "-", text)
    return text.strip("-")


def fractional_to_decimal(fractional: Optional[str]) -> Optional[float]:
    if not fractional or "/" not in fractional:
        return None
    try:
        num_s, den_s = fractional.split("/", 1)
        num, den = float(num_s), float(den_s)
        if den == 0:
            return None
        return round(1.0 + num / den, 2)
    except ValueError:
        return None


def extract_odds_row(markets: List[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    out = {
        "ht_1": None, "ht_x": None,
        "ft_1": None, "ft_x": None, "ft_2": None,
        "btts_yes": None, "over_25": None,
    }
    for m in markets:
        m_name = str(m.get("marketName", "")).lower()
        c_group = str(m.get("choiceGroup", ""))
        choices = {str(c.get("name", "")).lower(): fractional_to_decimal(c.get("fractionalValue")) for c in m.get("choices", [])}
        if "1st half" in m_name or "half-time" in m_name:
            out["ht_1"] = choices.get("1", out["ht_1"])
            out["ht_x"] = choices.get("x", out["ht_x"])
        elif m_name == "full time":
            out["ft_1"] = choices.get("1", out["ft_1"])
            out["ft_x"] = choices.get("x", out["ft_x"])
            out["ft_2"] = choices.get("2", out["ft_2"])
        elif "both teams to score" in m_name:
            out["btts_yes"] = choices.get("yes", out["btts_yes"])
        elif m_name == "match goals" and c_group == "2.5":
            out["over_25"] = choices.get("over", out["over_25"])
    return out


def parse_event(event: Dict[str, Any], tz_name: str, allowed_ids: Tuple[int, ...]) -> Optional[Dict[str, Any]]:
    tournament = event.get("tournament", {})
    unique_t = tournament.get("uniqueTournament", {})
    t_id = unique_t.get("id")
    if allowed_ids and t_id not in allowed_ids:
        return None

    event_id = int(event["id"])
    ts = event.get("startTimestamp", 0)
    dt_local = datetime.datetime.fromtimestamp(ts, tz=ZoneInfo(tz_name))
    date_naive = datetime.datetime(dt_local.year, dt_local.month, dt_local.day)
    kickoff_str = dt_local.strftime("%H:%M")

    home_name = event.get("homeTeam", {}).get("name", "")
    away_name = event.get("awayTeam", {}).get("name", "")
    league_name = LEAGUE_NAME_MAP.get(t_id, unique_t.get("name") or tournament.get("name") or "League")

    status_info = event.get("status", {})
    status_type = status_info.get("type", "notstarted")
    status_desc = status_info.get("description", status_type)

    home_score = event.get("homeScore", {})
    away_score = event.get("awayScore", {})

    ht_h = home_score.get("period1")
    ht_a = away_score.get("period1")
    ft_h = home_score.get("current")
    ft_a = away_score.get("current")

    ht_str = f"{ht_h}-{ht_a}" if ht_h is not None and ht_a is not None else ""
    ht_goals = (ht_h + ht_a) if ht_h is not None and ht_a is not None else ""

    if status_type == "finished" and ft_h is not None and ft_a is not None:
        ft_str = f"{ft_h}-{ft_a}"
        if ft_h > ft_a:
            res = "1"
        elif ft_a > ft_h:
            res = "2"
        else:
            res = "X"
    elif status_type == "inprogress" and ft_h is not None and ft_a is not None:
        ft_str = f"{ft_h}-{ft_a}"
        res = "LIVE"
    else:
        ft_str = ""
        res = ""

    return {
        "event_id": event_id,
        "date": date_naive,
        "date_str": dt_local.strftime("%Y-%m-%d"),
        "kickoff": kickoff_str,
        "league": league_name,
        "home": home_name,
        "away": away_name,
        "home_slug": slugify_team(home_name),
        "away_slug": slugify_team(away_name),
        "ht_str": ht_str,
        "ht_goals": ht_goals,
        "ft_str": ft_str,
        "result": res,
        "status_type": status_type,
        "status_desc": status_desc,
    }


def create_backup(settings: Settings, logger: logging.Logger) -> str:
    os.makedirs(settings.backup_dir, exist_ok=True)
    tz = ZoneInfo(settings.timezone)
    stamp = datetime.datetime.now(tz).strftime("%Y%m%d_%H%M%S")
    base = os.path.basename(settings.excel_path)
    name, ext = os.path.splitext(base)
    backup_path = os.path.join(settings.backup_dir, f"{name}_{stamp}{ext}")
    shutil.copy2(settings.excel_path, backup_path)

    # Prune old backups beyond max_backups
    backups = sorted(
        [os.path.join(settings.backup_dir, f) for f in os.listdir(settings.backup_dir) if f.endswith(ext)]
    )
    if len(backups) > settings.max_backups:
        for old in backups[: len(backups) - settings.max_backups]:
            try:
                os.remove(old)
            except OSError:
                pass
    logger.info("Backup created: %s", backup_path)
    return backup_path


def load_state(state_path: str) -> Dict[str, Any]:
    if os.path.exists(state_path):
        with open(state_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"event_row_map": {}, "last_run": None}


def save_state(state_path: str, state: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def update_workbook(
    settings: Settings,
    events: List[Dict[str, Any]],
    odds_by_event: Dict[int, List[Dict[str, Any]]],
    logger: logging.Logger,
) -> Dict[str, int]:
    wb = openpyxl.load_workbook(settings.excel_path)
    ws_m = wb["Matches"]

    # Ensure Event_ID header exists in column L (12) without touching A:K formulas/data
    if ws_m.cell(1, 12).value is None:
        ws_m.cell(1, 12, "Event_ID")

    state = load_state(settings.state_path)
    event_row_map: Dict[str, int] = state.get("event_row_map", {})

    # Index existing rows by Event_ID (col 12) and legacy composite key (Date|Home|Away)
    existing_by_id: Dict[int, int] = {}
    existing_by_key: Dict[str, int] = {}
    for r in range(2, ws_m.max_row + 1):
        eid = ws_m.cell(r, 12).value
        if eid is not None and str(eid).isdigit():
            existing_by_id[int(eid)] = r
        d_val = ws_m.cell(r, 1).value
        h_val = ws_m.cell(r, 3).value
        a_val = ws_m.cell(r, 4).value
        if d_val and h_val and a_val:
            d_str = d_val.strftime("%Y-%m-%d") if isinstance(d_val, datetime.datetime) else str(d_val)[:10]
            key = f"{d_str}|{str(h_val).strip().lower()}|{str(a_val).strip().lower()}"
            existing_by_key[key] = r

    added = 0
    updated_live = 0
    finished_saved = 0
    skipped_dup = 0

    # Insert new matches at row 2 (newest-first, matching existing Matches sheet order)
    # and shift existing K counter formulas safely only if inserting.
    new_events = []
    for ev in events:
        eid = ev["event_id"]
        key = f"{ev['date_str']}|{ev['home'].strip().lower()}|{ev['away'].strip().lower()}"

        # Never modify historical rows on or before cutoff unless currently LIVE/unfinished
        row_idx = existing_by_id.get(eid) or existing_by_key.get(key) or (int(event_row_map[str(eid)]) if str(eid) in event_row_map else None)
        if row_idx is not None and row_idx <= ws_m.max_row:
            prev_res = str(ws_m.cell(row_idx, 8).value or "")
            if ev["date_str"] <= settings.historical_cutoff_date and prev_res in ("1", "X", "2"):
                skipped_dup += 1
                continue
            if ev["status_type"] == "inprogress":
                ws_m.cell(row_idx, 5, ev["ht_str"] or ws_m.cell(row_idx, 5).value)
                ws_m.cell(row_idx, 6, ev["ht_goals"] if ev["ht_goals"] != "" else ws_m.cell(row_idx, 6).value)
                ws_m.cell(row_idx, 7, ev["ft_str"] or ws_m.cell(row_idx, 7).value)
                ws_m.cell(row_idx, 8, "LIVE")
                ws_m.cell(row_idx, 12, eid)
                updated_live += 1
            elif ev["status_type"] == "finished" and prev_res != ev["result"]:
                ws_m.cell(row_idx, 5, ev["ht_str"] or ws_m.cell(row_idx, 5).value)
                ws_m.cell(row_idx, 6, ev["ht_goals"] if ev["ht_goals"] != "" else ws_m.cell(row_idx, 6).value)
                ws_m.cell(row_idx, 7, ev["ft_str"] or ws_m.cell(row_idx, 7).value)
                ws_m.cell(row_idx, 8, ev["result"])
                ws_m.cell(row_idx, 12, eid)
                finished_saved += 1
            else:
                skipped_dup += 1
        else:
            new_events.append(ev)

    if new_events:
        # Append new events at bottom? No, keep existing row indices intact for 10-year formulas?
        # Wait: Search!A6:A505 uses INDEX(Matches!A$2:A$21084, MATCH(..., Matches!$K$2:$K$21084, 0)).
        # Appending at the end preserves all existing 21,083 row numbers and formula references without shifting.
        for ev in new_events:
            r = ws_m.max_row + 1
            ws_m.cell(r, 1, ev["date"])
            ws_m.cell(r, 2, ev["league"])
            ws_m.cell(r, 3, ev["home"])
            ws_m.cell(r, 4, ev["away"])
            ws_m.cell(r, 5, ev["ht_str"])
            ws_m.cell(r, 6, ev["ht_goals"])
            ws_m.cell(r, 7, ev["ft_str"])
            ws_m.cell(r, 8, ev["result"])
            ws_m.cell(r, 9, ev["home_slug"])
            ws_m.cell(r, 10, ev["away_slug"])
            ws_m.cell(r, 11, f"=N(K{r-1})+IF(AND(Search!$N$2&Search!$N$3<>"",OR(AND(ISNUMBER(SEARCH(Search!$N$2,I{r})),ISNUMBER(SEARCH(Search!$N$3,J{r}))),AND(ISNUMBER(SEARCH(Search!$N$3,I{r})),ISNUMBER(SEARCH(Search!$N$2,J{r}))))),1,0)")
            ws_m.cell(r, 12, ev["event_id"])
            event_row_map[str(ev["event_id"])] = r
            added += 1

    # Update Today Fixtures sheet (preserve formulas in probability columns G, I, K, M, O, Q, S)
    if "Today Fixtures" in wb.sheetnames:
        ws_tf = wb["Today Fixtures"]
        input_cols = [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 21]
        for r in range(5, 55):
            for c in input_cols:
                ws_tf.cell(r, c).value = None
        for idx, ev in enumerate(events[:50], start=5):
            odds = extract_odds_row(odds_by_event.get(ev["event_id"], []))
            ws_tf.cell(idx, 1, ev["date"])
            ws_tf.cell(idx, 2, ev["kickoff"])
            ws_tf.cell(idx, 3, ev["league"])
            ws_tf.cell(idx, 4, ev["home"])
            ws_tf.cell(idx, 5, ev["away"])
            ws_tf.cell(idx, 6, odds["ht_1"])
            ws_tf.cell(idx, 8, odds["ht_x"])
            ws_tf.cell(idx, 10, odds["ft_1"])
            ws_tf.cell(idx, 12, odds["ft_x"])
            ws_tf.cell(idx, 14, odds["ft_2"])
            ws_tf.cell(idx, 16, odds["btts_yes"])
            ws_tf.cell(idx, 18, odds["over_25"])
            ws_tf.cell(idx, 20, ev["event_id"])
            ws_tf.cell(idx, 21, ev["status_desc"])

    # Enable full workbook calculation on open so Excel recalculates all stats automatically
    wb.calculation.calcMode = "auto"
    wb.calculation.fullCalcOnLoad = True
    wb.save(settings.excel_path)

    state["event_row_map"] = event_row_map
    state["last_run"] = datetime.datetime.now(ZoneInfo(settings.timezone)).isoformat()
    save_state(settings.state_path, state)

    return {
        "added": added,
        "updated_live": updated_live,
        "finished_saved": finished_saved,
        "skipped_dup": skipped_dup,
    }
