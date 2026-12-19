#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Canlı Sinyal Botu v4.7.0 - Futbol (2/4/5) + Basketbol (2/3) Pazar Disiplini,
Sıfır Oransız Bildirim, 1.70+ Hedef Bant, Yan Test Etiketi & Neon PNG Kart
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
ALLOW_FALLBACK_WITHOUT_LIVE_ODDS = os.getenv("ALLOW_FALLBACK_WITHOUT_LIVE_ODDS", "0") == "1"
REQUIRE_LIVE_ODDS_FOR_SIGNAL = os.getenv("REQUIRE_LIVE_ODDS_FOR_SIGNAL", "1") == "1"
ENABLE_SIDE_MARKET_TEST = os.getenv("ENABLE_SIDE_MARKET_TEST", "1") == "1"
MIN_TARGET_ODDS = env_num("MIN_TARGET_ODDS", 1.70, float)
MIN_EV_PCT = env_num("MIN_EV_PCT", 2.0, float)
MIN_TOTAL_XG = env_num("MIN_TOTAL_XG", 0.50, float)

MIN_OPEN_MATCH_XG = env_num("MIN_OPEN_MATCH_XG", 0.85, float)
MIN_OPEN_MATCH_ACTIVITY = env_num("MIN_OPEN_MATCH_ACTIVITY", 9, int)
MAX_GOAL_DIFF_FOR_MOMENTUM = env_num("MAX_GOAL_DIFF_FOR_MOMENTUM", 2, int)
MIN_IY1_00_SOT = env_num("MIN_IY1_00_SOT", 2, int)
MIN_IY1_00_ACTIVITY = env_num("MIN_IY1_00_ACTIVITY", 8, int)
MIN_KG_ACTIVITY = env_num("MIN_KG_ACTIVITY", 7, int)

# Futbol: 1/3/6 kapalı; Basketbol: Moneyline/Handikap/Seri/Oyuncu/Q4_YAKIN_UST kapalı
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
MISSING_RUNS_TO_SETTLE = 3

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

BB_Q1_LOW = env_num("BB_Q1_LOW", 40, int)
BB_Q2_MAX_POINTS = env_num("BB_Q2_MAX_POINTS", 18, int)
BB_HT_LOW = env_num("BB_HT_LOW", 78, int)
BB_Q3_MIN_TOTAL = env_num("BB_Q3_MIN_TOTAL", 112, int)

FB_IY1_00_MIN = env_num("FB_IY1_00_MIN", 18, int)
FB_IY1_00_MAX = env_num("FB_IY1_00_MAX", 29, int)
FB_OPEN_MIN_GOALS = env_num("FB_OPEN_MIN_GOALS", 2, int)
FB_OPEN_MIN_MIN = env_num("FB_OPEN_MIN_MIN", 22, int)
FB_OPEN_MAX_MIN = env_num("FB_OPEN_MAX_MIN", 52, int)
FB_KG_MIN = env_num("FB_KG_MIN", 48, int)
FB_KG_MAX = env_num("FB_KG_MAX", 64, int)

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
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, target_path)


def load_state():
    if STATE_PATH.exists():
        try:
            d = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                d.setdefault("signals", {})
                d.setdefault("skipped_no_odds", [])
                return d
        except Exception as exc:
            log(f"state.json okunamadı: {exc}")
    return {"signals": {}, "skipped_no_odds": []}


def save_state(state):
    _atomic_write_json(STATE_PATH, state)


