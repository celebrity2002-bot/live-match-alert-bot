#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Canlı Sinyal Botu v4.4.0 - Canlı Oran API Entegrasyonu (1.60 / 2.00 Gerçek Oran Gösterimi),
ÜST Odaklı Futbol & Basketbol Stratejileri, EV, ROI & Neon PNG Kart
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
ODDS_API_SPORT = (os.getenv("ODDS_API_SPORT", "soccer") or "soccer").strip()
ODDS_API_REGIONS = (os.getenv("ODDS_API_REGIONS", "eu,uk") or "eu,uk").strip()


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


MODE = (os.getenv("BOT_MODE", "paper") or "paper").strip().lower()   # paper | live
BANKROLL = env_num("BANKROLL_TL", 2000)
STAKE_PCT = env_num("STAKE_PCT", 1.0)
VIP_ONLY = os.getenv("VIP_ONLY", "0") == "1"
ENABLE_BASKETBALL = os.getenv("ENABLE_BASKETBALL", "1") == "1"
ENABLE_FOOTBALL = os.getenv("ENABLE_FOOTBALL", "1") == "1"
ENABLE_STAT_FILTER = os.getenv("ENABLE_STAT_FILTER", "1") == "1"
REQUIRE_STAT_FOR_00 = os.getenv("REQUIRE_STAT_FOR_00", "1") == "1"
ENABLE_PNG_CARD = os.getenv("ENABLE_PNG_CARD", "1") == "1"
ALLOW_FALLBACK_WITHOUT_LIVE_ODDS = os.getenv("ALLOW_FALLBACK_WITHOUT_LIVE_ODDS", "1") == "1"
MIN_TARGET_ODDS = env_num("MIN_TARGET_ODDS", 1.65, float)
MIN_EV_PCT = env_num("MIN_EV_PCT", 2.0, float)
SURPRISE_MIN_ODDS = env_num("SURPRISE_MIN_ODDS", 2.00, float)
SURPRISE_MAX_ODDS = env_num("SURPRISE_MAX_ODDS", 2.60, float)
MIN_TOTAL_XG = env_num("MIN_TOTAL_XG", 0.50, float)

# Bülten ışığı kapanmadan önce ivmeyi yakalamak için erken/esnek eşikler
MIN_OPEN_MATCH_XG = env_num("MIN_OPEN_MATCH_XG", 0.80, float)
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

# En yüksek başarı potansiyeli için seçili çekirdek stratejiler açık; diğerleri kapalı
DEFAULT_DISABLED = {
    "FB_COK_GOLLU_ERKEN",
    "FB_SURPRIZ_200_PLUS",
    "FB_IY2_00",
    "FB_TEK_FARK_70",
    "FB_GERIDEN_FARK2",
    "OZEL_FB_BASKI_SIKISMA",
    "BB_Q1_DUSUK_UST",
    "BB_Q4_FARK_ALT",
    "OZEL_BB_BENCH_COKUS",
    "BB_TEMPO_DUSUSU_ALT",
}
ENV_DISABLED = {x.strip().upper() for x in os.getenv("DISABLE_STRATEGIES", "").split(",") if x.strip()}
DISABLED = DEFAULT_DISABLED | ENV_DISABLED

# Her maçtan en fazla 1 aktif/gönderilmiş sinyal
MAX_LIVE_PER_MATCH = env_num("MAX_LIVE_PER_MATCH", 1, int)
SEND_RESULTS = (os.getenv("SEND_RESULTS", "on") or "on").strip().lower()
HIDE_DISABLED_IN_SUMMARY = os.getenv("HIDE_DISABLED_IN_SUMMARY", "1") == "1"

# Minimum bahis tutarı kuralı (En az 50 TL)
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
BB_Q1_LOW = env_num("BB_Q1_LOW", 38, int)
BB_Q2_MAX_POINTS = env_num("BB_Q2_MAX_POINTS", 16, int)
BB_Q4_MAX_POINTS = env_num("BB_Q4_MAX_POINTS", 9, int)
BB_HT_HIGH = env_num("BB_HT_HIGH", 95, int)
BB_HT_LOW = env_num("BB_HT_LOW", 74, int)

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


# ------------------------------------------------------------------
# STATE & MOMENTUM STORAGE (ATOMİK YAZMA)
# ------------------------------------------------------------------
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


# ------------------------------------------------------------------
# YARDIMCI & CANLI ORAN API / AÇIK MARKET ÇÖZÜMLEYİCİ
# ------------------------------------------------------------------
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
        total_xg = None
        if xg1 is not None or xg2 is not None:
            total_xg = (xg1 or 0.0) + (xg2 or 0.0)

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
    num_str = f"{float(m.group(1)):.1f}"
    side = m.group(2) or "ust"
    return f"{num_str} {side}"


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
    st = str(
        entry.get("status")
        or entry.get("state")
        or entry.get("marketStatus")
        or ""
    ).strip().upper()
    if st in CLOSED_MARKET_TOKENS:
        return False
    return True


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
    tot = int(p.get("total", 0) or 0)
    return [f"{tot + 0.5:.1f} Üst"]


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
        matched = (r_mid and r_mid in {m_id, e_id}) or _match_names_overlap(m_low, r_match)
        if not matched:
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
                m_key = str(m_info.get("key") or m_info.get("market") or m_info.get("line") or m_info.get("name") or "").lower()
                if m_key in ("totals", "over_under", "goals_over_under") and isinstance(m_info.get("outcomes"), list):
                    for oc in m_info["outcomes"]:
                        if not isinstance(oc, dict):
                            continue
                        side_txt = str(oc.get("name") or oc.get("label") or "").strip()
                        pt = oc.get("point")
                        if pt is not None and side_txt:
                            label = f"{float(pt):.1f} {side_txt}"
                            collected[_normalize_line_key(label)] = {
                                "label": label,
                                "open": _is_market_open_entry(oc),
                                "odds": _extract_entry_odds(oc),
                            }
                else:
                    m_name = m_info.get("line") or m_info.get("market") or m_info.get("name")
                    if m_name:
                        collected[_normalize_line_key(m_name)] = {
                            "label": str(m_name).strip(),
                            "open": _is_market_open_entry(m_info),
                            "odds": _extract_entry_odds(m_info),
                        }

        if row.get("line") or row.get("odds"):
            m_name = row.get("line") or sd.get("pick") or "Canlı Çizgi"
            collected[_normalize_line_key(m_name)] = {
                "label": str(m_name).strip(),
                "open": _is_market_open_entry(row),
                "odds": _extract_entry_odds(row),
            }
    return collected


def fetch_live_api_markets(p, sd):
    if not (ODDS_API_KEY and ODDS_API_URL):
        return {}
    try:
        params = {}
        if "{sport}" not in ODDS_API_URL and ODDS_API_SPORT:
            params["sport"] = ODDS_API_SPORT
        if ODDS_API_REGIONS:
            params["regions"] = ODDS_API_REGIONS
        params["markets"] = "totals"
        params["apiKey"] = ODDS_API_KEY

        url = ODDS_API_URL.format(sport=ODDS_API_SPORT, eid=p.get("eid", ""))
        r = requests.get(
            url,
            params=params,
            headers={"x-apisports-key": ODDS_API_KEY},
            timeout=10,
        )
        if r.status_code != 200:
            return {}
        payload = r.json()
        rows = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), list) else (
            payload.get("odds") if isinstance(payload, dict) and isinstance(payload.get("odds"), list) else (
                payload if isinstance(payload, list) else []
            )
        )
        normalized_rows = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            home_t = item.get("home_team") or item.get("home") or ""
            away_t = item.get("away_team") or item.get("away") or ""
            match_title = item.get("match") or (f"{home_t} - {away_t}" if home_t or away_t else "")
            markets_out = []
            for bk in (item.get("bookmakers") or []):
                if not isinstance(bk, dict):
                    continue
                for mkt in (bk.get("markets") or []):
                    if not isinstance(mkt, dict):
                        continue
                    for oc in (mkt.get("outcomes") or []):
                        if not isinstance(oc, dict):
                            continue
                        side_raw = str(oc.get("name") or "").lower()
                        side_tr = "Üst" if "over" in side_raw or "üst" in side_raw else ("Alt" if "under" in side_raw or "alt" in side_raw else oc.get("name"))
                        pt = oc.get("point")
                        price = env_float_or_none(oc.get("price"))
                        if pt is not None and side_tr and price is not None:
                            markets_out.append({
                                "line": f"{float(pt):.1f} {side_tr}",
                                "open": True,
                                "odds": price,
                            })
            normalized_rows.append({
                "match_id": item.get("id") or item.get("match_id") or item.get("eid"),
                "match": match_title,
                "markets": markets_out if markets_out else item.get("markets", []),
            })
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


