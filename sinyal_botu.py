#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Canlı Sinyal Botu v4.5.0 - Piyasa Öncesi Kırılım, Kart/Gerilim Radarı,
1.70+ Oran Disiplini, Yenilenmiş Basketbol Penceresi & Neon PNG Kart
"""
import csv
import io
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except Exception:
    Image = ImageDraw = ImageFont = None
    HAS_PIL = False

# ------------------------------------------------------------------
# AYARLAR
# ------------------------------------------------------------------
BASE = Path(__file__).resolve().parent
STATE_PATH = BASE / "state.json"
MOMENTUM_PATH = BASE / "momentum.json"
HISTORY_CSV_PATH = BASE / "signal_history.csv"

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
LIVE_ODDS_URL = os.getenv("LIVE_ODDS_URL", "").strip()
ODDS_API_KEY = os.getenv("ODDS_API_KEY", "").strip()
ODDS_API_URL = os.getenv("ODDS_API_URL", "").strip()
ODDS_API_SPORT = (os.getenv("ODDS_API_SPORT", "soccer,basketball") or "soccer,basketball").strip()
ODDS_API_REGIONS = (os.getenv("ODDS_API_REGIONS", "eu,uk") or "eu,uk").strip()
RADAR_MODE = (os.getenv("RADAR_MODE", "breakout_cards_tempo") or "breakout_cards_tempo").strip().lower()


def env_num(name, default, cast=float):
    try:
        return cast(os.getenv(name, "").strip() or default)
    except ValueError:
        return cast(default)


def env_float_or_none(v):
    try:
        if v is None or str(v).strip() == "":
            return None
        val = float(str(v).replace(",", ".").strip())
        return val if val > 1.0 else None
    except (ValueError, TypeError):
        return None


def clamp(val, lo, hi):
    return max(lo, min(hi, val))


MODE = (os.getenv("BOT_MODE", "live") or "live").strip().lower()
BANKROLL = env_num("BANKROLL_TL", 2000)
STAKE_PCT = env_num("STAKE_PCT", 1.0)
VIP_ONLY = os.getenv("VIP_ONLY", "0") == "1"
ENABLE_BASKETBALL = os.getenv("ENABLE_BASKETBALL", "1") == "1"
ENABLE_FOOTBALL = os.getenv("ENABLE_FOOTBALL", "1") == "1"
ENABLE_STAT_FILTER = os.getenv("ENABLE_STAT_FILTER", "1") == "1"
REQUIRE_STAT_FOR_00 = os.getenv("REQUIRE_STAT_FOR_00", "1") == "1"
ENABLE_PNG_CARD = os.getenv("ENABLE_PNG_CARD", "1") == "1"
ALLOW_FALLBACK_WITHOUT_LIVE_ODDS = os.getenv("ALLOW_FALLBACK_WITHOUT_LIVE_ODDS", "1") == "1"
MIN_TARGET_ODDS = env_num("MIN_TARGET_ODDS", 1.70, float)
MIN_EV_PCT = env_num("MIN_EV_PCT", 2.0, float)
SURPRISE_MIN_ODDS = env_num("SURPRISE_MIN_ODDS", 2.00, float)
SURPRISE_MAX_ODDS = env_num("SURPRISE_MAX_ODDS", 2.80, float)
MIN_TOTAL_XG = env_num("MIN_TOTAL_XG", 0.50, float)

MIN_OPEN_MATCH_XG = env_num("MIN_OPEN_MATCH_XG", 0.85, float)
MIN_OPEN_MATCH_ACTIVITY = env_num("MIN_OPEN_MATCH_ACTIVITY", 9, int)
MAX_GOAL_DIFF_FOR_MOMENTUM = env_num("MAX_GOAL_DIFF_FOR_MOMENTUM", 2, int)
MIN_IY1_00_XG = env_num("MIN_IY1_00_XG", 0.48, float)
MIN_IY1_00_SOT = env_num("MIN_IY1_00_SOT", 2, int)
MIN_IY1_00_ACTIVITY = env_num("MIN_IY1_00_ACTIVITY", 8, int)
MIN_SURPRISE_XG = env_num("MIN_SURPRISE_XG", 0.65, float)
MIN_SURPRISE_SOT = env_num("MIN_SURPRISE_SOT", 2, int)
MIN_SURPRISE_ACTIVITY = env_num("MIN_SURPRISE_ACTIVITY", 8, int)
MIN_IY2_SOT = env_num("MIN_IY2_SOT", 3, int)
MIN_IY2_ACTIVITY = env_num("MIN_IY2_ACTIVITY", 9, int)
MIN_KG_ACTIVITY = env_num("MIN_KG_ACTIVITY", 7, int)
MIN_KG_TRAILING_SHOTS = env_num("MIN_KG_TRAILING_SHOTS", 3, int)
MIN_KG_TRAILING_SOT = env_num("MIN_KG_TRAILING_SOT", 2, int)

# Zayıf halkalar kapalı; seçili futbol kırılım + kart/baskı ve yenilenmiş basketbol penceresi açık
DEFAULT_DISABLED = {
    "FB_COK_GOLLU_ERKEN",
    "FB_SURPRIZ_200_PLUS",
    "FB_IY2_00",
    "FB_TEK_FARK_70",
    "FB_GERIDEN_FARK2",
    "OZEL_FB_BASKI_SIKISMA",
    "BB_Q4_FARK_ALT",
    "OZEL_BB_BENCH_COKUS",
    "BB_TEMPO_DUSUSU_ALT",
    "BB_Q4_YAKIN_UST",
}
ENV_DISABLED = {x.strip().upper() for x in os.getenv("DISABLE_STRATEGIES", "").split(",") if x.strip()}
DISABLED = DEFAULT_DISABLED | ENV_DISABLED

MAX_LIVE_PER_MATCH = env_num("MAX_LIVE_PER_MATCH", 1, int)
SEND_RESULTS = (os.getenv("SEND_RESULTS", "on") or "on").strip().lower()
HIDE_DISABLED_IN_SUMMARY = os.getenv("HIDE_DISABLED_IN_SUMMARY", "1") == "1"
MIN_STAKE_TL = env_num("MIN_STAKE_TL", 50, int)

CLOSED_MARKET_TOKENS = {"CLOSED", "SUSPENDED", "LOCKED", "PASSIVE", "INACTIVE", "KAPALI", "FALSE", "0"}

default_football_keywords = (
    "super lig,süper lig,premier league,la liga,serie a,bundesliga,ligue 1,"
    "champions league,europa league,conference league,eredivisie,liga portugal,"
    "super league greece,pro league"
)
ALLOWED_FOOTBALL_KEYWORDS = {
    x.strip().lower()
    for x in os.getenv("ALLOWED_FOOTBALL_KEYWORDS", default_football_keywords).split(",")
    if x.strip()
}

default_blocked_football_keywords = (
    "ghana,nigeria,kenya,tanzania,uganda,zambia,ethiopia,rwanda,"
    "reserve,reserves,u19,u21,u23,youth,women,fem"
)
BLOCKED_FOOTBALL_KEYWORDS = {
    x.strip().lower()
    for x in os.getenv("BLOCKED_FOOTBALL_KEYWORDS", default_blocked_football_keywords).split(",")
    if x.strip()
}

default_basketball_keywords = (
    "euroleague,eurocup,champions league,nba,bsl,super lig,süper lig,"
    "acb,serie a,bundesliga,pro a,aba,vtb,tbl"
)
ALLOWED_BASKETBALL_KEYWORDS = {
    x.strip().lower()
    for x in os.getenv("ALLOWED_BASKETBALL_KEYWORDS", default_basketball_keywords).split(",")
    if x.strip()
}

BB_Q1_HIGH = env_num("BB_Q1_HIGH", 56, int)
BB_Q1_LOW = env_num("BB_Q1_LOW", 40, int)
BB_Q2_MAX_POINTS = env_num("BB_Q2_MAX_POINTS", 18, int)
BB_Q4_MAX_POINTS = env_num("BB_Q4_MAX_POINTS", 9, int)
BB_HT_HIGH = env_num("BB_HT_HIGH", 95, int)
BB_HT_LOW = env_num("BB_HT_LOW", 78, int)

FB_IY1_00_MIN = env_num("FB_IY1_00_MIN", 18, int)
FB_IY1_00_MAX = env_num("FB_IY1_00_MAX", 29, int)
FB_SURPRISE_IY1_MIN = env_num("FB_SURPRISE_IY1_MIN", 17, int)
FB_SURPRISE_IY1_MAX = env_num("FB_SURPRISE_IY1_MAX", 32, int)
FB_LATE_MIN = env_num("FB_LATE_MIN", 65, int)
FB_LATE_MAX = env_num("FB_LATE_MAX", 80, int)
FB_OPEN_MIN_GOALS = env_num("FB_OPEN_MIN_GOALS", 2, int)
FB_OPEN_MIN_MIN = env_num("FB_OPEN_MIN_MIN", 22, int)
FB_OPEN_MAX_MIN = env_num("FB_OPEN_MAX_MIN", 52, int)
FB_IY2_00_MIN = env_num("FB_IY2_00_MIN", 47, int)
FB_IY2_00_MAX = env_num("FB_IY2_00_MAX", 56, int)
FB_KG_MIN = env_num("FB_KG_MIN", 48, int)
FB_KG_MAX = env_num("FB_KG_MAX", 64, int)
FB_EARLY_HIGH_MIN_START = env_num("FB_EARLY_HIGH_MIN_START", 15, int)
FB_EARLY_HIGH_MIN_END = env_num("FB_EARLY_HIGH_MIN_END", 34, int)

MISSING_RUNS_TO_SETTLE = 3

URLS = {
    "basketball": "https://prod-public-api.livescore.com/v1/api/app/live/basketball/3?MD=1",
    "football": "https://prod-public-api.livescore.com/v1/api/app/live/soccer/1?MD=1",
}
FB_STATS_URL = "https://prod-public-api.livescore.com/v1/api/app/statistics/soccer/{eid}"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
]
FINAL_CODES = {"FT", "AET", "AP", "AOT", "ENDED", "FINISHED", "AFTER OT", "AFTER ET", "AFTER PEN"}


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def _atomic_write_json(target_path: Path, payload):
    tmp_path = target_path.with_name(f"{target_path.name}.{os.getpid()}.tmp")
    data_str = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp_path.write_text(data_str, encoding="utf-8")
    os.replace(tmp_path, target_path)


def load_state():
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            log(f"state.json okunamadı, yeni oluşturuluyor: {exc}")
    return {"signals": {}}


def save_state(state):
    _atomic_write_json(STATE_PATH, state)


def load_momentum_store():
    if MOMENTUM_PATH.exists():
        try:
            data = json.loads(MOMENTUM_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as exc:
            log(f"momentum.json okunamadı, yeni oluşturuluyor: {exc}")
    return {}


def save_momentum_store(store):
    _atomic_write_json(MOMENTUM_PATH, store)


def num(v):
    try:
        return int(str(v).strip())
    except (ValueError, TypeError):
        return None


def team_name(event, key):
    t = event.get(key)
    if isinstance(t, list) and t:
        t = t[0]
    if isinstance(t, dict):
        return str(t.get("Nm", "?")).strip()
    return "?"


def fetch(sport):
    for attempt in range(3):
        try:
            r = requests.get(
                URLS[sport],
                headers={
                    "User-Agent": random.choice(USER_AGENTS),
                    "Accept": "application/json, text/plain, */*",
                    "Referer": "https://www.livescore.com/",
                },
                timeout=12,
            )
            if r.status_code == 200:
                return r.json()
            log(f"{sport}: HTTP {r.status_code} (deneme {attempt + 1})")
        except Exception as exc:
            log(f"{sport}: istek hatası {exc} (deneme {attempt + 1})")
        time.sleep(2)
    return None


def fetch_fb_stats(eid):
    if not eid:
        return None
    url = FB_STATS_URL.format(eid=eid)
    try:
        r = requests.get(
            url,
            headers={
                "User-Agent": random.choice(USER_AGENTS),
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://www.livescore.com/",
            },
            timeout=10,
        )
        if r.status_code != 200:
            return None
        payload = r.json()
        stat_list = payload.get("Stat") if isinstance(payload, dict) else None
        if not isinstance(stat_list, list) or len(stat_list) < 2:
            return None

        t1 = stat_list[0] if isinstance(stat_list[0], dict) else {}
        t2 = stat_list[1] if isinstance(stat_list[1], dict) else {}

        xg1 = env_float_or_none(t1.get("Xg"))
        xg2 = env_float_or_none(t2.get("Xg"))
        total_xg = ((xg1 or 0.0) + (xg2 or 0.0)) if (xg1 is not None or xg2 is not None) else None

        sot1, sot2 = num(t1.get("Shon")) or 0, num(t2.get("Shon")) or 0
        shof1, shof2 = num(t1.get("Shof")) or 0, num(t2.get("Shof")) or 0
        shots1, shots2 = sot1 + shof1, sot2 + shof2
        cos1, cos2 = num(t1.get("Cos")) or 0, num(t2.get("Cos")) or 0
        ycs1, ycs2 = num(t1.get("Ycs")) or 0, num(t2.get("Ycs")) or 0
        rcs1, rcs2 = num(t1.get("Rcs")) or 0, num(t2.get("Rcs")) or 0
        pss1, pss2 = num(t1.get("Pss")), num(t2.get("Pss"))

        return {
            "xg_total": total_xg,
            "xg1": xg1,
            "xg2": xg2,
            "sot1": sot1,
            "sot2": sot2,
            "shots1": shots1,
            "shots2": shots2,
            "sot_total": sot1 + sot2,
            "shots_total": shots1 + shots2,
            "corners_total": cos1 + cos2,
            "yc_total": ycs1 + ycs2,
            "rc_total": rcs1 + rcs2,
            "pss1": pss1,
            "pss2": pss2,
        }
    except Exception:
        return None


def format_fb_stat_line(st):
    if not st:
        return None
    parts = []
    if st.get("xg_total") is not None:
        parts.append(f"xG {st['xg_total']:.2f}")
    parts.append(f"Isabetli Sut {st['sot_total']}/{st['shots_total']} ({st['sot1']}-{st['sot2']})")
    parts.append(f"Korner {st['corners_total']}")
    if st.get("rc_total", 0) > 0:
        parts.append(f"Kirmizi Kart {st['rc_total']}")
    elif st.get("yc_total", 0) > 0:
        parts.append(f"Sari Kart {st['yc_total']}")
    return " | ".join(parts)


def _normalize_line_key(label):
    s = str(label or "").strip().lower().replace(",", ".")
    s = s.replace("üst", "ust").replace("alt", "alt")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ust|alt)?", s)
    if not m:
        return s
    return f"{float(m.group(1)):.1f} {m.group(2) or 'ust'}"


def _parse_over_line_threshold(label):
    s = str(label or "").strip().lower().replace(",", ".")
    s = s.replace("üst", "ust").replace("alt", "alt")
    if "alt" in s:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:ust)?", s)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def _is_market_open_entry(entry):
    if not isinstance(entry, dict):
        return False
    if entry.get("is_closed") is True or entry.get("closed") is True:
        return False
    if entry.get("is_open") is False or entry.get("active") is False:
        return False
    st = str(entry.get("status") or entry.get("state") or entry.get("marketStatus") or "").strip().upper()
    return st not in CLOSED_MARKET_TOKENS


def _extract_entry_odds(entry):
    if not isinstance(entry, dict):
        return None
    for k in ("odds", "rate", "odd", "price", "value"):
        v = env_float_or_none(entry.get(k))
        if v is not None:
            return round(v, 2)
    return None


def _priority_lines_for_signal(p, sd):
    if p.get("sport") != "football":
        return [sd.get("pick", "Açık Sayı / Toplam Çizgi")]
    if sd.get("id") == "FB_KART_GERILIM_KIRILMA":
        return ["Kart Üst / Gerilim", "Sıradaki Gol"]
    tot = int(p.get("total", 0) or 0)
    # Kapalı 1.5 Üst yerine üst kademe (2.5/3.5) hatları da kontrol et
    return [f"{tot + 0.5:.1f} Üst", f"{tot + 1.5:.1f} Üst"]


def _has_odds_source_configured():
    return bool(LIVE_ODDS_URL or (ODDS_API_KEY and ODDS_API_URL))


def _odds_status_label(qm):
    rec_odds = env_float_or_none((qm or {}).get("recommended_odds"))
    if rec_odds is not None:
        return f"{rec_odds:.2f}"
    src = (qm or {}).get("odds_source") or ""
    if not _has_odds_source_configured() or src in ("no_odds_ref", "no_odds"):
        return "ORAN ALINAMADI"
    return "IŞIK KAPALI"


def _match_names_overlap(match_str, candidate_str):
    a = str(match_str or "").lower().strip()
    b = str(candidate_str or "").lower().strip()
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    parts_a = [x.strip() for x in re.split(r"\s*-\s*|\s+vs\s+", a) if len(x.strip()) >= 3]
    parts_b = [x.strip() for x in re.split(r"\s*-\s*|\s+vs\s+", b) if len(x.strip()) >= 3]
    if len(parts_a) >= 2 and len(parts_b) >= 2:
        return (parts_a[0] in b and parts_a[1] in b) or (parts_b[0] in a and parts_b[1] in a)
    return False


def _collect_from_json_rows(rows, p, sd):
    m_low = str(p.get("match", "")).lower().strip()
    m_id = str(p.get("match_id", "")).strip()
    e_id = str(p.get("eid", "")).strip()
    collected = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        r_mid = str(row.get("match_id") or row.get("eid") or row.get("id") or "").strip()
        r_match = str(
            row.get("match")
            or row.get("event")
            or (f"{row.get('home_team', '')} - {row.get('away_team', '')}" if row.get("home_team") else "")
            or ""
        ).lower().strip()
        if not ((r_mid and r_mid in {m_id, e_id}) or _match_names_overlap(m_low, r_match)):
            continue
        mkts = row.get("markets")
        if isinstance(mkts, dict):
            for m_name, m_info in mkts.items():
                if isinstance(m_info, dict):
                    collected[_normalize_line_key(m_name)] = {
                        "label": str(m_name).strip(),
                        "open": _is_market_open_entry(m_info),
                        "odds": _extract_entry_odds(m_info),
                    }
        elif isinstance(mkts, list):
            for m_info in mkts:
                if not isinstance(m_info, dict):
                    continue
                m_name = m_info.get("line") or m_info.get("market") or m_info.get("name")
                if m_name:
                    collected[_normalize_line_key(m_name)] = {
                        "label": str(m_name).strip(),
                        "open": _is_market_open_entry(m_info),
                        "odds": _extract_entry_odds(m_info),
                    }
    return collected


def fetch_live_api_markets(p, sd):
    if not (ODDS_API_KEY and ODDS_API_URL):
        return {}
    try:
        sport_slug = "basketball" if p.get("sport") == "basketball" else "soccer"
        params = {"regions": ODDS_API_REGIONS, "markets": "totals", "apiKey": ODDS_API_KEY}
        url = ODDS_API_URL.format(sport=sport_slug, eid=p.get("eid", ""))
        r = requests.get(url, params=params, headers={"x-apisports-key": ODDS_API_KEY}, timeout=10)
        if r.status_code != 200:
            return {}
        payload = r.json()
        rows = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), list) else (
            payload if isinstance(payload, list) else []
        )
        normalized_rows = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            match_title = item.get("match") or f"{item.get('home_team', '')} - {item.get('away_team', '')}".strip(" -")
            markets_out = []
            for bk in (item.get("bookmakers") or []):
                for mkt in (bk.get("markets") or []):
                    for oc in (mkt.get("outcomes") or []):
                        side_raw = str(oc.get("name") or "").lower()
                        side_tr = "Üst" if "over" in side_raw or "üst" in side_raw else ("Alt" if "under" in side_raw or "alt" in side_raw else oc.get("name"))
                        pt = oc.get("point")
                        price = env_float_or_none(oc.get("price"))
                        if pt is not None and side_tr and price is not None:
                            markets_out.append({"line": f"{float(pt):.1f} {side_tr}", "open": True, "odds": price})
            normalized_rows.append({"match_id": item.get("id"), "match": match_title, "markets": markets_out})
        return _collect_from_json_rows(normalized_rows, p, sd)
    except Exception:
        return {}


def fetch_bilyoner_live_markets(p, sd):
    collected = {}
    if LIVE_ODDS_URL:
        try:
            r = requests.get(LIVE_ODDS_URL, timeout=8)
            if r.status_code == 200:
                payload = r.json()
                rows = payload.get("odds") if isinstance(payload, dict) else payload
                if isinstance(rows, list):
                    collected.update(_collect_from_json_rows(rows, p, sd))
        except Exception:
            pass
    if not collected and ODDS_API_KEY and ODDS_API_URL:
        collected.update(fetch_live_api_markets(p, sd))
    return collected


def calculate_ev(prob_pct, market_odds):
    p = clamp((prob_pct or 50) / 100.0, 0.05, 0.98)
    fair_odds = 1.0 / p
    odds = env_float_or_none(market_odds)
    if odds is None:
        return None, round(fair_odds, 2), None
    ev_pct = int(round(((p * odds) - 1.0) * 100.0))
    return ev_pct, round(fair_odds, 2), round(odds, 2)


def resolve_open_market_and_odds(p, sd, prob_pct=65):
    band = sd.get("band") or (MIN_TARGET_ODDS, 2.25)
    min_o = max(float(band[0]), MIN_TARGET_ODDS)
    max_o = max(float(band[1]), min_o)
    priority = _priority_lines_for_signal(p, sd)
    markets_map = fetch_bilyoner_live_markets(p, sd)

    if markets_map:
        closed_seen = []
        for cand_label in priority:
            key = _normalize_line_key(cand_label)
            entry = markets_map.get(key)
            if not entry:
                continue
            if not entry.get("open") or entry.get("odds") is None:
                closed_seen.append(cand_label)
                continue
            odds = float(entry["odds"])
            ev_val, _, _ = calculate_ev(prob_pct, odds)
            if odds < min_o:
                return {
                    "has_live_odds": True, "pick_line": entry["label"], "odds": round(odds, 2),
                    "action": "PAS", "reason": f"Canlı oran {odds:.2f} (<{min_o:.2f} hedef altı)",
                    "source": "live_api_open", "summary": f"Canlı Oran: {odds:.2f} -> PAS",
                }
            if ev_val is not None and ev_val < MIN_EV_PCT:
                return {
                    "has_live_odds": True, "pick_line": entry["label"], "odds": round(odds, 2),
                    "action": "PAS", "reason": f"EV düşük ({ev_val:+d}%)",
                    "source": "live_api_open", "summary": f"Canlı Oran: {odds:.2f} -> PAS (EV {ev_val:+d}%)",
                }
            note = "Ana değer bandı" if odds <= max_o else "Yüksek oran bandı"
            return {
                "has_live_odds": True, "pick_line": entry["label"], "odds": round(odds, 2),
                "action": "OYNA", "reason": note, "source": "live_api_open",
                "summary": f"Canlı Oran: {odds:.2f} ({entry['label']}) -> OYNA",
            }
        checked_txt = ", ".join(closed_seen) if closed_seen else ", ".join(priority)
        if ALLOW_FALLBACK_WITHOUT_LIVE_ODDS:
            pick_txt = priority[0]
            return {
                "has_live_odds": False, "pick_line": pick_txt, "odds": None, "action": "RADAR",
                "reason": f"Bültende ışık kapalı ({checked_txt})", "source": "no_open_market_ref",
                "summary": f"IŞIK KAPALI ({pick_txt}) | {min_o:.2f}+ açık çizgi varsa kontrol et",
            }
        return {
            "has_live_odds": False, "pick_line": " / ".join(priority), "odds": None, "action": "PAS",
            "reason": f"Bültende kapalı: {checked_txt}", "source": "no_open_market",
            "summary": f"IŞIK KAPALI -> PAS",
        }

    if ALLOW_FALLBACK_WITHOUT_LIVE_ODDS:
        pick_txt = priority[0]
        return {
            "has_live_odds": False, "pick_line": pick_txt, "odds": None, "action": "RADAR",
            "reason": "Canlı oran API'si bağlı değil; bültendeki 1.70+ kırılımı kontrol et",
            "source": "no_odds_ref",
            "summary": f"ORAN ALINAMADI ({pick_txt}) | {min_o:.2f}+ açıksa değerlendir, kapalıysa PAS",
        }
    return {
        "has_live_odds": False, "pick_line": " / ".join(priority), "odds": None, "action": "PAS",
        "reason": "Canlı oran okunamadı", "source": "no_odds", "summary": "ORAN ALINAMADI -> PAS",
    }


def fake_pressure_filter(st):
    if not st:
        return False, None
    shots_tot = st.get("shots_total", 0)
    corners_tot = st.get("corners_total", 0)
    xg_tot = st.get("xg_total")
    if xg_tot is not None and ((shots_tot >= 12 and xg_tot <= 0.45) or (shots_tot + corners_tot >= 16 and xg_tot <= 0.55)):
        return True, f"Sahte baskı ({shots_tot} şut, {corners_tot} korner, {xg_tot:.2f} xG)"
    return False, None


def update_momentum(momentum_store, p, st):
    match_id = p.get("match_id")
    cur_xg = round(float(st["xg_total"]), 2) if (st and st.get("xg_total") is not None) else 0.0
    cur_shots = int(st.get("shots_total", 0)) if st else 0
    cur_corners = int(st.get("corners_total", 0)) if st else 0
    prev = momentum_store.get(match_id) if match_id else None
    if isinstance(prev, dict):
        d_xg = max(0.0, cur_xg - (env_float_or_none(prev.get("xg")) or 0.0))
        d_shots = max(0, cur_shots - (num(prev.get("shots")) or 0))
        d_corners = max(0, cur_corners - (num(prev.get("corners")) or 0))
    else:
        d_xg, d_shots, d_corners = min(0.45, cur_xg * 0.35), min(4, cur_shots // 3), min(2, cur_corners // 3)
    raw = (d_xg * 95.0) + (d_shots * 11.0) + (d_corners * 9.0) + (min(18, (st or {}).get("sot_total", 0) * 3))
    score = int(round(clamp(raw, 0, 100)))
    label = "Düşük" if score <= 30 else ("Orta" if score <= 60 else "Yüksek")
    if match_id:
        momentum_store[match_id] = {
            "xg": cur_xg, "shots": cur_shots, "corners": cur_corners,
            "momentum_score": score, "momentum_label": label,
            "updated": datetime.now(timezone.utc).isoformat(),
        }
    return score, label


def goal_probability(p, st, momentum_score=40):
    xg_tot = st.get("xg_total") if st else None
    sot_tot = st.get("sot_total", 0) if st else 0
    shots_tot = st.get("shots_total", 0) if st else 0
    corners_tot = st.get("corners_total", 0) if st else 0
    minute = p.get("minute") if p.get("minute") is not None else 35
    diff = p.get("diff", 0)
    xg_val = xg_tot if xg_tot is not None else min(2.2, (shots_tot * 0.08) + (sot_tot * 0.14))
    rate = clamp((xg_val / max(minute, 15)) * 1.15 + (sot_tot * 0.0022) + (corners_tot * 0.0012) + ((momentum_score - 50) * 0.00018) + (0.002 if diff == 0 else (-0.0025 if diff >= 2 else 0.0)), 0.006, 0.065)
    p15 = int(round(clamp((1.0 - ((1.0 - rate) ** 15)) * 100.0, 28, 92)))
    p30 = int(round(clamp((1.0 - ((1.0 - rate) ** 30)) * 100.0, max(p15 + 8, 45), 97)))
    return p15, p30


def calculate_signal_score(p, sd, st, momentum_score=40):
    xg_tot = st.get("xg_total") if st else None
    sot_tot = st.get("sot_total", 0) if st else 0
    shots_tot = st.get("shots_total", 0) if st else 0
    corners_tot = st.get("corners_total", 0) if st else 0
    yc_tot = st.get("yc_total", 0) if st else 0
    rc_tot = st.get("rc_total", 0) if st else 0
    score = 54.0
    if sd.get("id") in ("FB_KART_GERILIM_KIRILMA", "FB_UST_KADEME_KIRILMA", "FB_ACIK_MAC_DEVAM_GOL", "FB_IY1_00_BASKI"):
        score += 10.0
    if xg_tot is not None:
        score += clamp((xg_tot - 0.50) * 14.0, -6.0, 16.0)
    score += clamp(sot_tot * 2.4, 0.0, 12.0) + clamp(corners_tot * 1.1, 0.0, 8.0)
    score += clamp((yc_tot * 1.5) + (rc_tot * 5.0), 0.0, 10.0)
    score += (momentum_score - 50) * 0.16
    final_score = int(round(clamp(score, 0, 100)))
    badge = "VIP" if final_score >= 85 else ("NORMAL" if final_score >= 70 else ("LOW" if final_score >= 62 else "REJECT"))
    tier = "VIP Sinyal" if badge == "VIP" else ("Güçlü Sinyal" if badge == "NORMAL" else "Düşük Sinyal")
    return final_score, tier, badge


def passes_fb_stat_filter(p, sd, st):
    sid = sd.get("id")
    is_fake, fake_reason = fake_pressure_filter(st)
    if is_fake:
        return False, fake_reason
    if sid == "FB_KART_GERILIM_KIRILMA":
        if not st:
            return False, "Kart/gerilim için canlı istatistik yok"
        tension = (st.get("yc_total", 0) * 2) + (st.get("rc_total", 0) * 5) + (st.get("corners_total", 0) // 2)
        if tension < 6:
            return False, f"Gerilim eşiği yetersiz ({tension}/6)"
        return True, None
    if sid == "FB_UST_KADEME_KIRILMA":
        if not st:
            return False, "Üst kademe kırılım için istatistik yok"
        if (st.get("sot_total", 0) + st.get("corners_total", 0)) < 11:
            return False, "Üst kademe şut+korner yetersiz"
        return True, None
    if sid == "FB_IY1_00_BASKI":
        if not st or st.get("sot_total", 0) < MIN_IY1_00_SOT or (st.get("shots_total", 0) + st.get("corners_total", 0)) < MIN_IY1_00_ACTIVITY:
            return False, "0-0 ilk yarı baskı yetersiz"
        return True, None
    if sid == "FB_ACIK_MAC_DEVAM_GOL":
        if p.get("diff", 0) > MAX_GOAL_DIFF_FOR_MOMENTUM:
            return False, "Skor farkı rölanti filtresi"
        if ENABLE_STAT_FILTER and st:
            act = st.get("shots_total", 0) + st.get("corners_total", 0)
            if st.get("sot_total", 0) < 2 or act < MIN_OPEN_MATCH_ACTIVITY:
                return False, "İvme üretim filtresi"
        return True, None
    if sid == "FB_KG_VAR_ACIK_MAC":
        if not st or st.get("sot1", 0) < 1 or st.get("sot2", 0) < 1:
            return False, "İki yönlü şut üretimi yok"
        return True, None
    return True, None


def fb_goal_line_hint(p, res, q_meta=None):
    qm = q_meta or {}
    if qm.get("has_live_odds") and qm.get("recommended_pick") and qm.get("recommended_odds") is not None:
        return f"Canlı Oran: {float(qm['recommended_odds']):.2f} ({qm['recommended_pick']})"
    if res.get("market_hint"):
        return res["market_hint"]
    return f"Hedef: {p.get('total', 0) + 0.5:.1f} Üst ({MIN_TARGET_ODDS:.2f}+)"


def iter_events(data, sport="football"):
    keywords = ALLOWED_BASKETBALL_KEYWORDS if sport == "basketball" else ALLOWED_FOOTBALL_KEYWORDS
    for stage in (data or {}).get("Stages", []) or []:
        league = " ".join(x for x in (str(stage.get("Cnm", "")).strip(), str(stage.get("Snm", "")).strip()) if x)
        l_lower = league.lower()
        if sport == "football" and any(bkw in l_lower for bkw in BLOCKED_FOOTBALL_KEYWORDS):
            continue
        if keywords and not any(kw in l_lower for kw in keywords):
            continue
        for ev in stage.get("Events", []) or []:
            if isinstance(ev, dict) and ev.get("Eid") is not None:
                yield league, ev


def send_telegram(text):
    if not TOKEN or not CHAT_ID:
        log("Telegram bilgileri yok:\n" + text)
        return False
    for _ in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data={"chat_id": CHAT_ID, "text": text[:4000]}, timeout=12)
            if r.status_code == 200:
                return True
        except Exception as exc:
            log(f"Telegram hatası: {exc}")
        time.sleep(2)
    return False


def send_telegram_photo(png_bytes, caption=""):
    if not TOKEN or not CHAT_ID or not png_bytes:
        return False
    for _ in range(2):
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
                data={"chat_id": CHAT_ID, "caption": caption[:1024]},
                files={"photo": ("signal_card.png", io.BytesIO(png_bytes), "image/png")},
                timeout=15,
            )
            if r.status_code == 200:
                return True
        except Exception as exc:
            log(f"sendPhoto hatası: {exc}")
        time.sleep(2)
    return False


def _load_font(size, bold=False):
    if not HAS_PIL:
        return None
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _fit_text(draw, text, max_width, start_size, bold=True, min_size=18):
    size = start_size
    while size >= min_size:
        font = _load_font(size, bold=bold)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            return text, font
        size -= 2
    return text, _load_font(min_size, bold=bold)


def stake_tl():
    return max(MIN_STAKE_TL, round(BANKROLL * STAKE_PCT / 100.0))


def recommended_stake_tl(state=None, sd=None, odds=None):
    base = stake_tl()
    mult = 0.8 if (env_float_or_none(odds) or 0) >= 2.00 else 1.0
    return max(MIN_STAKE_TL, int(round(base * mult)))


def get_odds_bucket(odds):
    o = env_float_or_none(odds)
    if o is None:
        return "NO_ODDS"
    if o < MIN_TARGET_ODDS:
        return f"<{MIN_TARGET_ODDS:.2f}"
    if o < SURPRISE_MIN_ODDS:
        return f"{MIN_TARGET_ODDS:.2f}-1.99"
    return "2.00+"


STRATS = {}
STRAT_ORDER = []


def strat(sid, sport, label, title, pick, band, is_special=False):
    def deco(fn):
        STRATS[sid] = dict(id=sid, sport=sport, label=label, title=title, pick=pick, band=band, fn=fn, is_special=is_special)
        STRAT_ORDER.append(sid)
        return fn
    return deco


def parse_fb_minute(eps):
    s = str(eps or "").strip().upper().replace("'", "").replace("’", "")
    m = re.match(r"^(\d{1,3})(?:\+(\d{1,2}))?$", s)
    return (int(m.group(1)) + (int(m.group(2)) if m.group(2) else 0)) if m else None


def parse_football(league, ev):
    h, a = num(ev.get("Tr1")), num(ev.get("Tr2"))
    if h is None or a is None:
        return None
    eps = str(ev.get("Eps", "")).upper().strip()
    eid = str(ev.get("Eid"))
    return {
        "sport": "football", "eid": eid, "match_id": f"fb_{eid}",
        "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}",
        "league": league, "eps": eps, "minute": parse_fb_minute(eps),
        "ht": eps == "HT", "home": h, "away": a, "total": h + a,
        "diff": abs(h - a), "final": eps in FINAL_CODES,
    }


def fb_in(p, lo, hi, tol=1):
    m = p.get("minute")
    return m is not None and (lo - tol) <= m <= (hi + tol)


def fb_line(p):
    t = "Devre Arası" if p["ht"] else f"Dakika: {p['minute']}'"
    return f"{t} | Skor: {p['home']}-{p['away']}"


@strat("FB_KART_GERILIM_KIRILMA", "football", "Kart & Gerilim Kırılması (55-82')",
       "🟥 KART / GERİLİM RADARI", "Kart Üst / Sertlik Kırılımı", (1.75, 2.50), is_special=True)
def fb_kart_gerilim(p):
    if fb_in(p, 55, 82) and p["diff"] <= 1:
        return {"detail": f"{fb_line(p)}\nKart/faul baskısı yüksek; piyasanın geç tepki verdiği kırılım penceresi", "direction": "over", "base": p["total"], "n": 1, "ref": 0.0}
    return None


@strat("FB_UST_KADEME_KIRILMA", "football", "Üst Kademe Gol Kırılması (30-68')",
       "⚡ ÜST KADEME KIRILMA", f"{1.70:.2f}+ Üst Hat", (MIN_TARGET_ODDS, 2.40))
def fb_ust_kademe(p):
    if fb_in(p, 30, 68) and p["total"] >= 1 and p["diff"] <= 2:
        return {"detail": f"{fb_line(p)}\n1.5 Üst yerine {p['total'] + 1.5:.1f} Üst / açık hat kırılımı", "direction": "over", "base": p["total"], "n": 1, "ref": 0.0}
    return None


@strat("FB_IY1_00_BASKI", "football", "İlk Yarı 0-0 Baskı (18-29', GOL OLUR)",
       "0-0 BASKI ALARMI — GOL OLUR", "0.5 Üst (Açık Çizgi)", (MIN_TARGET_ODDS, 2.20))
def fb_iy1_00_baski(p):
    if fb_in(p, FB_IY1_00_MIN, FB_IY1_00_MAX) and p["total"] == 0:
        return {"detail": f"{fb_line(p)}\nErken 0-0 baskı — {MIN_TARGET_ODDS:.2f}+ açık çizgi varsa kontrol et", "direction": "over", "base": 0, "n": 1, "ref": 0.0}
    return None


@strat("FB_ACIK_MAC_DEVAM_GOL", "football", "Açık Maç İvmesi (22-52', 2+ gol)",
       "FUTBOL DEĞER ALARMI (AÇIK MAÇ İVMESİ)", "Üst Kademe Gol", (MIN_TARGET_ODDS, 2.20))
def fb_acik_mac_devam_gol(p):
    if fb_in(p, FB_OPEN_MIN_MIN, FB_OPEN_MAX_MIN) and p["total"] >= FB_OPEN_MIN_GOALS and p["diff"] <= MAX_GOAL_DIFF_FOR_MOMENTUM:
        return {"detail": f"{fb_line(p)}\nAçık maç ivmesi — {p['total'] + 1.5:.1f} Üst / sıradaki gol", "direction": "over", "base": p["total"], "n": 1, "ref": 0.0}
    return None


@strat("FB_KG_VAR_ACIK_MAC", "football", "İki Yönlü Açık Maç ÜST / KG (48-64')",
       "FUTBOL ÜST ALARMI (AÇIK MAÇ ÜST)", "KG Var / Üst Kademe", (MIN_TARGET_ODDS, 2.20))
def fb_kg_var_acik_mac(p):
    if fb_in(p, FB_KG_MIN, FB_KG_MAX) and p["total"] == 1:
        return {"detail": f"{fb_line(p)}\nİki yönlü üretim — {MIN_TARGET_ODDS:.2f}+ açık çizgi kontrolü", "direction": "over", "base": 1, "n": 1, "ref": 0.0}
    return None


def parse_basketball(league, ev):
    eps = str(ev.get("Eps", "")).upper().strip()
    h, a = num(ev.get("Tr1")), num(ev.get("Tr2"))
    if h is None or a is None:
        return None
    m = re.match(r"^(?:Q(\d)|(\d)Q)$", eps)
    period = int(m.group(1) or m.group(2)) if m else (5 if eps == "OT" else None)
    qs = [((num(ev.get(f"Tr1Q{i}")) or 0) + (num(ev.get(f"Tr2Q{i}")) or 0)) if (num(ev.get(f"Tr1Q{i}")) is not None and num(ev.get(f"Tr2Q{i}")) is not None) else None for i in range(1, 5)]
    return {"sport": "basketball", "eid": str(ev.get("Eid")), "match_id": f"bb_{ev.get('Eid')}", "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}", "league": league, "eps": eps, "period": period, "ht": eps == "HT", "home": h, "away": a, "total": h + a, "diff": abs(h - a), "q": qs, "final": eps in FINAL_CODES}


@strat("BB_HT_DUSUK_UST", "basketball", "Devre arası düşük sayı / tempo ÜST",
       "BASKETBOL SAYI ALARMI (DEVRE ARASI ÜST)", "Açık Sayı / Toplam ÜST", (MIN_TARGET_ODDS, 2.05))
def bb_ht_dusuk(p):
    if p["ht"] and 0 < p["total"] <= BB_HT_LOW:
        return {"direction": "over", "base": p["total"], "n": 2, "ref": p["total"] / 2.0, "detail": f"Devre Arası | İlk Yarı: {p['total']} sayı"}
    return None


@strat("BB_Q1_DUSUK_UST", "basketball", "Tempo yükselişi ÜST (Q1 düşük)",
       "BASKETBOL SAYI ALARMI (TEMPO YÜKSELİŞİ ÜST)", "Açık Sayı / Toplam ÜST", (MIN_TARGET_ODDS, 2.05))
def bb_q1_dusuk(p):
    q1 = p["q"][0]
    if p["period"] == 2 and q1 is not None and q1 <= BB_Q1_LOW and 0 <= p["total"] - q1 <= BB_Q2_MAX_POINTS:
        return {"direction": "over", "base": q1, "n": 3, "ref": float(q1), "detail": f"2. Çeyrek Başı | Q1: {q1} sayı"}
    return None


def match_already_has_signal(state, match_id):
    return any(r.get("match_id") == match_id and (r.get("status") == "pending" or r.get("sent") is True) for r in state.get("signals", {}).values())


def build_signal_card_png(p, sd, res, stat_line=None, q_meta=None, state=None):
    if not (HAS_PIL and ENABLE_PNG_CARD):
        return None
    try:
        w, h = 900, 1200
        qm = q_meta or {}
        rec_odds = env_float_or_none(qm.get("recommended_odds"))
        rec_pick = qm.get("recommended_pick") or sd["pick"]
        rec_action = qm.get("recommendation_action", "RADAR")
        accent = (56, 189, 248) if rec_odds is None else (46, 255, 118)
        img = Image.new("RGB", (w, h), (7, 11, 10))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((24, 24, w - 24, h - 24), 44, fill=(14, 21, 18), outline=accent, width=6)
        m_txt, f_m = _fit_text(draw, p["match"], w - 140, 44)
        draw.text((74, 140), "CANLI MAC TAKIP BOTU V4.5", fill=accent, font=_load_font(28, True))
        draw.text((74, 240), m_txt, fill=(244, 248, 246), font=f_m)
        draw.text((74, 320), res["detail"].split("\n")[0], fill=(166, 180, 173), font=_load_font(28, True))
        odds_txt = f"{rec_odds:.2f}" if rec_odds is not None else _odds_status_label(qm)
        draw.text((74, 520), f"{rec_action}: {rec_pick} @ {odds_txt}", fill=(244, 248, 246), font=_load_font(32, True))
        draw.text((74, 620), f"Hedef Bant: {MIN_TARGET_ODDS:.2f}+ | Tutar: {recommended_stake_tl(state, sd, rec_odds)} TL", fill=accent, font=_load_font(30, True))
        if stat_line:
            st_fit, f_st = _fit_text(draw, stat_line, w - 148, 24, bold=False)
            draw.text((74, 720), st_fit, fill=(244, 248, 246), font=f_st)
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception:
        return None


def dispatch_signal_telegram(p, sd, res, state=None, stat_line=None, q_meta=None):
    qm = q_meta or {}
    odds_txt = _odds_status_label(qm)
    msg = (
        f"📡 RADAR v4.5 — {sd['title']}\n"
        f"⚽ {p['match']} ({p.get('league','')})\n"
        f"⏱ {res['detail']}\n"
        f"🎯 {qm.get('recommended_action','RADAR')}: {qm.get('recommended_pick') or sd['pick']} @ {odds_txt}\n"
        f"💰 Tutar: {recommended_stake_tl(state, sd, qm.get('recommended_odds'))} TL | Hedef: {MIN_TARGET_ODDS:.2f}+"
        + (f"\n📈 {stat_line}" if stat_line else "")
    )
    card = build_signal_card_png(p, sd, res, stat_line=stat_line, q_meta=qm, state=state)
    return send_telegram_photo(card, caption="") if card else send_telegram(msg)


def register_signal(state, p, sd, res, stat_line=None, q_meta=None):
    if match_already_has_signal(state, p["match_id"]):
        return False
    key = f"{p['match_id']}|{sd['id']}"
    if key in state["signals"]:
        return False
    qm = dict(q_meta or {})
    if not qm.get("recommendation_summary"):
        bet_rec = resolve_open_market_and_odds(p, sd, prob_pct=qm.get("probability_30") or 65)
        ev_val, _, _ = calculate_ev(qm.get("probability_30") or 65, bet_rec.get("odds"))
        qm.update({
            "has_live_odds": bet_rec.get("has_live_odds", False),
            "recommended_pick": bet_rec.get("pick_line"),
            "recommended_odds": bet_rec.get("odds"),
            "recommendation_action": bet_rec.get("action"),
            "recommendation_summary": bet_rec.get("summary"),
            "odds_source": bet_rec.get("source"),
            "ev_value": ev_val,
        })
    used_odds = env_float_or_none(qm.get("recommended_odds"))
    state["signals"][key] = {
        "key": key, "sport": p["sport"], "match_id": p["match_id"], "match": p["match"],
        "league": p["league"], "strategy": sd["id"], "pick": sd["pick"], "band": list(sd["band"]),
        "created": datetime.now(timezone.utc).isoformat(), "status": "pending", "missing_runs": 0,
        "last_total": p["total"], "sent": False, "result_sent": False, "history_logged": False,
        "direction": res["direction"], "base": res["base"], "n": res["n"], "ref": res["ref"],
        "signal_score": f"{p['home']}-{p['away']}", "last_score": f"{p['home']}-{p['away']}",
        "stats_summary": stat_line or "", "stake_tl": recommended_stake_tl(state, sd, used_odds),
        "has_live_odds": bool(qm.get("has_live_odds", False)), "actual_odds": used_odds,
        "actual_line": qm.get("recommended_pick"), "recommended_pick": qm.get("recommended_pick"),
        "recommended_odds": used_odds, "recommendation_action": qm.get("recommendation_action"),
        "odds_source": qm.get("odds_source"),
    }
    if MODE == "live":
        sent_for_match = sum(1 for r in state["signals"].values() if r["match_id"] == p["match_id"] and r.get("sent"))
        if sent_for_match < MAX_LIVE_PER_MATCH:
            state["signals"][key]["sent"] = dispatch_signal_telegram(p, sd, res, state, stat_line=stat_line, q_meta=qm)
    return True


def record_signal_history(rec, force=False):
    if (rec.get("history_logged") and not force) or rec.get("status") not in ("won", "lost"):
        return
    used_odds = env_float_or_none(rec.get("actual_odds"))
    st_amt = float(rec.get("stake_tl") or stake_tl())
    profit = 0.0 if used_odds is None else round(((used_odds - 1.0) * st_amt) if rec.get("status") == "won" else -st_amt, 2)
    exists = HISTORY_CSV_PATH.exists()
    with HISTORY_CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not exists:
            w.writerow(["date", "match", "league", "strategy", "score", "odds", "result", "profit"])
        w.writerow([datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), rec.get("match", ""), rec.get("league", ""), rec.get("strategy", ""), f"{rec.get('signal_score','-')} -> {rec.get('last_score','-')}", f"{used_odds:.2f}" if used_odds else "NO_ODDS", rec.get("status", ""), f"{profit:+.2f}"])
    rec["history_logged"] = True


def settle(rec, final_total, state=None):
    if rec.get("status") in ("won", "lost", "void"):
        return
    rec["final_total"] = final_total
    avg = (final_total - rec.get("base", 0)) / max(rec.get("n", 1), 1)
    ok = avg > rec.get("ref", 0.0) if rec.get("direction") == "over" else avg < rec.get("ref", 0.0)
    rec["status"] = "won" if ok else "lost"
    rec["seg_avg"] = round(avg, 1)
    record_signal_history(rec)
    if state is not None and SEND_RESULTS != "off" and not rec.get("result_sent"):
        won = rec["status"] == "won"
        msg = f"{'✅✅ TUTTU ✅✅' if won else '❌❌ TUTMADI ❌❌'}\n⚽ {rec['match']}\n🏷 {rec['strategy']}\n📊 {rec.get('signal_score','-')} ➜ {rec.get('last_score','-')}"
        if send_telegram(msg):
            rec["result_sent"] = True


def process_sport(state, sport, momentum_store=None):
    data = fetch(sport)
    if data is None:
        log(f"{sport}: veri alınamadı")
        return
    parser = parse_basketball if sport == "basketball" else parse_football
    enabled = ENABLE_BASKETBALL if sport == "basketball" else ENABLE_FOOTBALL
    sdefs = [STRATS[sid] for sid in STRAT_ORDER if STRATS[sid]["sport"] == sport and sid not in DISABLED]
    seen = set()
    for league, ev in iter_events(data, sport):
        p = parser(league, ev)
        if not p:
            continue
        seen.add(p["match_id"])
        for rec in state["signals"].values():
            if rec["match_id"] == p["match_id"] and rec["status"] == "pending":
                rec["last_total"] = p["total"]
                rec["last_score"] = f"{p['home']}-{p['away']}"
                rec["missing_runs"] = 0
                if p["final"]:
                    settle(rec, p["total"], state)
        if enabled and not p["final"] and not match_already_has_signal(state, p["match_id"]):
            st_cache = None
            st_fetched = False
            for sd in sdefs:
                res = sd["fn"](p)
                if not res:
                    continue
                stat_line = None
                q_meta = None
                if sport == "football":
                    if not st_fetched:
                        st_cache = fetch_fb_stats(p.get("eid"))
                        st_fetched = True
                    ok_stat, _ = passes_fb_stat_filter(p, sd, st_cache)
                    if not ok_stat:
                        continue
                    mom, _ = update_momentum(momentum_store if momentum_store is not None else {}, p, st_cache)
                    conf, _, tier = calculate_signal_score(p, sd, st_cache, momentum_score=mom)
                    if conf < 70 or (VIP_ONLY and tier != "VIP"):
                        continue
                    p15, p30 = goal_probability(p, st_cache, momentum_score=mom)
                    bet_rec = resolve_open_market_and_odds(p, sd, prob_pct=p30)
                    if bet_rec.get("action") == "PAS":
                        continue
                    ev_val, _, _ = calculate_ev(p30, bet_rec.get("odds"))
                    q_meta = {
                        "has_live_odds": bet_rec.get("has_live_odds", False),
                        "confidence_score": conf, "momentum_score": mom,
                        "probability_15": p15, "probability_30": p30, "ev_value": ev_val,
                        "recommended_pick": bet_rec.get("pick_line"), "recommended_odds": bet_rec.get("odds"),
                        "recommendation_action": bet_rec.get("action"), "recommendation_summary": bet_rec.get("summary"),
                        "odds_source": bet_rec.get("source"),
                    }
                    stat_line = format_fb_stat_line(st_cache)
                if register_signal(state, p, sd, res, stat_line=stat_line, q_meta=q_meta):
                    break
    for rec in state["signals"].values():
        if rec["sport"] == sport and rec["status"] == "pending" and rec["match_id"] not in seen:
            rec["missing_runs"] += 1
            if rec["missing_runs"] >= MISSING_RUNS_TO_SETTLE:
                settle(rec, rec["last_total"], state)


def summary(state):
    lines = [f"GÜNLÜK ÖZET ({MODE.upper()} modu | RADAR: {RADAR_MODE})", ""]
    by = {}
    for rec in state["signals"].values():
        by.setdefault(rec["strategy"], []).append(rec)
    for sid in sorted(by):
        if HIDE_DISABLED_IN_SUMMARY and sid in DISABLED:
            continue
        recs = by[sid]
        won = sum(1 for r in recs if r["status"] == "won")
        lost = sum(1 for r in recs if r["status"] == "lost")
        done = won + lost
        rate = f"%{(100 * won / done):.0f}" if done else "-"
        lines.append(f"{STRATS.get(sid, {}).get('label', sid)}: {won}✅ / {lost}❌ ({rate})")
    send_telegram("\n".join(lines) if len(lines) > 2 else "Henüz sinyal yok.")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    state = load_state()
    momentum_store = load_momentum_store()
    if cmd == "summary":
        summary(state)
    elif cmd == "test":
        send_telegram("🤖 v4.5.0 aktif: Kart/gerilim kırılımı, 1.70+ bant ve yenilenmiş basketbol penceresi devrede.")
    else:
        for sport, enabled in (("basketball", ENABLE_BASKETBALL), ("football", ENABLE_FOOTBALL)):
            if enabled or any(r["sport"] == sport and r["status"] == "pending" for r in state["signals"].values()):
                process_sport(state, sport, momentum_store=momentum_store)
                time.sleep(1)
    save_state(state)
    save_momentum_store(momentum_store)


if __name__ == "__main__":
    main()