def load_momentum_store():
    if MOMENTUM_PATH.exists():
        try:
            d = json.loads(MOMENTUM_PATH.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception as exc:
            log(f"momentum.json okunamadı: {exc}")
    return {}


def save_momentum_store(store):
    _atomic_write_json(MOMENTUM_PATH, store)


def record_skipped_no_odds(state, p, sd, reason):
    bucket = state.setdefault("skipped_no_odds", [])
    bucket.append({
        "ts": datetime.now(timezone.utc).isoformat(),
        "match_id": p.get("match_id"),
        "match": p.get("match"),
        "strategy": sd.get("id"),
        "reason": reason,
    })
    if len(bucket) > 500:
        del bucket[:-500]


def num(v):
    try:
        return int(str(v).strip())
    except (ValueError, TypeError):
        return None


def team_name(event, key):
    t = event.get(key)
    if isinstance(t, list) and t:
        t = t[0]
    return str(t.get("Nm", "?")).strip() if isinstance(t, dict) else "?"


def fetch(sport):
    for attempt in range(3):
        try:
            r = requests.get(
                URLS[sport],
                headers={"User-Agent": random.choice(USER_AGENTS), "Referer": "https://www.livescore.com/"},
                timeout=12,
            )
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            log(f"{sport}: istek hatası {exc} (deneme {attempt + 1})")
        time.sleep(2)
    return None


def fetch_fb_stats(eid):
    if not eid:
        return None
    try:
        r = requests.get(
            FB_STATS_URL.format(eid=eid),
            headers={"User-Agent": random.choice(USER_AGENTS), "Referer": "https://www.livescore.com/"},
            timeout=10,
        )
        if r.status_code != 200:
            return None
        stat_list = (r.json() or {}).get("Stat")
        if not isinstance(stat_list, list) or len(stat_list) < 2:
            return None
        t1, t2 = stat_list[0] or {}, stat_list[1] or {}
        xg1, xg2 = env_float_or_none(t1.get("Xg")), env_float_or_none(t2.get("Xg"))
        sot1, sot2 = num(t1.get("Shon")) or 0, num(t2.get("Shon")) or 0
        shof1, shof2 = num(t1.get("Shof")) or 0, num(t2.get("Shof")) or 0
        cos1, cos2 = num(t1.get("Cos")) or 0, num(t2.get("Cos")) or 0
        ycs1, ycs2 = num(t1.get("Ycs")) or 0, num(t2.get("Ycs")) or 0
        rcs1, rcs2 = num(t1.get("Rcs")) or 0, num(t2.get("Rcs")) or 0
        return {
            "xg_total": ((xg1 or 0.0) + (xg2 or 0.0)) if (xg1 is not None or xg2 is not None) else None,
            "sot1": sot1, "sot2": sot2,
            "shots1": sot1 + shof1, "shots2": sot2 + shof2,
            "sot_total": sot1 + sot2, "shots_total": sot1 + shof1 + sot2 + shof2,
            "corners_total": cos1 + cos2, "yc_total": ycs1 + ycs2, "rc_total": rcs1 + rcs2,
        }
    except Exception:
        return None


def format_fb_stat_line(st):
    if not st:
        return None
    parts = []
    if st.get("xg_total") is not None:
        parts.append(f"xG {st['xg_total']:.2f}")
    parts.append(f"Sut {st['sot_total']}/{st['shots_total']}")
    parts.append(f"Korner {st['corners_total']}")
    parts.append(f"Sari Kart {st['yc_total']}")
    if st.get("rc_total", 0) > 0:
        parts.append(f"Kirmizi {st['rc_total']}")
    return " | ".join(parts)


def _normalize_line_key(label):
    s = str(label or "").strip().lower().replace(",", ".").replace("üst", "ust")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(ust|alt)?", s)
    return f"{float(m.group(1)):.1f} {m.group(2) or 'ust'}" if m else s


def _is_market_open_entry(entry):
    if not isinstance(entry, dict):
        return False
    if entry.get("is_closed") is True or entry.get("closed") is True or entry.get("is_open") is False or entry.get("active") is False:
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
        return [sd.get("pick", "Açık Çeyrek / Toplam Üst"), "Takım Sayı Üst"]
    if sd.get("id") == "FB_KART_GERILIM_KIRILMA":
        return ["Kart Üst (4.5/5.5)", "Takım Gol Üst"]
    if sd.get("id") == "FB_KORNER_TEST":
        return ["Korner Üst", "Takım Gol Üst"]
    tot = int(p.get("total", 0) or 0)
    return ["KG Var", f"{tot + 1.5:.1f} Üst", f"{tot + 0.5:.1f} Üst"]


def _match_names_overlap(match_str, candidate_str):
    a, b = str(match_str or "").lower().strip(), str(candidate_str or "").lower().strip()
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    pa = [x.strip() for x in re.split(r"\s*-\s*|\s+vs\s+", a) if len(x.strip()) >= 3]
    pb = [x.strip() for x in re.split(r"\s*-\s*|\s+vs\s+", b) if len(x.strip()) >= 3]
    return len(pa) >= 2 and len(pb) >= 2 and ((pa[0] in b and pa[1] in b) or (pb[0] in a and pb[1] in a))


def _collect_from_json_rows(rows, p):
    m_low = str(p.get("match", "")).lower().strip()
    m_id, e_id = str(p.get("match_id", "")).strip(), str(p.get("eid", "")).strip()
    collected = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        r_mid = str(row.get("match_id") or row.get("eid") or row.get("id") or "").strip()
        r_match = str(row.get("match") or row.get("event") or f"{row.get('home_team','')} - {row.get('away_team','')}").lower().strip()
        if not ((r_mid and r_mid in {m_id, e_id}) or _match_names_overlap(m_low, r_match)):
            continue
        mkts = row.get("markets")
        if isinstance(mkts, dict):
            for k, v in mkts.items():
                if isinstance(v, dict):
                    collected[_normalize_line_key(k)] = {"label": str(k).strip(), "open": _is_market_open_entry(v), "odds": _extract_entry_odds(v)}
        elif isinstance(mkts, list):
            for v in mkts:
                if isinstance(v, dict) and (v.get("line") or v.get("market") or v.get("name")):
                    lbl = str(v.get("line") or v.get("market") or v.get("name")).strip()
                    collected[_normalize_line_key(lbl)] = {"label": lbl, "open": _is_market_open_entry(v), "odds": _extract_entry_odds(v)}
    return collected


def fetch_live_markets(p):
    collected = {}
    if LIVE_ODDS_URL:
        try:
            r = requests.get(LIVE_ODDS_URL, timeout=8)
            if r.status_code == 200:
                payload = r.json()
                rows = payload.get("odds") if isinstance(payload, dict) else payload
                if isinstance(rows, list):
                    collected.update(_collect_from_json_rows(rows, p))
        except Exception:
            pass
    if not collected and ODDS_API_KEY and ODDS_API_URL:
        try:
            sport_slug = "basketball" if p.get("sport") == "basketball" else "soccer"
            url = ODDS_API_URL.format(sport=sport_slug, eid=p.get("eid", ""))
            r = requests.get(url, params={"regions": ODDS_API_REGIONS, "markets": "totals", "apiKey": ODDS_API_KEY}, timeout=10)
            if r.status_code == 200:
                payload = r.json()
                rows = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), list) else (payload if isinstance(payload, list) else [])
                norm = []
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    title = item.get("match") or f"{item.get('home_team','')} - {item.get('away_team','')}".strip(" -")
                    m_out = []
                    for bk in (item.get("bookmakers") or []):
                        for mkt in (bk.get("markets") or []):
                            for oc in (mkt.get("outcomes") or []):
                                side = "Üst" if "over" in str(oc.get("name", "")).lower() else "Alt"
                                pt, pr = oc.get("point"), env_float_or_none(oc.get("price"))
                                if pt is not None and pr is not None:
                                    m_out.append({"line": f"{float(pt):.1f} {side}", "open": True, "odds": pr})
                    norm.append({"match_id": item.get("id"), "match": title, "markets": m_out})
                collected.update(_collect_from_json_rows(norm, p))
        except Exception:
            pass
    return collected