def resolve_open_market_and_odds(p, sd, prob_pct=65):
    band = sd.get("band") or (MIN_TARGET_ODDS, 2.15)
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
                    "has_live_odds": True,
                    "pick_line": entry["label"],
                    "odds": round(odds, 2),
                    "action": "PAS",
                    "reason": f"Canlı oran {odds:.2f} (<{min_o:.2f} hedef bant altı)",
                    "source": "live_api_open",
                    "summary": f"Canlı Oran: {odds:.2f} ({entry['label']}) -> PAS (<{min_o:.2f})",
                }
            if ev_val is not None and ev_val < MIN_EV_PCT:
                return {
                    "has_live_odds": True,
                    "pick_line": entry["label"],
                    "odds": round(odds, 2),
                    "action": "PAS",
                    "reason": f"Canlı oran {odds:.2f} ama EV düşük ({ev_val:+d}%)",
                    "source": "live_api_open",
                    "summary": f"Canlı Oran: {odds:.2f} ({entry['label']}) -> PAS (EV {ev_val:+d}%)",
                }
            note = "Ana değer bandı" if odds <= max_o else "Yüksek oran bandı"
            return {
                "has_live_odds": True,
                "pick_line": entry["label"],
                "odds": round(odds, 2),
                "action": "OYNA",
                "reason": note,
                "source": "live_api_open",
                "summary": f"Canlı Oran: {odds:.2f} ({entry['label']}) -> OYNA ({note})",
            }

        checked_txt = ", ".join(closed_seen) if closed_seen else ", ".join(priority)
        if ALLOW_FALLBACK_WITHOUT_LIVE_ODDS:
            pick_txt = priority[0]
            return {
                "has_live_odds": False,
                "pick_line": pick_txt,
                "odds": None,
                "action": "RADAR",
                "reason": f"Bültende ışık kapalı ({checked_txt}) — açılırsa {min_o:.2f}+ kontrol et, kapalıysa PAS",
                "source": "no_open_market_ref",
                "summary": f"IŞIK KAPALI ({pick_txt}) | Bültende ışık açıksa ve {min_o:.2f}+ ise değerlendir, kapalıysa PAS",
            }
        return {
            "has_live_odds": False,
            "pick_line": f"Açık Çizgi Yok ({' / '.join(priority)})",
            "odds": None,
            "action": "PAS",
            "reason": f"Bültende kapalı/oransız: {checked_txt}",
            "source": "no_open_market",
            "summary": f"IŞIK KAPALI ({checked_txt}) -> PAS",
        }

    if ALLOW_FALLBACK_WITHOUT_LIVE_ODDS:
        pick_txt = priority[0]
        return {
            "has_live_odds": False,
            "pick_line": pick_txt,
            "odds": None,
            "action": "RADAR",
            "reason": "Canlı oran API'sinden veri alınamadı; bültendeki oranı kontrol et",
            "source": "no_odds_ref",
            "summary": f"ORAN ALINAMADI ({pick_txt}) | Bültende açıksa ve {min_o:.2f}+ ise değerlendir, ışık kapalıysa PAS",
        }

    return {
        "has_live_odds": False,
        "pick_line": " / ".join(priority),
        "odds": None,
        "action": "PAS",
        "reason": "Canlı oran okunamadı",
        "source": "no_odds",
        "summary": f"ORAN ALINAMADI ({' / '.join(priority)}) -> PAS",
    }


# ------------------------------------------------------------------
# V4.0/V4.2 EK KATMANLAR: SAHTE BASKI, MOMENTUM, OLASILIK, GÜVEN SKORU, EV
# ------------------------------------------------------------------
def fake_pressure_filter(st):
    if not st:
        return False, None
    shots_tot = st.get("shots_total", 0)
    corners_tot = st.get("corners_total", 0)
    activity = shots_tot + corners_tot
    xg_tot = st.get("xg_total")
    if xg_tot is not None:
        if (shots_tot >= 12 and xg_tot <= 0.45) or (activity >= 16 and xg_tot <= 0.55):
            return True, f"Sahte baskı tespit edildi ({shots_tot} şut, {corners_tot} korner, {xg_tot:.2f} xG)"
    return False, None


def update_momentum(momentum_store, p, st):
    match_id = p.get("match_id")
    cur_xg = round(float(st["xg_total"]), 2) if (st and st.get("xg_total") is not None) else 0.0
    cur_shots = int(st.get("shots_total", 0)) if st else 0
    cur_corners = int(st.get("corners_total", 0)) if st else 0

    prev = momentum_store.get(match_id) if match_id else None
    if isinstance(prev, dict):
        prev_xg = env_float_or_none(prev.get("xg"))
        prev_shots = num(prev.get("shots"))
        prev_corners = num(prev.get("corners"))
        d_xg = max(0.0, cur_xg - prev_xg) if prev_xg is not None else 0.0
        d_shots = max(0, cur_shots - prev_shots) if prev_shots is not None else 0
        d_corners = max(0, cur_corners - prev_corners) if prev_corners is not None else 0
    else:
        d_xg = min(0.45, cur_xg * 0.35)
        d_shots = min(4, cur_shots // 3)
        d_corners = min(2, cur_corners // 3)

    raw_score = (d_xg * 95.0) + (d_shots * 11.0) + (d_corners * 9.0)
    if st:
        raw_score += min(18, st.get("sot_total", 0) * 3)
    score = int(round(clamp(raw_score, 0, 100)))

    if score <= 30:
        band_label = "Düşük"
    elif score <= 60:
        band_label = "Orta"
    else:
        band_label = "Yüksek"

    if match_id:
        momentum_store[match_id] = {
            "xg": cur_xg,
            "shots": cur_shots,
            "corners": cur_corners,
            "momentum_score": score,
            "momentum_label": band_label,
            "updated": datetime.now(timezone.utc).isoformat(),
        }

    return score, band_label


def goal_probability(p, st, momentum_score=40):
    xg_tot = st.get("xg_total") if st else None
    sot_tot = st.get("sot_total", 0) if st else 0
    shots_tot = st.get("shots_total", 0) if st else 0
    corners_tot = st.get("corners_total", 0) if st else 0
    minute = p.get("minute") if p.get("minute") is not None else 35
    diff = p.get("diff", 0)

    xg_val = xg_tot if xg_tot is not None else min(2.2, (shots_tot * 0.08) + (sot_tot * 0.14))
    rate_per_min = (xg_val / max(minute, 15)) * 1.15
    rate_per_min += (sot_tot * 0.0022) + (corners_tot * 0.0012) + ((momentum_score - 50) * 0.00018)
    if diff == 0:
        rate_per_min += 0.0020
    elif diff >= 2:
        rate_per_min -= 0.0025

    rate_per_min = clamp(rate_per_min, 0.006, 0.065)
    p15 = int(round(clamp((1.0 - ((1.0 - rate_per_min) ** 15)) * 100.0, 28, 92)))
    p30 = int(round(clamp((1.0 - ((1.0 - rate_per_min) ** 30)) * 100.0, max(p15 + 8, 45), 97)))
    return p15, p30


def calculate_signal_score(p, sd, st, momentum_score=40):
    xg_tot = st.get("xg_total") if st else None
    sot_tot = st.get("sot_total", 0) if st else 0
    shots_tot = st.get("shots_total", 0) if st else 0
    corners_tot = st.get("corners_total", 0) if st else 0
    rc_tot = st.get("rc_total", 0) if st else 0
    minute = p.get("minute") if p.get("minute") is not None else 30
    diff = p.get("diff", 0)

    score = 52.0

    if sd.get("id") in ("FB_ACIK_MAC_DEVAM_GOL", "FB_IY1_00_BASKI", "FB_KG_VAR_ACIK_MAC"):
        score += 10.0

    if xg_tot is not None:
        score += clamp((xg_tot - 0.50) * 14.0, -6.0, 16.0)
    else:
        score += 3.0

    score += clamp(sot_tot * 2.4, 0.0, 12.0)
    score += clamp((shots_tot - 4) * 0.7, -3.0, 7.0)
    score += clamp(corners_tot * 1.0, 0.0, 7.0)
    score += (momentum_score - 50) * 0.16

    if sd.get("id") == "FB_IY1_00_BASKI":
        if 18 <= minute <= 27:
            score += 4.0
        elif minute >= 28:
            score -= 3.0
    elif sd.get("id") == "FB_ACIK_MAC_DEVAM_GOL":
        if 22 <= minute <= 39:
            score += 3.0
        elif minute >= 42:
            score -= 5.0

    if diff == 0:
        score += 3.0
    elif diff == 1:
        score += 2.0
    elif diff >= 2:
        score -= 5.0

    if rc_tot > 0:
        score += min(8.0, rc_tot * 4.0)

    final_score = int(round(clamp(score, 0, 100)))
    if final_score >= 85:
        tier = "VIP Sinyal"
        badge = "VIP"
    elif final_score >= 70:
        tier = "Güçlü Sinyal"
        badge = "NORMAL"
    elif final_score >= 62:
        tier = "Düşük Sinyal"
        badge = "LOW"
    else:
        tier = "Zayıf Sinyal"
        badge = "REJECT"

    return final_score, tier, badge


def calculate_ev(prob_pct, market_odds):
    p = clamp((prob_pct or 50) / 100.0, 0.05, 0.98)
    fair_odds = 1.0 / p
    odds = env_float_or_none(market_odds)
    if odds is None:
        return None, round(fair_odds, 2), None
    ev_pct = int(round(((p * odds) - 1.0) * 100.0))
    return ev_pct, round(fair_odds, 2), round(odds, 2)


def passes_fb_stat_filter(p, sd, st):
    sid = sd.get("id")
    if st:
        is_fake, fake_reason = fake_pressure_filter(st)
        if is_fake:
            return False, fake_reason

    if sid == "FB_SURPRIZ_200_PLUS":
        if not st:
            return False, "SURPRIZ 2.00+ PAS — Canlı istatistik verisi bulunamadı"
        sot_tot = st.get("sot_total", 0)
        activity = st.get("shots_total", 0) + st.get("corners_total", 0)
        xg_tot = st.get("xg_total")
        if sot_tot < MIN_SURPRISE_SOT or activity < MIN_SURPRISE_ACTIVITY:
            return False, (
                f"SURPRIZ 2.00+ PAS — Erken baskı yetersiz "
                f"(isabetli şut {sot_tot}/{MIN_SURPRISE_SOT}, şut+korner {activity}/{MIN_SURPRISE_ACTIVITY})"
            )
        if xg_tot is not None and xg_tot < MIN_SURPRISE_XG:
            return False, f"SURPRIZ 2.00+ PAS — xG düşük (xG {xg_tot:.2f}/{MIN_SURPRISE_XG:.2f})"
        return True, None

    if sid == "FB_IY1_00_BASKI":
        if not st:
            return False, "GOL OLMAZ / PAS — 0-0 ilk yarı baskı için canlı istatistik verisi yok"
        sot_tot = st.get("sot_total", 0)
        activity = st.get("shots_total", 0) + st.get("corners_total", 0)
        xg_tot = st.get("xg_total")
        if sot_tot < MIN_IY1_00_SOT or activity < MIN_IY1_00_ACTIVITY:
            return False, (
                f"GOL OLMAZ / PAS — İlk yarı baskı yetersiz "
                f"(isabetli şut {sot_tot}/{MIN_IY1_00_SOT}, şut+korner {activity}/{MIN_IY1_00_ACTIVITY})"
            )
        if xg_tot is not None and xg_tot < MIN_IY1_00_XG:
            return False, f"GOL OLMAZ / PAS — İlk yarı xG düşük (xG {xg_tot:.2f}/{MIN_IY1_00_XG:.2f})"
        return True, None

    if sid in ("FB_ACIK_MAC_DEVAM_GOL", "FB_COK_GOLLU_ERKEN"):
        if p.get("diff", 0) > MAX_GOAL_DIFF_FOR_MOMENTUM:
            return False, (
                f"Skor farkı rölanti filtresi (fark {p.get('diff', 0)} > {MAX_GOAL_DIFF_FOR_MOMENTUM})"
            )
        if ENABLE_STAT_FILTER and st:
            sot_tot = st.get("sot_total", 0)
            activity = st.get("shots_total", 0) + st.get("corners_total", 0)
            xg_tot = st.get("xg_total")
            is_balanced_or_late = (p.get("home") == p.get("away")) or ((p.get("minute") or 0) >= 42)
            min_act = (MIN_OPEN_MATCH_ACTIVITY + 2) if is_balanced_or_late else MIN_OPEN_MATCH_ACTIVITY
            min_sot = 3 if is_balanced_or_late else 2
            min_xg = max(MIN_OPEN_MATCH_XG, 1.00) if is_balanced_or_late else MIN_OPEN_MATCH_XG
            if sot_tot < min_sot or activity < min_act:
                return False, (
                    f"İvme üretim filtresi (isabetli şut {sot_tot}/{min_sot}, "
                    f"şut+korner {activity}/{min_act})"
                )
            if xg_tot is not None and xg_tot < min_xg:
                return False, f"İvme xG filtresi (xG {xg_tot:.2f}/{min_xg:.2f})"
        return True, None

    if sid == "FB_KG_VAR_ACIK_MAC":
        if not st:
            return False, "KG Var / ÜST için canlı istatistik verisi bulunamadı"
        sot1, sot2 = st.get("sot1", 0), st.get("sot2", 0)
        shots1, shots2 = st.get("shots1", 0), st.get("shots2", 0)
        activity = st.get("shots_total", 0) + st.get("corners_total", 0)
        if sot1 < 1 or sot2 < 1 or activity < MIN_KG_ACTIVITY:
            return False, (
                f"İki yönlü üretim filtresi (isabetli şut {sot1}-{sot2}, "
                f"şut+korner {activity}/{MIN_KG_ACTIVITY})"
            )
        if p.get("home", 0) > p.get("away", 0):
            trailing_shots, trailing_sot = shots2, sot2
        elif p.get("away", 0) > p.get("home", 0):
            trailing_shots, trailing_sot = shots1, sot1
        else:
            trailing_shots, trailing_sot = min(shots1, shots2), min(sot1, sot2)
        if trailing_sot < MIN_KG_TRAILING_SOT or trailing_shots < MIN_KG_TRAILING_SHOTS:
            return False, (
                f"Geride kalan takım şut dengesi (şut {trailing_shots}/{MIN_KG_TRAILING_SHOTS}, "
                f"isabetli şut {trailing_sot}/{MIN_KG_TRAILING_SOT})"
            )
        return True, None

    if p.get("total") == 0 and REQUIRE_STAT_FOR_00 and not st:
        return False, "GOL OLMAZ / PAS — 0-0 maç için canlı istatistik verisi bulunamadı"

    if not ENABLE_STAT_FILTER or not st:
        return True, None
    xg_tot = st.get("xg_total")
    sot_tot = st.get("sot_total", 0)
    activity = st.get("shots_total", 0) + st.get("corners_total", 0)
    if xg_tot is not None and xg_tot < MIN_TOTAL_XG and activity <= 7:
        return False, f"GOL OLMAZ / PAS — Düşük tempo/xG filtresi (xG {xg_tot:.2f}, şut+korner {activity})"
    if sid == "FB_IY2_00" and p.get("total") == 0:
        if sot_tot < MIN_IY2_SOT or activity < MIN_IY2_ACTIVITY:
            return False, (
                f"0-0 düşük üretim filtresi (isabetli şut {sot_tot}/{MIN_IY2_SOT}, "
                f"şut+korner {activity}/{MIN_IY2_ACTIVITY})"
            )
    return True, None


def fb_goal_line_hint(p, res, q_meta=None):
    qm = q_meta or {}
    if qm.get("has_live_odds") and qm.get("recommended_pick") and qm.get("recommended_odds") is not None:
        return f"Canlı Oran: {float(qm['recommended_odds']):.2f} ({qm['recommended_pick']})"
    if res.get("market_hint"):
        return res["market_hint"]
    direction = res.get("direction", "over")
    if direction == "under":
        return f"Hedef: ALT ({MIN_TARGET_ODDS:.2f}+ oran bandi) | Skor: {p['total']}"
    tot = p.get("total", 0)
    next_line = f"{tot + 0.5:.1f} Üst"
    return f"Tek Hedef: {next_line} ({MIN_TARGET_ODDS:.2f}+) | +1.5 çizgiye kaçma"


def iter_events(data, sport="football"):
    keywords = ALLOWED_BASKETBALL_KEYWORDS if sport == "basketball" else ALLOWED_FOOTBALL_KEYWORDS
    for stage in (data or {}).get("Stages", []) or []:
        league = " ".join(
            x for x in (str(stage.get("Cnm", "")).strip(), str(stage.get("Snm", "")).strip()) if x
        )
        l_lower = league.lower()
        if sport == "football" and BLOCKED_FOOTBALL_KEYWORDS:
            if any(bkw in l_lower for bkw in BLOCKED_FOOTBALL_KEYWORDS):
                continue
        if keywords:
            if not any(kw in l_lower for kw in keywords):
                continue
        for ev in stage.get("Events", []) or []:
            if isinstance(ev, dict) and ev.get("Eid") is not None:
                yield league, ev


def send_telegram(text):
    if not TOKEN or not CHAT_ID:
        log("Telegram bilgileri yok, mesaj gönderilmedi:\n" + text)
        return False
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    for attempt in range(3):
        try:
            r = requests.post(url, data={"chat_id": CHAT_ID, "text": text[:4000]}, timeout=12)
            if r.status_code == 200:
                return True
            log(f"Telegram HTTP {r.status_code}: {r.text[:200]}")
        except Exception as exc:
            log(f"Telegram hatası: {exc}")
        time.sleep(2)
    return False


def send_telegram_photo(png_bytes, caption=""):
    if not TOKEN or not CHAT_ID or not png_bytes:
        return False
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
    for attempt in range(2):
        try:
            payload = {"chat_id": CHAT_ID}
            if caption:
                payload["caption"] = caption[:1024]
            r = requests.post(
                url,
                data=payload,
                files={"photo": ("signal_card.png", io.BytesIO(png_bytes), "image/png")},
                timeout=15,
            )
            if r.status_code == 200:
                return True
            log(f"Telegram sendPhoto HTTP {r.status_code}: {r.text[:200]}")
        except Exception as exc:
            log(f"Telegram sendPhoto hatası: {exc}")
        time.sleep(2)
    return False


# ------------------------------------------------------------------
# DİNAMİK NEON PNG SİNYAL KARTI (V4.4.0)
# ------------------------------------------------------------------
def _load_font(size, bold=False):
    if not HAS_PIL:
        return None
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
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
    font = _load_font(min_size, bold=bold)
    trimmed = text
    while len(trimmed) > 3:
        trimmed = trimmed[:-4] + "..."
        bbox = draw.textbbox((0, 0), trimmed, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            break
    return trimmed, font


def _draw_rounded_box(draw, xy, radius, fill, outline=None, width=3):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def build_signal_card_png(p, sd, res, stat_line=None, q_meta=None, state=None):
    if not (HAS_PIL and ENABLE_PNG_CARD):
        return None
    try:
        w, h = 900, 1200
        qm = q_meta or {}
        conf_score = qm.get("confidence_score", 75)
        mom_score = qm.get("momentum_score", 50)
        p15 = qm.get("probability_15", 50)
        p30 = qm.get("probability_30", 70)
        ev_val = qm.get("ev_value")
        rec_pick = qm.get("recommended_pick") or sd["pick"]
        rec_odds = env_float_or_none(qm.get("recommended_odds"))
        rec_action = qm.get("recommendation_action", "OYNA")
        is_vip = conf_score >= 85
        is_under = res.get("direction") == "under"
        is_pas = is_under or rec_action == "PAS"
        is_radar = (not is_pas) and (rec_action in ("RADAR", "KONTROL_ET") or rec_odds is None)

        if is_pas:
            accent = (255, 68, 78)
            accent_dark = (72, 16, 22)
            pill_bg = (110, 22, 30)
        elif is_radar:
            accent = (56, 189, 248)
            accent_dark = (14, 48, 74)
            pill_bg = (18, 66, 98)
        elif is_vip:
            accent = (255, 198, 46)
            accent_dark = (82, 58, 8)
            pill_bg = (112, 78, 12)
        else:
            accent = (46, 255, 118)
            accent_dark = (14, 62, 28)
            pill_bg = (22, 95, 42)

        bg_color = (7, 11, 10)
        panel_bg = (14, 21, 18)
        row_bg = (22, 30, 27)
        text_main = (244, 248, 246)
        text_muted = (166, 180, 173)

        img = Image.new("RGB", (w, h), bg_color)
        draw = ImageDraw.Draw(img)

        _draw_rounded_box(draw, (24, 24, w - 24, h - 24), 44, panel_bg, outline=accent, width=6)
        _draw_rounded_box(draw, (42, 42, w - 42, h - 42), 34, None, outline=accent_dark, width=2)

        f_top = _load_font(28, bold=True)
        f_badge = _load_font(22, bold=True)
        draw.text((74, 66), "CANLI MAC TAKIP BOTU V4.4", fill=text_main, font=f_top)
        _draw_rounded_box(draw, (w - 230, 60, w - 74, 106), 18, pill_bg, outline=accent, width=2)
        b_txt = "PAS" if is_pas else ("RADAR" if is_radar else ("VIP 85+" if is_vip else "OYNA"))
        bb = draw.textbbox((0, 0), b_txt, font=f_badge)
        draw.text(
            (w - 152 - (bb[2] - bb[0]) // 2, 83 - (bb[3] - bb[1]) // 2),
            b_txt,
            fill=text_main,
            font=f_badge,
        )

        arrow_x = 115
        arrow_y = 188
        draw.polygon(
            [
                (arrow_x, arrow_y - 44),
                (arrow_x + 54, arrow_y - 6),
                (arrow_x + 34, arrow_y - 6),
                (arrow_x + 34, arrow_y + 32),
                (arrow_x - 34, arrow_y + 32),
                (arrow_x - 34, arrow_y - 6),
                (arrow_x - 54, arrow_y - 6),
            ],
            fill=accent,
        )
        main_title = "RADAR / ORAN KONTROL" if is_radar else ("VIP GOL / SAYI SINYALI" if is_vip else "GOL / SAYI SINYALI")
        t_main, f_main = _fit_text(draw, main_title, w - 260, 46, bold=True, min_size=30)
        draw.text((195, 160), t_main, fill=accent, font=f_main)

        match_txt, f_match = _fit_text(draw, p["match"], w - 140, 46, bold=True, min_size=28)
        mb = draw.textbbox((0, 0), match_txt, font=f_match)
        draw.text(((w - (mb[2] - mb[0])) // 2, 258), match_txt, fill=text_main, font=f_match)

        detail_parts = res["detail"].split("\n")
        first_line = detail_parts[0]
        sub_txt, f_sub = _fit_text(draw, first_line, w - 140, 30, bold=True, min_size=20)
        sb = draw.textbbox((0, 0), sub_txt, font=f_sub)
        draw.text(((w - (sb[2] - sb[0])) // 2, 312), sub_txt, fill=text_muted, font=f_sub)

        second_line = detail_parts[1] if len(detail_parts) > 1 else (p.get("league") or "")
        if second_line:
            lg_txt, f_lg = _fit_text(draw, second_line, w - 120, 22, bold=False, min_size=18)
            lb = draw.textbbox((0, 0), lg_txt, font=f_lg)
            draw.text(((w - (lb[2] - lb[0])) // 2, 352), lg_txt, fill=text_muted, font=f_lg)

        ev_str = f"{ev_val:+d}%" if ev_val is not None else "N/A"
        metric_rows = [
            f"Guven Skoru: {conf_score}/100  |  Momentum: {mom_score}/100",
            f"15DK Gol/Tempo: %{p15}  |  30DK/Mac: %{p30}",
            f"EV Degeri: {ev_str}  |  {stat_line or fb_goal_line_hint(p, res, q_meta=qm)}",
        ]

        y_cursor = 405
        for m_text in metric_rows:
            _draw_rounded_box(draw, (74, y_cursor, w - 74, y_cursor + 88), 22, row_bg, outline=(52, 68, 62), width=2)
            m_fit, f_m = _fit_text(draw, m_text, w - 190, 28, bold=True, min_size=20)
            draw.text((104, y_cursor + 28), m_fit, fill=text_main, font=f_m)
            y_cursor += 104

        odds_label = _odds_status_label(qm)
        play_txt, f_play = _fit_text(draw, f"{rec_action}: {rec_pick} @ {odds_label}", w - 160, 32, bold=True, min_size=22)
        _draw_rounded_box(draw, (74, y_cursor + 6, w - 74, y_cursor + 84), 38, pill_bg, outline=accent, width=3)
        pb = draw.textbbox((0, 0), play_txt, font=f_play)
        draw.text(((w - (pb[2] - pb[0])) // 2, y_cursor + 28), play_txt, fill=text_main, font=f_play)

        band = sd["band"]
        min_req_odds = max(float(band[0]), MIN_TARGET_ODDS)
        cur_stake = recommended_stake_tl(state, sd, rec_odds)
        band_str = f"Hedef Bant: {min_req_odds:.2f}-{band[1]:.2f}   |   Tutar: {cur_stake} TL"
        band_txt, f_band = _fit_text(draw, band_str, w - 160, 30, bold=True, min_size=22)
        _draw_rounded_box(draw, (74, y_cursor + 98, w - 74, y_cursor + 176), 38, (20, 46, 30), outline=accent, width=3)
        bb2 = draw.textbbox((0, 0), band_txt, font=f_band)
        draw.text(((w - (bb2[2] - bb2[0])) // 2, y_cursor + 120), band_txt, fill=text_main, font=f_band)

        warn_txt, f_warn = _fit_text(
            draw,
            f"Isik kapaliysa, {min_req_odds:.2f} altindaysa veya +1.5 cizgiye kaciyorsa PAS",
            w - 130,
            23,
            bold=True,
            min_size=18,
        )
        wb = draw.textbbox((0, 0), warn_txt, font=f_warn)
        draw.text(((w - (wb[2] - wb[0])) // 2, h - 98), warn_txt, fill=accent, font=f_warn)

        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception as exc:
        log(f"PNG kart üretilemedi, düz metne düşülüyor: {exc}")
        return None


def breakeven_from_odds(odds):
    o = env_float_or_none(odds)
    if o is None:
        return None
    return 100.0 / o


def breakeven(band):
    return 100.0 / ((band[0] + band[1]) / 2)


def stake_tl():
    hesaplanan = round(BANKROLL * STAKE_PCT / 100.0)
    return max(MIN_STAKE_TL, hesaplanan)


def recommended_stake_tl(state=None, sd=None, odds=None):
    base = stake_tl()
    if not state or not sd:
        return base
    sid = sd.get("id")
    done = sum(
        1 for r in state.get("signals", {}).values()
        if r.get("strategy") == sid and r.get("status") in ("won", "lost")
    )
    mult = 1.0
    if done < 25:
        mult *= 0.8
    o = env_float_or_none(odds)
    if o is not None and o >= 2.00:
        mult *= 0.8
    return max(MIN_STAKE_TL, int(round(base * mult)))


def get_odds_bucket(odds):
    o = env_float_or_none(odds)
    if o is None:
        return "NO_ODDS"
    if o < MIN_TARGET_ODDS:
        return "<1.65"
    if o < SURPRISE_MIN_ODDS:
        return "1.65-1.99"
    return "2.00+"


def decay_risk_note(p, sd=None, q_meta=None):
    qm = q_meta or {}
    if qm.get("recommendation_summary"):
        return qm["recommendation_summary"]
    if sd and sd.get("id") == "FB_SURPRIZ_200_PLUS":
        return f"Yüksek Varyans — {SURPRISE_MIN_ODDS:.2f}+ açık ana çizgi varsa değerlendir, kapalıysa PAS"
    if p["sport"] == "football":
        if p.get("minute") is not None and p["minute"] >= 42:
            return f"Yüksek — geç an; ışık kapalıysa, {MIN_TARGET_ODDS:.2f} altındaysa veya +1.5 çizgiye kaçıyorsa PAS"
        return f"Orta — tek gol çizgisinde ışık açıksa ve {MIN_TARGET_ODDS:.2f}+ ise değerlendir, kapalıysa PAS"
    return f"Orta — açık ve {MIN_TARGET_ODDS:.2f}+ sayı/toplam çizgisi varsa değerlendir, ışık kapalı veya düşükse PAS"


def form_note(state, sid, band, sport):
    same = [r for r in state.get("signals", {}).values()
            if r.get("strategy") == sid and r.get("status") in ("won", "lost")]
    done = len(same)
    be = breakeven(band)
    if done == 0:
        hist = "İlk sinyal | Az örneklem"
    else:
        won = sum(1 for r in same if r.get("status") == "won")
        rate = 100.0 * won / done
        sample_tag = "Az örneklem" if done < 25 else f"{done} sinyal"
        status_tag = "Karne zayıf" if (done >= 4 and rate < be) else "Karne izleniyor"
        hist = f"Geçmiş {won}/{done} (%{rate:.0f}) | {sample_tag} | {status_tag}"

    min_o = max(float(band[0]), MIN_TARGET_ODDS)
    band_txt = f"Değer bandı {min_o:.2f}-{band[1]:.2f}"
    action = f"{band_txt} (açık sayı/oran sende)" if sport == "basketball" else f"{band_txt} (bültende ışık açıksa kontrol et)"
    return f"{hist} — {action}"


# ------------------------------------------------------------------
# STRATEJİ KAYIT DEFTERİ
# ------------------------------------------------------------------
STRATS = {}
STRAT_ORDER = []


def strat(sid, sport, label, title, pick, band, is_special=False):
    def deco(fn):
        STRATS[sid] = dict(id=sid, sport=sport, label=label, title=title,
                           pick=pick, band=band, fn=fn, is_special=is_special)
        STRAT_ORDER.append(sid)
        return fn
    return deco


# ------------------------------------------------------------------
# FUTBOL
# ------------------------------------------------------------------
def parse_fb_minute(eps):
    s = str(eps or "").strip().upper().replace("'", "").replace("’", "")
    m = re.match(r"^(\d{1,3})(?:\+(\d{1,2}))?$", s)
    if not m:
        return None
    return int(m.group(1)) + (int(m.group(2)) if m.group(2) else 0)


def parse_football(league, ev):
    h, a = num(ev.get("Tr1")), num(ev.get("Tr2"))
    if h is None or a is None:
        return None
    eps = str(ev.get("Eps", "")).upper().strip()
    eid = str(ev.get("Eid"))
    return {
        "sport": "football",
        "eid": eid,
        "match_id": f"fb_{eid}",
        "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}",
        "league": league,
        "eps": eps,
        "minute": parse_fb_minute(eps),
        "ht": eps == "HT",
        "home": h,
        "away": a,
        "total": h + a,
        "diff": abs(h - a),
        "final": eps in FINAL_CODES,
    }


def fb_res(p, detail, market_hint=None):
    return {
        "detail": detail,
        "direction": "over",
        "base": p["total"],
        "n": 1,
        "ref": 0.0,
        "market_hint": market_hint,
    }


def fb_in(p, lo, hi, tol=1):
    m = p.get("minute")
    return m is not None and (lo - tol) <= m <= (hi + tol)


def fb_line(p):
    t = "Devre Arası" if p["ht"] else f"Dakika: {p['minute']}'"
    return f"{t} | Skor: {p['home']}-{p['away']}"


@strat("FB_SURPRIZ_200_PLUS", "football",
       f"2.00+ Erken 0-0 Kırılma ({FB_SURPRISE_IY1_MIN}-{FB_SURPRISE_IY1_MAX}', 0-0)",
       "⚡ 2.00+ ERKEN 0-0 KIRILMA", "2.00+ Açık 0.5 Üst",
       (SURPRISE_MIN_ODDS, SURPRISE_MAX_ODDS), is_special=True)
def fb_surpriz_200_plus(p):
    if fb_in(p, FB_SURPRISE_IY1_MIN, FB_SURPRISE_IY1_MAX) and p["total"] == 0:
        return fb_res(
            p,
            f"{fb_line(p)}\nErken 0-0 kilit kırılma baskısı — bültende 2.00+ açık 0.5 Üst varsa sürpriz radarı",
            market_hint="SURPRIZ 2.00+ | Erken 0-0 baski (0.5 Ust)",
        )
    return None


@strat("FB_IY1_00_BASKI", "football",
       f"İlk Yarı 0-0 Baskı ({FB_IY1_00_MIN}-{FB_IY1_00_MAX}', GOL OLUR)",
       "0-0 BASKI ALARMI — GOL OLUR", "0.5 Üst (Açık Çizgi)", (1.65, 2.15))
def fb_iy1_00_baski(p):
    if fb_in(p, FB_IY1_00_MIN, FB_IY1_00_MAX) and p["total"] == 0:
        return fb_res(
            p,
            f"{fb_line(p)}\nKarar: GOL OLUR — bültende 0.5 Üst ({MIN_TARGET_ODDS:.2f}+) ışığı açıksa kontrol et, kapalıysa PAS",
            market_hint=f"GOL OLUR | 0.5 Ust ({MIN_TARGET_ODDS:.2f}+)",
        )


@strat("FB_ACIK_MAC_DEVAM_GOL", "football",
       f"Açık Maç İvmesi ({FB_OPEN_MIN_MIN}-{FB_OPEN_MAX_MIN}', {FB_OPEN_MIN_GOALS}+ gol)",
       "FUTBOL DEĞER ALARMI (AÇIK MAÇ İVMESİ)", "Ek Gol / Tek Gol Üst", (1.65, 2.15))
def fb_acik_mac_devam_gol(p):
    if (
        fb_in(p, FB_OPEN_MIN_MIN, FB_OPEN_MAX_MIN)
        and p["total"] >= FB_OPEN_MIN_GOALS
        and p["diff"] <= MAX_GOAL_DIFF_FOR_MOMENTUM
    ):
        next_line = f"{p['total'] + 0.5:.1f} Üst"
        return fb_res(
            p,
            f"{fb_line(p)}\nSkor açık ve ivme erken yakalandı — bültende {next_line} ({MIN_TARGET_ODDS:.2f}+) ışığı açıksa değerlendir",
            market_hint=f"Hedef: {next_line} ({MIN_TARGET_ODDS:.2f}+) | Kapalıysa PAS",
        )


@strat("FB_IY2_00", "football", f"0-0 değer penceresi ({FB_IY2_00_MIN}-{FB_IY2_00_MAX}')",
       "FUTBOL DEĞER ALARMI (0-0, 1.65+ HEDEF)", "0.5 Üst / İkinci Yarı Gol", (1.65, 2.15))
def fb_iy2_00(p):
    if fb_in(p, FB_IY2_00_MIN, FB_IY2_00_MAX) and p["total"] == 0:
        return fb_res(p, f"{fb_line(p)}\nİkinci yarı değer penceresi — 0.5 Üst ({MIN_TARGET_ODDS:.2f}+) açık oranını kontrol et")


@strat("FB_KG_VAR_ACIK_MAC", "football", f"İki Yönlü Açık Maç ÜST / KG ({FB_KG_MIN}-{FB_KG_MAX}')",
       "FUTBOL ÜST ALARMI (AÇIK MAÇ ÜST)", f"{1.5:.1f}+ Tek Gol Üst / KG", (1.65, 2.15))
def fb_kg_var_acik_mac(p):
    if fb_in(p, FB_KG_MIN, FB_KG_MAX) and p["total"] == 1:
        next_line = f"{p['total'] + 0.5:.1f} Üst"
        return fb_res(
            p,
            f"{fb_line(p)}\nTek gollü açık maç — iki yönlü şut üretimi onaylı; {next_line} ({MIN_TARGET_ODDS:.2f}+) ışığını kontrol et",
            market_hint=f"Hedef: {next_line} ({MIN_TARGET_ODDS:.2f}+) | Skor: {p['home']}-{p['away']}",
        )


@strat("FB_COK_GOLLU_ERKEN", "football", f"Yüksek Tempolu Erken Maç ({FB_EARLY_HIGH_MIN_START}-{FB_EARLY_HIGH_MIN_END}', 3+ gol)",
       "FUTBOL DEĞER ALARMI (TEMPO / EK GOL)", "Sıradaki Gol / Tek Gol Üst", (1.65, 2.10))
def fb_cok_gollu(p):
    if (
        fb_in(p, FB_EARLY_HIGH_MIN_START, FB_EARLY_HIGH_MIN_END)
        and p["total"] >= 3
        and p["diff"] <= MAX_GOAL_DIFF_FOR_MOMENTUM
    ):
        return fb_res(p, f"{fb_line(p)}\nYüksek tempolu ve kopmamış erken maç — {p['total'] + 0.5:.1f} Üst çizgisini kontrol et")


@strat("FB_GERIDEN_FARK2", "football", "2 gol fark baskısı, 55-80'",
       "FUTBOL DEĞER ALARMI (2 FARK BASKI)", "Sıradaki Gol / Tek Gol Üst", (1.65, 2.15))
def fb_fark2(p):
    if fb_in(p, 55, 80) and p["diff"] == 2:
        return fb_res(p, f"{fb_line(p)}\n2 gol fark baskısı — reaksiyon ve açık oyun potansiyeli")


@strat("FB_TEK_FARK_70", "football", f"Tek farkla önde, {FB_LATE_MIN}-{FB_LATE_MAX}'",
       "FUTBOL DEĞER ALARMI (TEK FARK)", "Ek Gol Olur / Tek Gol Üst", (1.65, 2.05))
def fb_tek_fark(p):
    if fb_in(p, FB_LATE_MIN, FB_LATE_MAX) and p["diff"] == 1:
        return fb_res(p, f"{fb_line(p)}\nTek fark üstünlüğü — {p['total'] + 0.5:.1f} Üst ({MIN_TARGET_ODDS:.2f}+) marketini kontrol et")


@strat("OZEL_FB_BASKI_SIKISMA", "football", "Görünmeyen Baskı ve Sıkışma (Değer Sinyali)",
       "🔔 DEĞER SİNYALİ (1.65+ Hedef)", "Sıradaki Gol Olur / Tek Gol Üst", (1.70, 2.20), is_special=True)
def ozel_fb_baski(p):
    if fb_in(p, 65, 78) and p["total"] <= 1:
        return {
            "detail": f"Dakika: {p['minute']}' | Skor: {p['home']}-{p['away']}\n"
                      f"Analiz: Düşük skor beklentisiyle şişen/dengelenen oranlarda baskı ve kırılma potansiyeli.",
            "direction": "over", "base": p["total"], "n": 1, "ref": 0.0
        }
    return None


# ------------------------------------------------------------------
# BASKETBOL (SEÇİLİ SAYI / TEMPO KIRILMA PAKETİ)
# ------------------------------------------------------------------
def parse_basketball(league, ev):
    eps = str(ev.get("Eps", "")).upper().strip()
    h, a = num(ev.get("Tr1")), num(ev.get("Tr2"))
    if h is None or a is None:
        return None
    m = re.match(r"^(?:Q(\d)|(\d)Q)$", eps)
    period = int(m.group(1) or m.group(2)) if m else (5 if eps == "OT" else None)
    qs = []
    for i in range(1, 5):
        x, y = num(ev.get(f"Tr1Q{i}")), num(ev.get(f"Tr2Q{i}"))
        qs.append(x + y if x is not None and y is not None else None)
    return {
        "sport": "basketball",
        "eid": str(ev.get("Eid")),
        "match_id": f"bb_{ev.get('Eid')}",
        "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}",
        "league": league,
        "eps": eps,
        "period": period,
        "ht": eps == "HT",
        "home": h,
        "away": a,
        "total": h + a,
        "diff": abs(h - a),
        "q": qs,
        "final": eps in FINAL_CODES,
    }


def _q4_info(p):
    if p["period"] != 4 or any(x is None for x in p["q"][:3]):
        return None
    first3 = sum(p["q"][:3])
    q4_pts = p["total"] - first3
    if 0 <= q4_pts <= BB_Q4_MAX_POINTS:
        return first3, q4_pts
    return None


@strat("OZEL_BB_BENCH_COKUS", "basketball", "Bench Çöküşü / Tempo Kırılması (Özel Sinyal)",
       "🔔 ÖZEL SİNYAL (1.70+ Hedef)", "Canlı Toplam Sayı ALT", (1.70, 2.10), is_special=True)
def ozel_bb_bench(p):
    info = _q4_info(p)
    if info and 140 < p["total"] <= 165 and p["diff"] >= 14:
        first3, _ = info
        return {
            "detail": f"Süre: 4. Çeyrek Başı | Skor: {p['home']}-{p['away']}\n"
                      f"Analiz: Fark {p['diff']} sayıya açıldı ve tempo düşük/orta bantta; olası rotasyon/tempo düşüşü izleniyor.",
            "direction": "under", "base": first3, "n": 1, "ref": first3 / 3.0
        }
    return None


@strat("BB_TEMPO_DUSUSU_ALT", "basketball", "Tempo düşüşü ALT (Q1 yüksek)",
       "BASKETBOL DEĞER ALARMI (TEMPO DÜŞÜŞÜ ALT)", "Canlı Toplam Sayı ALT", (1.65, 1.95))
def bb_tempo_dususu(p):
    q1 = p["q"][0]
    if p["period"] == 2 and q1 is not None and q1 >= BB_Q1_HIGH \
            and 0 <= p["total"] - q1 <= BB_Q2_MAX_POINTS:
        return {"direction": "under", "base": q1, "n": 3, "ref": float(q1),
                "detail": f"Süre: 2. Çeyrek Başı | Toplam Skor: {p['total']}\n1. Çeyrek Toplamı: {q1} sayı"}


@strat("BB_HT_DUSUK_UST", "basketball", "Devre arası düşük sayı / tempo ÜST",
       "BASKETBOL SAYI ALARMI (DEVRE ARASI ÜST)", "Açık Sayı / Toplam ÜST", (1.65, 1.95))
def bb_ht_dusuk(p):
    if p["ht"] and 0 < p["total"] <= BB_HT_LOW:
        return {"direction": "over", "base": p["total"], "n": 2, "ref": p["total"] / 2.0,
                "detail": f"Devre Arası | İlk Yarı Toplamı: {p['total']} sayı ({p['home']}-{p['away']})"}


@strat("BB_Q1_DUSUK_UST", "basketball", "Tempo yükselişi ÜST (Q1 düşük)",
       "BASKETBOL SAYI ALARMI (TEMPO YÜKSELİŞİ ÜST)", "Açık Sayı / Toplam ÜST", (1.65, 2.00))
def bb_q1_dusuk(p):
    q1 = p["q"][0]
    if p["period"] == 2 and q1 is not None and q1 <= BB_Q1_LOW \
            and 0 <= p["total"] - q1 <= BB_Q2_MAX_POINTS:
        return {"direction": "over", "base": q1, "n": 3, "ref": float(q1),
                "detail": f"Süre: 2. Çeyrek Başı | Toplam Skor: {p['total']}\n1. Çeyrek Toplamı: {q1} sayı"}


@strat("BB_Q4_FARK_ALT", "basketball", "4. çeyrek başı büyük fark ALT",
       "BASKETBOL DEĞER ALARMI (4. ÇEYREK FARK ALT)", "Canlı Toplam Sayı ALT", (1.65, 2.00))
def bb_q4_fark(p):
    info = _q4_info(p)
    if info and p["diff"] >= 15:
        first3, _ = info
        return {"direction": "under", "base": first3, "n": 1, "ref": first3 / 3.0,
                "detail": f"Süre: 4. Çeyrek Başı | Skor: {p['home']}-{p['away']} (fark {p['diff']})\nİlk 3 çeyrek ortalaması: {first3 / 3:.1f} sayı"}


@strat("BB_Q4_YAKIN_UST", "basketball", "4. çeyrek başı yakın skor / sayı ÜST",
       "BASKETBOL SAYI ALARMI (4. ÇEYREK YAKIN ÜST)", "Açık Sayı / Toplam ÜST", (1.65, 2.05))
def bb_q4_yakin(p):
    info = _q4_info(p)
    if info and p["diff"] <= 3:
        first3, _ = info
        return {"direction": "over", "base": first3, "n": 1, "ref": first3 / 3.0,
                "detail": f"Süre: 4. Çeyrek Başı | Skor: {p['home']}-{p['away']} (fark {p['diff']})\nİlk 3 çeyrek ortalaması: {first3 / 3:.1f} sayı"}


# ------------------------------------------------------------------
# SİNYAL OLUŞTURMA / SONUÇLANDIRMA / ROI KAYDI
# ------------------------------------------------------------------
def build_message(p, sd, res, state=None, stat_line=None, q_meta=None):
    band = sd["band"]
    min_o = max(float(band[0]), MIN_TARGET_ODDS)
    line = "━━━━━━━━━━━━━━"
    icon = "⚽" if p["sport"] == "football" else "🏀"
    detail = res["detail"].split("\n")
    note = form_note(state or {"signals": {}}, sd["id"], band, p["sport"])
    qm = q_meta or {}
    conf_score = qm.get("confidence_score", 75)
    mom_score = qm.get("momentum_score", 50)
    p15 = qm.get("probability_15", 50)
    p30 = qm.get("probability_30", 70)
    ev_val = qm.get("ev_value")
    rec_odds = env_float_or_none(qm.get("recommended_odds"))
    rec_pick = qm.get("recommended_pick") or sd["pick"]
    rec_action = qm.get("recommendation_action", "OYNA")
    rec_summary = decay_risk_note(p, sd=sd, q_meta=qm)
    cur_stake = recommended_stake_tl(state, sd, rec_odds)
    be_pct = breakeven_from_odds(rec_odds) if rec_odds is not None else breakeven((min_o, max(float(band[1]), min_o)))
    ev_str = f"{ev_val:+d}%" if ev_val is not None else "Oran bekleniyor"
    odds_val_txt = _odds_status_label(qm)

    if conf_score >= 85 and rec_odds is not None:
        header = "🔥 VIP SİNYAL"
    elif rec_action in ("RADAR", "KONTROL_ET") or rec_odds is None:
        header = f"📡 RADAR — {sd['title']}"
    else:
        header = f"🚨 {sd['title']}"

    lines = [header, line, f"Maç: {icon} {p['match']}"]
    if p.get("league"):
        lines.append(f"🏆 {p['league']}")
    lines.append(f"⏱ {detail[0]}")
    lines += [f"📊 {d}" for d in detail[1:]]
    if rec_odds is not None:
        lines.append(f"🎯 Canlı Oran: {odds_val_txt} ({rec_pick} -> {rec_action})")
    else:
        lines.append(f"🎯 Canlı Oran: {odds_val_txt} ({rec_pick})")
    if p["sport"] == "football":
        lines.append(f"📌 Çizgi Notu: {fb_goal_line_hint(p, res, q_meta=qm)}")
    if stat_line:
        lines.append(f"📈 İstatistik: {stat_line}")
    lines += [
        line,
        f"Güven: {conf_score}/100 | Momentum: {mom_score}/100",
        f"15 Dakika Gol/Tempo: %{p15} | 30 Dakika/Maç: %{p30}",
        f"EV: {ev_str}",
        f"👉 Bülten Önerisi: {rec_summary}",
        f"💰 Önerilen Tutar: {cur_stake} TL (Taban: {MIN_STAKE_TL} TL)",
        f"🎲 Başa baş isabet: %{be_pct:.0f}",
        f"📌 Form & Not: {note}",
        "",
        f"🛑 Bültende ışık kapalıysa, {min_o:.2f} altındaysa veya +1.5 çizgiye kaçıyorsa PAS",
    ]
    return "\n".join(lines)


def dispatch_signal_telegram(p, sd, res, state=None, stat_line=None, q_meta=None):
    msg_text = build_message(p, sd, res, state, stat_line=stat_line, q_meta=q_meta)
    card_bytes = build_signal_card_png(p, sd, res, stat_line=stat_line, q_meta=q_meta, state=state)
    if card_bytes:
        if send_telegram_photo(card_bytes, caption=""):
            return True
    return send_telegram(msg_text)


def match_already_has_signal(state, match_id):
    return any(
        r.get("match_id") == match_id
        and (r.get("status") == "pending" or r.get("sent") is True)
        for r in state.get("signals", {}).values()
    )


def register_signal(state, p, sd, res, stat_line=None, q_meta=None):
    if match_already_has_signal(state, p["match_id"]):
        return False

    key = f"{p['match_id']}|{sd['id']}"
    if key in state["signals"]:
        return False

    qm = dict(q_meta or {
        "confidence_score": 75,
        "momentum_score": 50,
        "probability_15": 50,
        "probability_30": 70,
        "ev_value": None,
    })
    if not qm.get("recommendation_summary"):
        ref_prob = qm.get("probability_30") or qm.get("probability_15") or 65
        bet_rec = resolve_open_market_and_odds(p, sd, prob_pct=ref_prob)
        ev_val, _, _ = calculate_ev(ref_prob, bet_rec.get("odds"))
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
    applied_stake = recommended_stake_tl(state, sd, used_odds)

    rec = {
        "key": key,
        "sport": p["sport"],
        "match_id": p["match_id"],
        "match": p["match"],
        "league": p["league"],
        "strategy": sd["id"],
        "pick": sd["pick"],
        "band": list(sd["band"]),
        "created": datetime.now(timezone.utc).isoformat(),
        "status": "pending",
        "missing_runs": 0,
        "last_total": p["total"],
        "sent": False,
        "result_sent": False,
        "history_logged": False,
        "direction": res["direction"],
        "base": res["base"],
        "n": res["n"],
        "ref": res["ref"],
        "signal_score": f"{p['home']}-{p['away']}",
        "last_score": f"{p['home']}-{p['away']}",
        "stats_summary": stat_line or "",
        "stake_tl": applied_stake,
        "has_live_odds": bool(qm.get("has_live_odds", False)),
        "actual_odds": used_odds,
        "actual_line": qm.get("recommended_pick"),
        "recommended_pick": qm.get("recommended_pick"),
        "recommended_odds": used_odds,
        "recommendation_action": qm.get("recommendation_action"),
        "odds_source": qm.get("odds_source"),
        "confidence_score": qm["confidence_score"],
        "momentum_score": qm["momentum_score"],
        "probability_15": qm["probability_15"],
        "probability_30": qm["probability_30"],
        "ev_value": qm.get("ev_value"),
    }
    state["signals"][key] = rec
    if MODE == "live":
        sent_for_match = sum(1 for r in state["signals"].values()
                             if r["match_id"] == p["match_id"] and r.get("sent"))
        if sent_for_match < MAX_LIVE_PER_MATCH:
            rec["sent"] = dispatch_signal_telegram(p, sd, res, state, stat_line=stat_line, q_meta=qm)
        else:
            log(f"Bu maç için mesaj sınırına ulaşıldı, sadece kaydedildi: {p['match']} / {sd['id']}")
    else:
        log(f"[PAPER] Kaydedildi: {p['match']} / {sd['id']} -> {qm.get('recommendation_summary', '')}")
    return True


def _record_profit_tl(rec):
    won = rec.get("status") == "won"
    st_amt = float(rec.get("stake_tl") or stake_tl())
    used_odds = env_float_or_none(rec.get("actual_odds"))
    if used_odds is None:
        return 0.0
    return round(((used_odds - 1.0) * st_amt) if won else -st_amt, 2)


def record_signal_history(rec, force=False):
    if (rec.get("history_logged") and not force) or rec.get("status") not in ("won", "lost"):
        return
    used_odds = env_float_or_none(rec.get("actual_odds"))
    profit = _record_profit_tl(rec)
    score_txt = f"{rec.get('signal_score', '-')} -> {rec.get('last_score', '-')}"
    date_txt = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    odds_txt = f"{used_odds:.2f}" if used_odds is not None else "NO_ODDS"

    file_exists = HISTORY_CSV_PATH.exists()
    with HISTORY_CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["date", "match", "league", "strategy", "score", "odds", "result", "profit"])
        writer.writerow([
            date_txt,
            rec.get("match", ""),
            rec.get("league", ""),
            rec.get("strategy", ""),
            score_txt,
            odds_txt,
            rec.get("status", ""),
            f"{profit:+.2f}",
        ])
    rec["history_logged"] = True


def notify_result(state, rec):
    record_signal_history(rec)
    if SEND_RESULTS == "off":
        rec["result_sent"] = True
        return True
    if rec.get("result_sent"):
        return True
    if MODE == "live" and not rec.get("sent"):
        rec["result_sent"] = True
        return True
    rec["result_sent"] = True
    label = STRATS.get(rec["strategy"], {}).get("label", rec["strategy"])
    won = rec["status"] == "won"
    line = "━━━━━━━━━━━━━━"
    icon = "⚽" if rec["sport"] == "football" else "🏀"
    lines = ["✅✅ TUTTU ✅✅" if won else "❌❌ TUTMADI ❌❌"]
    if MODE != "live":
        lines.append("🧪 DENEME (sinyal gönderilmemişti)")
    lines += [line,
              f"{icon} {rec['match']}",
              f"🏷 {label}",
              f"📊 Skor: {rec.get('signal_score', '-')} ➜ {rec.get('last_score', '-')}"]
    used_odds = env_float_or_none(rec.get("actual_odds"))
    if rec.get("actual_line") or used_odds is not None:
        o_disp = f"{used_odds:.2f}" if used_odds is not None else "ORAN KAYDI YOK"
        lines.append(f"🎯 Kayıtlı Oran: {rec.get('actual_line') or '-'} @ {o_disp}")
    if rec["sport"] == "football":
        goals = rec["final_total"] - rec["base"]
        lines.append(f"🥅 Sinyalden sonra {goals} gol")
        if used_odds is not None:
            pl = _record_profit_tl(rec)
            lines.append(f"{'💰' if won else '💸'} Net K/Z: {pl:+.0f} TL (oran {used_odds:.2f})")
        else:
            lines.append("ℹ️ Oran kaydı yok — finansal K/Z 0 TL sayıldı")
    else:
        yon = "ÜST" if rec.get("direction") == "over" else "ALT"
        lines.append(f"📉 Tempo: {rec.get('seg_avg')} sayı/çeyrek (referans {rec.get('ref', 0):.0f}, beklenti {yon})")
        lines.append("ℹ️ Bahis sonucu değil, tempo ölçümüdür")
    same = [r for r in state["signals"].values()
            if r["strategy"] == rec["strategy"] and r["status"] in ("won", "lost")]
    w = sum(1 for r in same if r["status"] == "won")
    lines += [line, f"📈 Bu strateji: {w} ✅ / {len(same) - w} ❌ (%{100 * w / len(same):.0f})"]
    ok = send_telegram("\n".join(lines))
    if ok:
        log(f"Sonuç bildirimi gönderildi: {rec['match']} / {rec['strategy']} -> {rec['status']}")
    else:
        rec["result_sent"] = False
        log(f"Sonuç bildirimi gönderilemedi, sonraki turda tekrar denenecek: {rec['match']} / {rec['strategy']}")
    return ok


def settle(rec, final_total, state=None):
    if rec.get("status") in ("won", "lost", "void"):
        return
    rec["final_total"] = final_total
    rec["settled"] = datetime.now(timezone.utc).isoformat()
    base = rec.get("base", 0)
    if final_total < base:
        rec["status"] = "void"
        rec["result_sent"] = True
        return
    avg = (final_total - base) / max(rec.get("n", 1), 1)
    ref = rec.get("ref", 0.0)

    line_str = rec.get("actual_line") or rec.get("recommended_pick") or ""
    threshold = _parse_over_line_threshold(line_str) if rec.get("sport") == "football" else None
    if threshold is not None and "(" not in line_str:
        ok = final_total > threshold
    else:
        ok = avg > ref if rec.get("direction") == "over" else avg < ref

    rec["status"] = "won" if ok else "lost"
    rec["seg_avg"] = round(avg, 1)
    record_signal_history(rec)
    log(f"Sonuçlandı: {rec['match']} / {rec['strategy']} -> {rec['status']} (final toplam {final_total})")
    if state is not None:
        notify_result(state, rec)


def process_sport(state, sport, momentum_store=None):
    data = fetch(sport)
    if data is None:
        log(f"{sport}: veri alınamadı, tur atlandı")
        return
    parser = parse_basketball if sport == "basketball" else parse_football
    enabled = ENABLE_BASKETBALL if sport == "basketball" else ENABLE_FOOTBALL
    sdefs = [STRATS[sid] for sid in STRAT_ORDER
             if STRATS[sid]["sport"] == sport and sid not in DISABLED]

    seen, total_events = set(), 0
    diag = {
        "window_hits": 0,
        "stat_filtered": 0,
        "score_filtered": 0,
        "vip_filtered": 0,
        "odds_pas": 0,
        "new_signals": 0,
    }

    for league, ev in iter_events(data, sport):
        total_events += 1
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
                try:
                    res = sd["fn"](p)
                except Exception as exc:
                    log(f"Strateji hatası {sd['id']}: {exc}")
                    res = None
                if not res:
                    continue

                diag["window_hits"] += 1
                stat_line = None
                q_meta = None
                if sport == "football":
                    if not st_fetched:
                        st_cache = fetch_fb_stats(p.get("eid"))
                        st_fetched = True
                    ok_stat, reason = passes_fb_stat_filter(p, sd, st_cache)
                    if not ok_stat:
                        diag["stat_filtered"] += 1
                        log(f"İstatistik filtresi eledi: {p['match']} / {sd['id']} -> {reason}")
                        continue

                    mom_score, _ = update_momentum(momentum_store if momentum_store is not None else {}, p, st_cache)
                    conf_score, _, tier_badge = calculate_signal_score(p, sd, st_cache, momentum_score=mom_score)
                    if conf_score < 70:
                        diag["score_filtered"] += 1
                        log(f"Güven skoru filtresi eledi: {p['match']} / {sd['id']} -> Skor {conf_score}/100 (<70)")
                        continue
                    if VIP_ONLY and tier_badge != "VIP":
                        diag["vip_filtered"] += 1
                        log(f"VIP_ONLY=1 filtresi eledi: {p['match']} / {sd['id']} -> Skor {conf_score}/100 (VIP değil)")
                        continue

                    p15, p30 = goal_probability(p, st_cache, momentum_score=mom_score)
                    ref_prob = p15 if (p.get("minute") or 0) >= 65 else p30
                    bet_rec = resolve_open_market_and_odds(p, sd, prob_pct=ref_prob)
                    if bet_rec.get("action") == "PAS":
                        diag["odds_pas"] += 1
                        log(f"Oran/Açık market filtresi PAS dedi: {p['match']} / {sd['id']} -> {bet_rec.get('reason')}")
                        continue

                    ev_val, _, _ = calculate_ev(ref_prob, bet_rec.get("odds"))
                    q_meta = {
                        "has_live_odds": bet_rec.get("has_live_odds", False),
                        "confidence_score": conf_score,
                        "momentum_score": mom_score,
                        "probability_15": p15,
                        "probability_30": p30,
                        "ev_value": ev_val,
                        "recommended_pick": bet_rec.get("pick_line"),
                        "recommended_odds": bet_rec.get("odds"),
                        "recommendation_action": bet_rec.get("action"),
                        "recommendation_summary": bet_rec.get("summary"),
                        "odds_source": bet_rec.get("source"),
                    }
                    stat_line = format_fb_stat_line(st_cache)

                if register_signal(state, p, sd, res, stat_line=stat_line, q_meta=q_meta):
                    diag["new_signals"] += 1
                    break

    for rec in state["signals"].values():
        if rec["sport"] == sport and rec["status"] == "pending" and rec["match_id"] not in seen:
            rec["missing_runs"] += 1
            if rec["missing_runs"] >= MISSING_RUNS_TO_SETTLE:
                settle(rec, rec["last_total"], state)

    for rec in state["signals"].values():
        if rec["sport"] == sport and rec.get("status") in ("won", "lost") and not rec.get("result_sent"):
            notify_result(state, rec)

    log(
        f"{sport}: {total_events} olay tarandı | pencere={diag['window_hits']} | "
        f"stat_elendi={diag['stat_filtered']} | skor_elendi={diag['score_filtered']} | "
        f"vip_elendi={diag['vip_filtered']} | oran_pas={diag['odds_pas']} | yeni_sinyal={diag['new_signals']}"
    )


# ------------------------------------------------------------------
# GERÇEK ORAN KAYDI, ORAN BANDI KIYASI & ROI RAPORU
# ------------------------------------------------------------------
def set_actual_odds(state, query, odds_val, line_label=None, status_override=None):
    q = str(query or "").strip().lower()
    odds = env_float_or_none(odds_val)
    if not q or odds is None:
        log("Kullanım: python sinyal_botu.py set_odds <maç_adı> <oran> [çizgi] [won|lost]")
        return False

    matches = [
        r for r in state.get("signals", {}).values()
        if q in str(r.get("match", "")).lower() or q in str(r.get("key", "")).lower()
    ]
    if not matches:
        log(f"Eşleşen sinyal bulunamadı: {query}")
        return False

    matches.sort(key=lambda r: r.get("created", ""), reverse=True)
    target = matches[0]
    target["actual_odds"] = round(odds, 2)
    target["has_live_odds"] = True
    if line_label:
        target["actual_line"] = str(line_label).strip()
    if status_override and str(status_override).strip().lower() in ("won", "lost"):
        target["status"] = str(status_override).strip().lower()
        target["result_sent"] = True
        record_signal_history(target, force=True)
    ref_prob = target.get("probability_30") or target.get("probability_15") or 65
    ev_val, _, _ = calculate_ev(ref_prob, target["actual_odds"])
    target["ev_value"] = ev_val
    log(
        f"Gerçek bülten kaydı güncellendi: {target['match']} | "
        f"Oran: {target['actual_odds']:.2f} | Çizgi: {target.get('actual_line') or '-'} | "
        f"Durum: {target.get('status')} | EV: {ev_val:+d}%"
    )
    return True


def _calc_strategy_roi_stats(recs, fallback_band):
    won = sum(1 for r in recs if r.get("status") == "won")
    lost = sum(1 for r in recs if r.get("status") == "lost")
    done = won + lost
    net_profit = 0.0
    total_staked = 0.0
    priced_count = 0
    for r in recs:
        if r.get("status") not in ("won", "lost"):
            continue
        used_odds = env_float_or_none(r.get("actual_odds"))
        if used_odds is None:
            continue
        priced_count += 1
        st_amt = float(r.get("stake_tl") or stake_tl())
        total_staked += st_amt
        net_profit += ((used_odds - 1.0) * st_amt) if r.get("status") == "won" else -st_amt
    roi_pct = (100.0 * net_profit / total_staked) if total_staked > 0 else 0.0
    return {
        "total": done,
        "won": won,
        "lost": lost,
        "priced": priced_count,
        "unpriced": max(0, done - priced_count),
        "roi_pct": roi_pct,
        "net_profit": net_profit,
    }


def roi_report(state):
    closed = [r for r in state.get("signals", {}).values() if r.get("status") in ("won", "lost")]
    total_sig = len(closed)
    total_won = sum(1 for r in closed if r.get("status") == "won")
    total_lost = sum(1 for r in closed if r.get("status") == "lost")
    priced_closed = [r for r in closed if env_float_or_none(r.get("actual_odds")) is not None]
    unpriced_cnt = total_sig - len(priced_closed)

    by_strat = {}
    for r in closed:
        by_strat.setdefault(r.get("strategy", "UNKNOWN"), []).append(r)

    overall_net = 0.0
    total_staked = 0.0
    strat_summaries = {}
    for sid, recs in by_strat.items():
        st_stats = _calc_strategy_roi_stats(recs, STRATS.get(sid, {}).get("band", [1.65, 2.15]))
        strat_summaries[sid] = st_stats
        overall_net += st_stats["net_profit"]
        total_staked += sum(
            float(r.get("stake_tl") or stake_tl())
            for r in recs
            if r.get("status") in ("won", "lost") and env_float_or_none(r.get("actual_odds")) is not None
        )

    overall_roi = (100.0 * overall_net / total_staked) if total_staked > 0 else 0.0

    if strat_summaries:
        best_sid = max(strat_summaries, key=lambda k: strat_summaries[k]["net_profit"])
        worst_sid = min(strat_summaries, key=lambda k: strat_summaries[k]["net_profit"])
        best_label = f"{STRATS.get(best_sid, {}).get('label', best_sid)} ({strat_summaries[best_sid]['net_profit']:+.0f} TL)"
        worst_label = f"{STRATS.get(worst_sid, {}).get('label', worst_sid)} ({strat_summaries[worst_sid]['net_profit']:+.0f} TL)"
    else:
        best_label = "-"
        worst_label = "-"

    lines = [
        "📈 ROI RAPORU",
        f"Toplam Sonuçlanan: {total_sig} (Oranlı: {len(priced_closed)} | Oransız: {unpriced_cnt})",
        f"Toplam Kazanan: {total_won}",
        f"Toplam Kaybeden: {total_lost}",
        f"Oranlı Kupon ROI %: {overall_roi:+.1f}%",
        f"Net Kar: {overall_net:+.0f} TL",
        f"En Karlı Strateji: {best_label}",
        f"En Zararlı Strateji: {worst_label}",
    ]
    text = "\n".join(lines)
    log(text)
    send_telegram(text)


def build_odds_bucket_lines(state):
    buckets = {
        "<1.65": [],
        "1.65-1.99": [],
        "2.00+": [],
        "NO_ODDS": [],
    }
    for r in state.get("signals", {}).values():
        if r.get("sport") != "football":
            continue
        b_key = get_odds_bucket(r.get("actual_odds"))
        buckets[b_key].append(r)

    if not any(buckets.values()):
        return []

    lines = ["", "📊 GERÇEK ORAN BANDI KIYASI"]
    labels = [
        ("<1.65", "<1.65 Düşük Oran Bant"),
        ("1.65-1.99", "1.65 - 1.99 Standart Bant"),
        ("2.00+", "2.00+ Yüksek Oran / Sürpriz"),
        ("NO_ODDS", "Oran Kaydı Yok (NO_ODDS)"),
    ]
    for key, title in labels:
        bucket = buckets[key]
        if not bucket and key in ("<1.65", "NO_ODDS"):
            continue
        won = sum(1 for r in bucket if r.get("status") == "won")
        lost = sum(1 for r in bucket if r.get("status") == "lost")
        pend = sum(1 for r in bucket if r.get("status") == "pending")
        done = won + lost
        profit = sum(
            _record_profit_tl(r)
            for r in bucket
            if r.get("status") in ("won", "lost")
        )
        rate = f"%{(100.0 * won / done):.0f}" if done else "-"
        lines.append(f"{title}: Tuttu {won} | Tutmadı {lost} | Bekleyen {pend} | İsabet {rate} | K/Z {profit:+.0f} TL")
    return lines


# ------------------------------------------------------------------
# ÖZET
# ------------------------------------------------------------------
def summary(state):
    lines = [f"GÜNLÜK ÖZET ({MODE.upper()} modu)", ""]
    by = {}
    for rec in state["signals"].values():
        by.setdefault(rec["strategy"], []).append(rec)
    if not by:
        lines.append("Henüz kayıtlı sinyal yok.")
    for sid in sorted(by):
        if HIDE_DISABLED_IN_SUMMARY and sid in DISABLED:
            continue
        recs = by[sid]
        label = STRATS.get(sid, {}).get("label", sid)
        won = sum(1 for r in recs if r["status"] == "won")
        lost = sum(1 for r in recs if r["status"] == "lost")
        pend = sum(1 for r in recs if r["status"] == "pending")
        done = won + lost
        band = recs[0]["band"]
        rate_val = (100.0 * won / done) if done else None
        rate = f"%{rate_val:.0f}" if rate_val is not None else "-"
        roi_st = _calc_strategy_roi_stats(recs, band)
        lines.append(f"{label}")
        if recs[0]["sport"] == "football":
            lines.append(
                f"  Toplam Sinyal {done} (Oranlı {roi_st['priced']}) | "
                f"Kazanan {won} | Kaybeden {lost} | Bekleyen {pend}"
            )
            lines.append(
                f"  İsabet {rate} (başa baş %{breakeven(band):.0f}) | "
                f"ROI {roi_st['roi_pct']:+.1f}% | Net Kar {roi_st['net_profit']:+.0f} TL"
            )
        else:
            lines.append(f"  Hipotez gerçekleşti {won} | Gerçekleşmedi {lost} | Bekleyen {pend}")
            lines.append(f"  Oran: %{rate.strip('%')} (bahis sonucu DEĞİL, çizgi bilinmiyor)"
                         if done else "  Henüz sonuç yok")
        if rate_val is not None and done >= 4 and rate_val < breakeven(band):
            lines.append(f"  Karne uyarısı: başa baş %{breakeven(band):.0f} altında.")
        elif 0 < done < 30:
            lines.append(f"  Örnek az ({done}); güvenmeyin.")
    lines.extend(build_odds_bucket_lines(state))
    send_telegram("\n".join(lines))


# ------------------------------------------------------------------
def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    state = load_state()
    momentum_store = load_momentum_store()
    if cmd == "summary":
        summary(state)
    elif cmd == "roi_report":
        roi_report(state)
    elif cmd == "odds_report":
        roi_report(state)
    elif cmd == "set_odds":
        q = sys.argv[2] if len(sys.argv) > 2 else ""
        o = sys.argv[3] if len(sys.argv) > 3 else ""
        l_txt = sys.argv[4] if len(sys.argv) > 4 else None
        st_ovr = sys.argv[5] if len(sys.argv) > 5 else None
        set_actual_odds(state, q, o, l_txt, st_ovr)
    elif cmd == "test":
        success = send_telegram("🤖 *Test Başarılı!* v4.4.0 aktif: Canlı oran API entegrasyonu, ÜST odaklı futbol & basketbol stratejileri ve ROI modülleri devrede.")
        if success:
            log("Test mesajı Telegram'a başarıyla gönderildi!")
        else:
            log("Test mesajı gönderilemedi!")
    else:
        active = [s for s in STRATS.values() if s["id"] not in DISABLED]
        log(f"Mod: {MODE} | VIP_ONLY: {VIP_ONLY} | Aktif strateji: {len(active)} | "
            f"Basketbol: {ENABLE_BASKETBALL} | Futbol: {ENABLE_FOOTBALL}")
        for sport, enabled in (("basketball", ENABLE_BASKETBALL), ("football", ENABLE_FOOTBALL)):
            pending = any(r["sport"] == sport and r["status"] == "pending"
                          for r in state["signals"].values())
            if enabled or pending:
                process_sport(state, sport, momentum_store=momentum_store)
                time.sleep(1)
    save_state(state)
    save_momentum_store(momentum_store)


if __name__ == "__main__":
    main()