def calculate_ev(prob_pct, market_odds):
    prob = clamp((prob_pct or 50) / 100.0, 0.05, 0.98)
    odds = env_float_or_none(market_odds)
    if odds is None:
        return None
    return int(round(((prob * odds) - 1.0) * 100.0))


def resolve_market_decision(p, sd, prob_pct=65):
    band = sd.get("band") or (MIN_TARGET_ODDS, 2.30)
    min_o = max(float(band[0]), MIN_TARGET_ODDS)
    priority = _priority_lines_for_signal(p, sd)
    markets_map = fetch_live_markets(p)

    if markets_map:
        for cand in priority:
            entry = markets_map.get(_normalize_line_key(cand))
            if not entry or not entry.get("open") or entry.get("odds") is None:
                continue
            odds = float(entry["odds"])
            ev_val = calculate_ev(prob_pct, odds)
            if odds < min_o:
                return {"action": "PAS", "has_live_odds": True, "pick_line": entry["label"], "odds": round(odds, 2), "reason": f"Oran {odds:.2f} < {min_o:.2f}"}
            if ev_val is not None and ev_val < MIN_EV_PCT:
                return {"action": "PAS", "has_live_odds": True, "pick_line": entry["label"], "odds": round(odds, 2), "reason": f"EV {ev_val:+d}%"}
            return {"action": "OYNA", "has_live_odds": True, "pick_line": entry["label"], "odds": round(odds, 2), "reason": "Açık & değerli"}
        return {"action": "PAS", "has_live_odds": False, "pick_line": priority[0], "odds": None, "reason": "Hedef pazar kapalı/kilitli"}

    if REQUIRE_LIVE_ODDS_FOR_SIGNAL and not ALLOW_FALLBACK_WITHOUT_LIVE_ODDS:
        return {"action": "PAS", "has_live_odds": False, "pick_line": priority[0], "odds": None, "reason": "Canlı oran yok (sessiz PAS)"}
    return {"action": "RADAR", "has_live_odds": False, "pick_line": priority[0], "odds": None, "reason": "Fallback açık"}


def fake_pressure_filter(st):
    if not st:
        return False, None
    shots, corners, xg = st.get("shots_total", 0), st.get("corners_total", 0), st.get("xg_total")
    if xg is not None and ((shots >= 12 and xg <= 0.45) or (shots + corners >= 16 and xg <= 0.55)):
        return True, f"Sahte baskı (xG {xg:.2f})"
    return False, None


def update_momentum(store, p, st):
    mid = p.get("match_id")
    xg = round(float(st["xg_total"]), 2) if (st and st.get("xg_total") is not None) else 0.0
    shots = int((st or {}).get("shots_total", 0))
    corners = int((st or {}).get("corners_total", 0))
    prev = store.get(mid) if mid else None
    if isinstance(prev, dict):
        d_xg = max(0.0, xg - (env_float_or_none(prev.get("xg")) or 0.0))
        d_sh = max(0, shots - (num(prev.get("shots")) or 0))
        d_co = max(0, corners - (num(prev.get("corners")) or 0))
    else:
        d_xg, d_sh, d_co = min(0.45, xg * 0.35), min(4, shots // 3), min(2, corners // 3)
    score = int(round(clamp((d_xg * 95.0) + (d_sh * 11.0) + (d_co * 9.0) + min(18, (st or {}).get("sot_total", 0) * 3), 0, 100)))
    if mid:
        store[mid] = {"xg": xg, "shots": shots, "corners": corners, "momentum_score": score}
    return score


def goal_probability(p, st, mom=40):
    xg = (st or {}).get("xg_total")
    sot = (st or {}).get("sot_total", 0)
    shots = (st or {}).get("shots_total", 0)
    corners = (st or {}).get("corners_total", 0)
    minute = p.get("minute") or 35
    xg_val = xg if xg is not None else min(2.2, (shots * 0.08) + (sot * 0.14))
    rate = clamp((xg_val / max(minute, 15)) * 1.15 + (sot * 0.0022) + (corners * 0.0012) + ((mom - 50) * 0.00018), 0.006, 0.065)
    p15 = int(round(clamp((1.0 - ((1.0 - rate) ** 15)) * 100.0, 28, 92)))
    p30 = int(round(clamp((1.0 - ((1.0 - rate) ** 30)) * 100.0, max(p15 + 8, 45), 97)))
    return p15, p30


def calculate_signal_score(p, sd, st, mom=40):
    xg = (st or {}).get("xg_total")
    sot = (st or {}).get("sot_total", 0)
    corners = (st or {}).get("corners_total", 0)
    yc = (st or {}).get("yc_total", 0)
    rc = (st or {}).get("rc_total", 0)
    score = 55.0 + (10.0 if sd.get("id") in ("FB_KART_GERILIM_KIRILMA", "FB_UST_KADEME_KIRILMA", "FB_ACIK_MAC_DEVAM_GOL", "FB_KG_VAR_ACIK_MAC") else 0.0)
    if xg is not None:
        score += clamp((xg - 0.50) * 14.0, -6.0, 16.0)
    score += clamp(sot * 2.4, 0, 12) + clamp(corners * 1.1, 0, 8) + clamp(yc * 1.5 + rc * 5.0, 0, 10) + (mom - 50) * 0.16
    final = int(round(clamp(score, 0, 100)))
    badge = "VIP" if final >= 85 else ("NORMAL" if final >= 70 else "LOW")
    return final, badge


def passes_fb_stat_filter(p, sd, st):
    sid = sd.get("id")
    fake, reason = fake_pressure_filter(st)
    if fake:
        return False, reason
    if sid == "FB_KART_GERILIM_KIRILMA":
        if not ENABLE_SIDE_MARKET_TEST or not st:
            return False, "Kart test kapalı veya veri yok"
        tension = (st.get("yc_total", 0) * 2) + (st.get("rc_total", 0) * 5) + (st.get("corners_total", 0) // 2)
        return (True, None) if tension >= 6 else (False, f"Gerilim {tension}/6")
    if sid == "FB_KORNER_TEST":
        if not ENABLE_SIDE_MARKET_TEST or not st:
            return False, "Korner test kapalı veya veri yok"
        return (True, None) if (st.get("corners_total", 0) >= 7 and st.get("shots_total", 0) >= 9) else (False, "Korner/şut eşiği düşük")
    if sid == "FB_UST_KADEME_KIRILMA":
        return (True, None) if (st and (st.get("sot_total", 0) + st.get("corners_total", 0)) >= 11) else (False, "Üst kademe veri düşük")
    if sid == "FB_IY1_00_BASKI":
        return (True, None) if (st and st.get("sot_total", 0) >= MIN_IY1_00_SOT and (st.get("shots_total", 0) + st.get("corners_total", 0)) >= MIN_IY1_00_ACTIVITY) else (False, "0-0 baskı düşük")
    if sid == "FB_ACIK_MAC_DEVAM_GOL":
        if p.get("diff", 0) > MAX_GOAL_DIFF_FOR_MOMENTUM:
            return False, "Skor farkı yüksek"
        return (True, None) if (not ENABLE_STAT_FILTER or not st or (st.get("sot_total", 0) >= 2 and (st.get("shots_total", 0) + st.get("corners_total", 0)) >= MIN_OPEN_MATCH_ACTIVITY)) else (False, "İvme düşük")
    if sid == "FB_KG_VAR_ACIK_MAC":
        return (True, None) if (st and st.get("sot1", 0) >= 1 and st.get("sot2", 0) >= 1 and (st.get("shots_total", 0) + st.get("corners_total", 0)) >= MIN_KG_ACTIVITY) else (False, "KG üretimi düşük")
    return True, None


def iter_events(data, sport="football"):
    kw_set = ALLOWED_BASKETBALL_KEYWORDS if sport == "basketball" else ALLOWED_FOOTBALL_KEYWORDS
    for stage in (data or {}).get("Stages", []) or []:
        league = " ".join(x for x in (str(stage.get("Cnm", "")).strip(), str(stage.get("Snm", "")).strip()) if x)
        low = league.lower()
        if sport == "football" and any(b in low for b in BLOCKED_FOOTBALL_KEYWORDS):
            continue
        if kw_set and not any(k in low for k in kw_set):
            continue
        for ev in stage.get("Events", []) or []:
            if isinstance(ev, dict) and ev.get("Eid") is not None:
                yield league, ev


def send_telegram(text):
    if not TOKEN or not CHAT_ID:
        log("Telegram yok:\n" + text)
        return False
    for _ in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data={"chat_id": CHAT_ID, "text": text[:4000]}, timeout=12)
            if r.status_code == 200:
                return True
        except Exception as exc:
            log(f"Telegram hata: {exc}")
        time.sleep(2)
    return False


def send_telegram_photo(png_bytes):
    if not TOKEN or not CHAT_ID or not png_bytes:
        return False
    for _ in range(2):
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
                data={"chat_id": CHAT_ID},
                files={"photo": ("signal_card.png", io.BytesIO(png_bytes), "image/png")},
                timeout=15,
            )
            if r.status_code == 200:
                return True
        except Exception as exc:
            log(f"sendPhoto hata: {exc}")
        time.sleep(2)
    return False


def _load_font(size, bold=False):
    if not HAS_PIL:
        return None
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def stake_tl():
    return max(MIN_STAKE_TL, round(BANKROLL * STAKE_PCT / 100.0))


STRATS = {}
STRAT_ORDER = []


def strat(sid, sport, market_group, label, title, pick, band, is_test=False):
    def deco(fn):
        STRATS[sid] = dict(id=sid, sport=sport, market_group=market_group, label=label, title=title, pick=pick, band=band, fn=fn, is_test=is_test)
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
    return {
        "sport": "football", "eid": str(ev.get("Eid")), "match_id": f"fb_{ev.get('Eid')}",
        "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}",
        "league": league, "eps": eps, "minute": parse_fb_minute(eps),
        "ht": eps == "HT", "home": h, "away": a, "total": h + a,
        "diff": abs(h - a), "final": eps in FINAL_CODES,
    }


def fb_in(p, lo, hi, tol=1):
    m = p.get("minute")
    return m is not None and (lo - tol) <= m <= (hi + tol)


@strat("FB_KG_VAR_ACIK_MAC", "football", "2_GOL", "KG Var / Açık Maç",
       "OYNA: KG VAR", "KG Var", (MIN_TARGET_ODDS, 2.25))
def fb_kg_var(p):
    if fb_in(p, FB_KG_MIN, FB_KG_MAX) and p["total"] == 1:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}", "direction": "over", "base": 1, "n": 1, "ref": 0.0}
    return None


@strat("FB_UST_KADEME_KIRILMA", "football", "2_GOL", "Üst Kademe Gol",
       "OYNA: ÜST KADEME GOL", "Üst Hat (1.70+)", (MIN_TARGET_ODDS, 2.40))
def fb_ust_kademe(p):
    if fb_in(p, 30, 68) and p["total"] >= 1 and p["diff"] <= 2:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']} -> {p['total'] + 1.5:.1f} Üst", "direction": "over", "base": p["total"], "n": 1, "ref": 0.0}
    return None


@strat("FB_ACIK_MAC_DEVAM_GOL", "football", "5_ZAMAN", "Açık Maç Kırılım",
       "OYNA: ÜST KADEME GOL", "Üst Hat (1.70+)", (MIN_TARGET_ODDS, 2.25))
def fb_acik_mac(p):
    if fb_in(p, FB_OPEN_MIN_MIN, FB_OPEN_MAX_MIN) and p["total"] >= FB_OPEN_MIN_GOALS and p["diff"] <= MAX_GOAL_DIFF_FOR_MOMENTUM:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}", "direction": "over", "base": p["total"], "n": 1, "ref": 0.0}
    return None


@strat("FB_IY1_00_BASKI", "football", "5_ZAMAN", "0-0 Erken Kırılım",
       "OYNA: 0.5 ÜST", "0.5 Üst (1.70+)", (MIN_TARGET_ODDS, 2.25))
def fb_iy1_00(p):
    if fb_in(p, FB_IY1_00_MIN, FB_IY1_00_MAX) and p["total"] == 0:
        return {"detail": f"{p['minute']}' | Skor 0-0", "direction": "over", "base": 0, "n": 1, "ref": 0.0}
    return None


@strat("FB_KART_GERILIM_KIRILMA", "football", "4_TEST", "Sarı Kart Üst (Test)",
       "TEST: SARI KART ÜST", "Kart Üst (4.5/5.5)", (1.75, 2.50), is_test=True)
def fb_kart_test(p):
    if fb_in(p, 55, 82) and p["diff"] <= 1:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}", "direction": "over", "base": p["total"], "n": 1, "ref": 0.0}
    return None


@strat("FB_KORNER_TEST", "football", "4_TEST", "Korner Üst (Test)",
       "TEST: KORNER ÜST", "Korner Üst", (1.75, 2.40), is_test=True)
def fb_korner_test(p):
    if fb_in(p, 45, 78) and p["diff"] <= 2:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}", "direction": "over", "base": p["total"], "n": 1, "ref": 0.0}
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


@strat("BB_HT_DUSUK_UST", "basketball", "3_BB_PERIYOT", "Basketbol Yarı/Toplam Üst",
       "OYNA: YARI/TOPLAM ÜST", "Açık Sayı Üst", (MIN_TARGET_ODDS, 2.10))
def bb_ht(p):
    if p["ht"] and 0 < p["total"] <= BB_HT_LOW:
        return {"direction": "over", "base": p["total"], "n": 2, "ref": p["total"] / 2.0, "detail": f"HT | {p['total']} sayı"}
    return None


@strat("BB_Q1_DUSUK_UST", "basketball", "3_BB_PERIYOT", "Basketbol Q1 Kırılım",
       "OYNA: ÇEYREK/TOPLAM ÜST", "Açık Sayı Üst", (MIN_TARGET_ODDS, 2.10))
def bb_q1(p):
    q1 = p["q"][0]
    if p["period"] == 2 and q1 is not None and q1 <= BB_Q1_LOW and 0 <= p["total"] - q1 <= BB_Q2_MAX_POINTS:
        return {"direction": "over", "base": q1, "n": 3, "ref": float(q1), "detail": f"Q2 | Q1: {q1}"}
    return None


@strat("BB_Q2_PERIYOT_UST", "basketball", "3_BB_PERIYOT", "Basketbol Q2/Yarı Tempo",
       "OYNA: YARI ALT/ÜST", "Açık Sayı Üst", (MIN_TARGET_ODDS, 2.10))
def bb_q2_period(p):
    q1, q2 = p["q"][0], p["q"][1]
    if p["period"] == 3 and q1 is not None and q2 is not None and (q1 + q2) <= BB_HT_LOW:
        return {"direction": "over", "base": p["total"], "n": 2, "ref": p["total"] / 2.0, "detail": f"Q3 Başlangıç | İY: {q1 + q2} sayı"}
    return None


@strat("BB_TAKIM_TEMPO_UST", "basketball", "2_BB_SAYI", "Basketbol Takım/Toplam Sayı",
       "OYNA: TAKIM/TOPLAM ÜST", "Takım Sayı Üst", (MIN_TARGET_ODDS, 2.15))
def bb_team_tempo(p):
    if p["period"] == 3 and p["total"] >= BB_Q3_MIN_TOTAL and p["diff"] <= 8:
        return {"direction": "over", "base": p["total"], "n": 2, "ref": p["total"] / 2.0, "detail": f"Q3 | Skor {p['home']}-{p['away']} (fark {p['diff']})"}
    return None


def match_already_has_signal(state, match_id):
    return any(r.get("match_id") == match_id and (r.get("status") == "pending" or r.get("sent") is True) for r in state.get("signals", {}).values())


def build_card_png(p, sd, res, dec, stat_line=None):
    if not (HAS_PIL and ENABLE_PNG_CARD):
        return None
    try:
        w, h = 900, 1000
        accent = (255, 198, 46) if sd.get("is_test") else (46, 255, 118)
        img = Image.new("RGB", (w, h), (7, 11, 10))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((24, 24, w - 24, h - 24), 40, fill=(14, 21, 18), outline=accent, width=6)
        draw.text((70, 90), "CANLI MAC TAKIP BOTU V4.7", fill=accent, font=_load_font(28, True))
        draw.text((70, 180), p["match"][:42], fill=(244, 248, 246), font=_load_font(40, True))
        draw.text((70, 260), res["detail"][:60], fill=(166, 180, 173), font=_load_font(28, True))
        draw.text((70, 380), f"{sd['title']} -> {dec['pick_line']}", fill=(244, 248, 246), font=_load_font(34, True))
        odds_txt = f"{dec['odds']:.2f}" if dec.get("odds") else "ONAYLI"
        draw.text((70, 470), f"Hedef Oran: {odds_txt} (Min {MIN_TARGET_ODDS:.2f})", fill=accent, font=_load_font(30, True))
        draw.text((70, 560), f"Tutar: {stake_tl()} TL (Sabit Taban)", fill=(244, 248, 246), font=_load_font(30, True))
        if stat_line:
            draw.text((70, 660), stat_line[:65], fill=(166, 180, 173), font=_load_font(24, False))
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception:
        return None


def dispatch_telegram(p, sd, res, dec, stat_line=None):
    icon = "⚽" if p["sport"] == "football" else "🏀"
    odds_txt = f"{dec['odds']:.2f}" if dec.get("odds") else f"{MIN_TARGET_ODDS:.2f}+"
    msg = (
        f"🚨 {sd['title']}\n"
        f"{icon} {p['match']} ({p.get('league','')})\n"
        f"⏱ {res['detail']}\n"
        f"🎯 OYNA: {dec['pick_line']} @ {odds_txt}\n"
        f"💰 Tutar: {stake_tl()} TL | Kapalıysa veya <{MIN_TARGET_ODDS:.2f} ise PAS"
        + (f"\n📈 {stat_line}" if stat_line else "")
    )
    png = build_card_png(p, sd, res, dec, stat_line=stat_line)
    return send_telegram_photo(png) if png else send_telegram(msg)


def register_signal(state, p, sd, res, dec, stat_line=None):
    key = f"{p['match_id']}|{sd['id']}"
    if key in state["signals"] or match_already_has_signal(state, p["match_id"]):
        return False
    rec = {
        "key": key, "sport": p["sport"], "market_group": sd["market_group"], "is_test": sd.get("is_test", False),
        "match_id": p["match_id"], "match": p["match"], "league": p["league"], "strategy": sd["id"],
        "pick": dec["pick_line"], "band": list(sd["band"]), "created": datetime.now(timezone.utc).isoformat(),
        "status": "pending", "missing_runs": 0, "last_total": p["total"], "sent": False, "result_sent": False,
        "history_logged": False, "direction": res["direction"], "base": res["base"], "n": res["n"], "ref": res["ref"],
        "signal_score": f"{p['home']}-{p['away']}", "last_score": f"{p['home']}-{p['away']}",
        "stake_tl": stake_tl(), "actual_odds": dec.get("odds"), "actual_line": dec["pick_line"],
    }
    state["signals"][key] = rec
    if MODE == "live":
        sent_cnt = sum(1 for r in state["signals"].values() if r["match_id"] == p["match_id"] and r.get("sent"))
        if sent_cnt < MAX_LIVE_PER_MATCH:
            rec["sent"] = dispatch_telegram(p, sd, res, dec, stat_line=stat_line)
    return True


def record_history(rec):
    if rec.get("history_logged") or rec.get("status") not in ("won", "lost"):
        return
    odds = env_float_or_none(rec.get("actual_odds"))
    st_amt = float(rec.get("stake_tl") or stake_tl())
    profit = 0.0 if odds is None else round(((odds - 1.0) * st_amt) if rec.get("status") == "won" else -st_amt, 2)
    exists = HISTORY_CSV_PATH.exists()
    with HISTORY_CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not exists:
            w.writerow(["date", "match", "group", "strategy", "score", "odds", "result", "profit"])
        w.writerow([datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), rec.get("match", ""), rec.get("market_group", ""), rec.get("strategy", ""), f"{rec.get('signal_score','-')}->{rec.get('last_score','-')}", f"{odds:.2f}" if odds else "NO_ODDS", rec.get("status", ""), f"{profit:+.2f}"])
    rec["history_logged"] = True


def settle(rec, final_total, state):
    if rec.get("status") in ("won", "lost", "void"):
        return
    rec["final_total"] = final_total
    avg = (final_total - rec.get("base", 0)) / max(rec.get("n", 1), 1)
    ok = avg > rec.get("ref", 0.0) if rec.get("direction") == "over" else avg < rec.get("ref", 0.0)
    rec["status"] = "won" if ok else "lost"
    record_history(rec)
    if SEND_RESULTS != "off" and not rec.get("result_sent") and (MODE != "live" or rec.get("sent")):
        tag = "✅✅ TUTTU ✅✅" if ok else "❌❌ TUTMADI ❌❌"
        icon = "⚽" if rec["sport"] == "football" else "🏀"
        if send_telegram(f"{tag}\n{icon} {rec['match']}\n🏷 {rec['strategy']} ({rec.get('market_group','')})\n📊 {rec.get('signal_score','-')} ➜ {rec.get('last_score','-')}"):
            rec["result_sent"] = True


def process_sport(state, sport, momentum_store):
    data = fetch(sport)
    if data is None:
        log(f"{sport}: veri alınamadı")
        return
    parser = parse_basketball if sport == "basketball" else parse_football
    enabled = ENABLE_BASKETBALL if sport == "basketball" else ENABLE_FOOTBALL
    sdefs = [STRATS[sid] for sid in STRAT_ORDER if STRATS[sid]["sport"] == sport and sid not in DISABLED]
    seen = set()
    skipped_no_odds = 0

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
            st_cache, st_fetched = None, False
            for sd in sdefs:
                res = sd["fn"](p)
                if not res:
                    continue
                stat_line = None
                prob_ref = 65
                if sport == "football":
                    if not st_fetched:
                        st_cache = fetch_fb_stats(p.get("eid"))
                        st_fetched = True
                    ok, _ = passes_fb_stat_filter(p, sd, st_cache)
                    if not ok:
                        continue
                    mom = update_momentum(momentum_store, p, st_cache)
                    score, tier = calculate_signal_score(p, sd, st_cache, mom=mom)
                    if score < 70 or (VIP_ONLY and tier != "VIP"):
                        continue
                    _, prob_ref = goal_probability(p, st_cache, mom=mom)
                    stat_line = format_fb_stat_line(st_cache)

                dec = resolve_market_decision(p, sd, prob_pct=prob_ref)
                if dec.get("action") == "PAS":
                    skipped_no_odds += 1
                    record_skipped_no_odds(state, p, sd, dec.get("reason", "PAS"))
                    continue

                if register_signal(state, p, sd, res, dec, stat_line=stat_line):
                    break

    for rec in state["signals"].values():
        if rec["sport"] == sport and rec["status"] == "pending" and rec["match_id"] not in seen:
            rec["missing_runs"] += 1
            if rec["missing_runs"] >= MISSING_RUNS_TO_SETTLE:
                settle(rec, rec["last_total"], state)

    log(f"{sport}: sessiz_elenen={skipped_no_odds}")


def summary(state):
    lines = [f"GÜNLÜK ÖZET (v4.7.0 | {MODE.upper()} | Min {MIN_TARGET_ODDS:.2f})", ""]
    by = {}
    for rec in state.get("signals", {}).values():
        by.setdefault(rec["strategy"], []).append(rec)
    for sid in sorted(by):
        if HIDE_DISABLED_IN_SUMMARY and sid in DISABLED:
            continue
        recs = by[sid]
        w = sum(1 for r in recs if r["status"] == "won")
        l = sum(1 for r in recs if r["status"] == "lost")
        done = w + l
        rate = f"%{(100 * w / done):.0f}" if done else "-"
        tag = " [TEST]" if STRATS.get(sid, {}).get("is_test") else ""
        lines.append(f"{STRATS.get(sid, {}).get('label', sid)}{tag}: {w}✅ / {l}❌ ({rate})")
    lines.append(f"\nSessiz Elenen (Oran/Kilit): {len(state.get('skipped_no_odds', []))}")
    send_telegram("\n".join(lines))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    state = load_state()
    momentum_store = load_momentum_store()
    if cmd == "summary":
        summary(state)
    elif cmd == "test":
        send_telegram("🤖 v4.7.0 aktif: Futbol (2/4/5) + Basketbol (2/3) pazar disiplini ve 1.70+ bant devrede.")
    else:
        for sport, enabled in (("basketball", ENABLE_BASKETBALL), ("football", ENABLE_FOOTBALL)):
            if enabled or any(r["sport"] == sport and r["status"] == "pending" for r in state["signals"].values()):
                process_sport(state, sport, momentum_store)
                time.sleep(1)
    save_state(state)
    save_momentum_store(momentum_store)


if __name__ == "__main__":
    main()
