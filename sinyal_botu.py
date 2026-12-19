#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Canlı Sinyal Botu v5.0.0
- Gerçek hat takibi: sinyal anında seçilen pazar (hat/KG/kart/korner) kaydedilir,
  sonuç O pazara göre hesaplanır (eski "kalan maçta 1 gol" vekili kaldırıldı).
- Pazar anahtarları ayrıştırıldı (toplam / kg / kart / korner / takım karışmaz).
- Olasılık modeli: futbolda Poisson, basketbolda tempo+normal dağılım (sabit %65 yok).
- Void/iptal, uzatma (AET) ve kaybolan maç için güvenli kapanış (unknown / estimated).
- Dinamik kasa, doğru stake, ROI özeti. xG parse hatası (0.xx değerleri) düzeltildi.
NOT: Olasılıklar kaba tahmindir. Gerçek üstünlük ancak 300+ gerçek oranlı sinyalle ölçülür.
"""
import csv
import io
import json
import math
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

VERSION = "5.0.0"
BASE = Path(__file__).resolve().parent
STATE_PATH = BASE / "state.json"
MOMENTUM_PATH = BASE / "momentum.json"
HISTORY_CSV_PATH = BASE / "signal_history_v2.csv"

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
LIVE_ODDS_URL = os.getenv("LIVE_ODDS_URL", "").strip()
ODDS_API_KEY = os.getenv("ODDS_API_KEY", "").strip()
ODDS_API_URL = os.getenv("ODDS_API_URL", "").strip()
ODDS_API_REGIONS = (os.getenv("ODDS_API_REGIONS", "eu,uk") or "eu,uk").strip()
ODDS_BOOKMAKER = os.getenv("ODDS_BOOKMAKER", "").strip().lower()


def env_num(name, default, cast=float):
    try:
        return cast(os.getenv(name, "").strip() or default)
    except ValueError:
        return cast(default)


def parse_float(v):
    """Genel sayı parse (xG gibi 1'den küçük değerler dahil)."""
    try:
        if v is None or str(v).strip() == "":
            return None
        return float(str(v).replace(",", ".").strip())
    except (ValueError, TypeError):
        return None


def odds_value(v):
    """Oran parse: sadece > 1.0 değerler geçerli."""
    x = parse_float(v)
    return x if (x is not None and x > 1.0) else None


def clamp(val, lo, hi):
    return max(lo, min(hi, val))


MODE = (os.getenv("BOT_MODE", "live") or "live").strip().lower()
BANKROLL = env_num("BANKROLL_TL", 2000)
STAKE_PCT = env_num("STAKE_PCT", 1.0)
MIN_STAKE_TL = env_num("MIN_STAKE_TL", 0, int)
VIP_ONLY = os.getenv("VIP_ONLY", "0") == "1"
ENABLE_BASKETBALL = os.getenv("ENABLE_BASKETBALL", "1") == "1"
ENABLE_FOOTBALL = os.getenv("ENABLE_FOOTBALL", "1") == "1"
ENABLE_STAT_FILTER = os.getenv("ENABLE_STAT_FILTER", "1") == "1"
ENABLE_PNG_CARD = os.getenv("ENABLE_PNG_CARD", "1") == "1"
ALLOW_FALLBACK_WITHOUT_LIVE_ODDS = os.getenv("ALLOW_FALLBACK_WITHOUT_LIVE_ODDS", "0") == "1"
REQUIRE_LIVE_ODDS_FOR_SIGNAL = os.getenv("REQUIRE_LIVE_ODDS_FOR_SIGNAL", "1") == "1"
ENABLE_SIDE_MARKET_TEST = os.getenv("ENABLE_SIDE_MARKET_TEST", "1") == "1"
MIN_TARGET_ODDS = env_num("MIN_TARGET_ODDS", 1.70, float)
MIN_EV_PCT = env_num("MIN_EV_PCT", 2.0, float)
MIN_SIGNAL_SCORE = env_num("MIN_SIGNAL_SCORE", 70, int)

MIN_OPEN_MATCH_ACTIVITY = env_num("MIN_OPEN_MATCH_ACTIVITY", 9, int)
MAX_GOAL_DIFF_FOR_MOMENTUM = env_num("MAX_GOAL_DIFF_FOR_MOMENTUM", 2, int)
MIN_IY1_00_SOT = env_num("MIN_IY1_00_SOT", 2, int)
MIN_IY1_00_ACTIVITY = env_num("MIN_IY1_00_ACTIVITY", 8, int)
MIN_KG_ACTIVITY = env_num("MIN_KG_ACTIVITY", 7, int)

DEFAULT_DISABLED = {
    "FB_COK_GOLLU_ERKEN", "FB_SURPRIZ_200_PLUS", "FB_IY2_00", "FB_TEK_FARK_70",
    "FB_GERIDEN_FARK2", "OZEL_FB_BASKI_SIKISMA", "BB_Q4_FARK_ALT",
    "OZEL_BB_BENCH_COKUS", "BB_TEMPO_DUSUSU_ALT", "BB_Q4_YAKIN_UST",
}
ENV_DISABLED = {x.strip().upper() for x in os.getenv("DISABLE_STRATEGIES", "").split(",") if x.strip()}
DISABLED = DEFAULT_DISABLED | ENV_DISABLED

SEND_RESULTS = (os.getenv("SEND_RESULTS", "on") or "on").strip().lower()
HIDE_DISABLED_IN_SUMMARY = os.getenv("HIDE_DISABLED_IN_SUMMARY", "1") == "1"

# Kaybolan maç yönetimi
MISSING_SETTLE_MIN = env_num("MISSING_SETTLE_MIN", 25, int)    # feed'den kaybolma süresi (dk)
UNKNOWN_AFTER_MIN = env_num("UNKNOWN_AFTER_MIN", 150, int)     # bu süreden sonra "unknown"
LATE_REM_MIN = env_num("LATE_REM_MIN", 3, int)                 # kalan süre <= bu ise "geç"
EARLY_WIN_CONFIRMS = env_num("EARLY_WIN_CONFIRMS", 2, int)     # erken TUTTU için ardışık gözlem

CLOSED_MARKET_TOKENS = {"CLOSED", "SUSPENDED", "LOCKED", "PASSIVE", "INACTIVE", "KAPALI", "FALSE", "0"}

default_football_keywords = (
    "super lig,süper lig,premier league,la liga,serie a,bundesliga,ligue 1,"
    "champions league,europa league,conference league,eredivisie,liga portugal,"
    "super league greece,pro league"
)
ALLOWED_FOOTBALL_KEYWORDS = {x.strip().lower() for x in os.getenv("ALLOWED_FOOTBALL_KEYWORDS", default_football_keywords).split(",") if x.strip()}
default_blocked_football_keywords = (
    "ghana,nigeria,kenya,tanzania,uganda,zambia,ethiopia,rwanda,reserve,reserves,u19,u21,u23,youth,women,fem"
)
BLOCKED_FOOTBALL_KEYWORDS = {x.strip().lower() for x in os.getenv("BLOCKED_FOOTBALL_KEYWORDS", default_blocked_football_keywords).split(",") if x.strip()}
default_basketball_keywords = "euroleague,eurocup,champions league,nba,bsl,super lig,süper lig,acb,serie a,bundesliga,pro a,aba,vtb,tbl"
ALLOWED_BASKETBALL_KEYWORDS = {x.strip().lower() for x in os.getenv("ALLOWED_BASKETBALL_KEYWORDS", default_basketball_keywords).split(",") if x.strip()}

BB_Q1_LOW = env_num("BB_Q1_LOW", 40, int)
BB_Q2_MAX_POINTS = env_num("BB_Q2_MAX_POINTS", 18, int)
BB_HT_LOW = env_num("BB_HT_LOW", 78, int)
BB_Q3_MIN_TOTAL = env_num("BB_Q3_MIN_TOTAL", 112, int)
BB_Q3_MAX_CUR = env_num("BB_Q3_MAX_CUR", 20, int)        # Q3 içinde en çok bu kadar sayı atılmışsa (erken Q3)
BB_Q3_START_MAX = env_num("BB_Q3_START_MAX", 12, int)    # Q3 başı kontrolü
BB_BASE_PPM = env_num("BB_BASE_PPM", 4.0, float)         # dakika başı toplam sayı (FIBA/Euroleague)
BB_BASE_PPM_NBA = env_num("BB_BASE_PPM_NBA", 4.7, float)
BB_SD_PER_SQRT_MIN = env_num("BB_SD_PER_SQRT_MIN", 2.2, float)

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
EXTRA_TIME_CODES = {"AET", "AP", "AFTER ET", "AFTER PEN"}
VOID_PREFIXES = ("POSTP", "CANC", "ABAN", "ABND", "SUSP", "WO", "W.O")


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def now_utc():
    return datetime.now(timezone.utc)


def is_void_eps(eps):
    e = str(eps or "").upper().strip()
    return any(e.startswith(v) for v in VOID_PREFIXES)


# ----------------------------------------------------------------------------
# Durum dosyaları
# ----------------------------------------------------------------------------
def _atomic_write_json(target_path: Path, payload):
    tmp_path = target_path.with_name(f"{target_path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, target_path)


def load_state():
    state = {"signals": {}, "skipped_no_odds": [], "bankroll": float(BANKROLL)}
    if STATE_PATH.exists():
        try:
            d = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                state.update(d)
        except Exception as exc:
            log(f"state.json okunamadı: {exc}")
    state.setdefault("signals", {})
    state.setdefault("skipped_no_odds", [])
    state.setdefault("bankroll", float(BANKROLL))
    # Eski sürümden kalan, gerçek pazarı olmayan bekleyen kayıtları kapat
    for rec in state["signals"].values():
        if "market" not in rec and rec.get("status") == "pending":
            rec["status"] = "legacy"
    return state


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
    cutoff = time.time() - 6 * 3600
    pruned = {k: v for k, v in store.items() if isinstance(v, dict) and v.get("ts", 0) >= cutoff}
    _atomic_write_json(MOMENTUM_PATH, pruned)


def prune_state(state):
    cutoff = now_utc().timestamp() - 30 * 86400
    drop = []
    for k, rec in state["signals"].items():
        if rec.get("status") == "pending":
            continue
        try:
            ts = datetime.fromisoformat(rec.get("created")).timestamp()
        except Exception:
            ts = cutoff + 1
        if ts < cutoff:
            drop.append(k)
    for k in drop:
        del state["signals"][k]


def record_skipped_no_odds(state, p, sd, reason):
    bucket = state.setdefault("skipped_no_odds", [])
    bucket.append({"ts": now_utc().isoformat(), "match_id": p.get("match_id"), "match": p.get("match"),
                   "strategy": sd.get("id"), "reason": reason})
    if len(bucket) > 500:
        del bucket[:-500]


def stake_tl(state):
    raw = round(float(state.get("bankroll", BANKROLL)) * STAKE_PCT / 100.0)
    return max(raw, MIN_STAKE_TL, 1)


# ----------------------------------------------------------------------------
# Veri çekme
# ----------------------------------------------------------------------------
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
            r = requests.get(URLS[sport], headers={"User-Agent": random.choice(USER_AGENTS), "Referer": "https://www.livescore.com/"}, timeout=12)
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
        r = requests.get(FB_STATS_URL.format(eid=eid), headers={"User-Agent": random.choice(USER_AGENTS), "Referer": "https://www.livescore.com/"}, timeout=10)
        if r.status_code != 200:
            return None
        stat_list = (r.json() or {}).get("Stat")
        if not isinstance(stat_list, list) or len(stat_list) < 2:
            return None
        t1, t2 = stat_list[0] or {}, stat_list[1] or {}
        xg1, xg2 = parse_float(t1.get("Xg")), parse_float(t2.get("Xg"))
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


# ----------------------------------------------------------------------------
# Pazar ayrıştırma ve oran feed'i
# ----------------------------------------------------------------------------
_TR = str.maketrans("üıçşğö", "uicsgo")


def parse_market_label(label):
    """Etiketten (kind, line, side) çıkarır. kind: toplam|kg|kart|korner|takim"""
    low = str(label or "").replace("İ", "i").lower().translate(_TR).replace(",", ".").strip()
    if re.search(r"\bkg\b|btts|karsilikli|both teams", low):
        kind = "kg"
    elif re.search(r"kart|card", low):
        kind = "kart"
    elif re.search(r"korner|corner", low):
        kind = "korner"
    elif re.search(r"takim|team", low):
        kind = "takim"
    else:
        kind = "toplam"
    m = re.search(r"(\d+(?:\.\d+)?)", low)
    line = float(m.group(1)) if m else None
    if re.search(r"\b(yok|no)\b|\bnot\b", low):
        side = "yok"
    elif re.search(r"\b(var|yes)\b", low):
        side = "var"
    elif re.search(r"\b(alt|under)\b", low):
        side = "alt"
    elif re.search(r"ust|over", low):
        side = "ust"
    else:
        side = "ust" if line is not None else None
    return kind, line, side


def market_key(kind, line, side):
    return f"{kind}:{'' if line is None else format(float(line), '.1f')}:{side}"


def market_label(m):
    k, line = m["kind"], m.get("line")
    if k == "kg":
        return "KG Var"
    ln = f"{float(line):.1f}"
    if k == "kart":
        return f"Kart {ln} Üst"
    if k == "korner":
        return f"Korner {ln} Üst"
    return f"{ln} Üst"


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
        v = odds_value(entry.get(k))
        if v is not None:
            return round(v, 2)
    return None


def _make_entry(label, v):
    kind, line, side = parse_market_label(label)
    if line is None and kind != "kg":
        return None
    return market_key(kind, line, side), {"label": str(label).strip(), "kind": kind, "line": line, "side": side,
                                           "open": _is_market_open_entry(v), "odds": _extract_entry_odds(v)}


def _label_from_list_entry(v):
    name = str(v.get("market") or v.get("name") or "").strip()
    line = str(v.get("line") or "").strip()
    hint = name if re.search(r"kart|card|korner|corner|takım|takim|team|\bkg\b|btts", name.lower()) else ""
    return f"{hint} {line}".strip() if line else name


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
        r_match = str(row.get("match") or row.get("event") or f"{row.get('home_team', '')} - {row.get('away_team', '')}").lower().strip()
        if not ((r_mid and r_mid in {m_id, e_id}) or _match_names_overlap(m_low, r_match)):
            continue
        mkts = row.get("markets")
        items = []
        if isinstance(mkts, dict):
            items = [(k, v) for k, v in mkts.items() if isinstance(v, dict)]
        elif isinstance(mkts, list):
            items = [(_label_from_list_entry(v), v) for v in mkts if isinstance(v, dict) and (v.get("line") or v.get("market") or v.get("name"))]
        for label, v in items:
            made = _make_entry(label, v)
            if made:
                collected[made[0]] = made[1]
    return collected


_FEED_CACHE = {}


def _get_json_cached(url, params=None, timeout=8, ttl=8):
    key = (url, json.dumps(params or {}, sort_keys=True))
    hit = _FEED_CACHE.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        r = requests.get(url, params=params, timeout=timeout)
        data = r.json() if r.status_code == 200 else None
    except Exception:
        data = None
    _FEED_CACHE[key] = (time.time(), data)
    return data


def fetch_live_markets(p):
    collected = {}
    if LIVE_ODDS_URL:
        payload = _get_json_cached(LIVE_ODDS_URL)
        rows = payload.get("odds") if isinstance(payload, dict) else payload
        if isinstance(rows, list):
            collected.update(_collect_from_json_rows(rows, p))
    if not collected and ODDS_API_KEY and ODDS_API_URL:
        sport_slug = "basketball" if p.get("sport") == "basketball" else "soccer"
        url = ODDS_API_URL.format(sport=sport_slug, eid=p.get("eid", ""))
        payload = _get_json_cached(url, params={"regions": ODDS_API_REGIONS, "markets": "totals", "apiKey": ODDS_API_KEY}, timeout=10)
        rows = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), list) else (payload if isinstance(payload, list) else [])
        norm = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            title = item.get("match") or f"{item.get('home_team', '')} - {item.get('away_team', '')}".strip(" -")
            books = item.get("bookmakers") or []
            if ODDS_BOOKMAKER:
                books = [b for b in books if ODDS_BOOKMAKER in str(b.get("key", "")).lower() or ODDS_BOOKMAKER in str(b.get("title", "")).lower()]
            books = books[:1]  # tek kitapçı: farklı kitapçıların en iyi oranını karıştırma
            m_out = []
            for bk in books:
                for mkt in (bk.get("markets") or []):
                    for oc in (mkt.get("outcomes") or []):
                        side = "Üst" if "over" in str(oc.get("name", "")).lower() else "Alt"
                        pt, pr = oc.get("point"), odds_value(oc.get("price"))
                        if pt is not None and pr is not None:
                            m_out.append({"line": f"{float(pt):.1f} {side}", "open": True, "odds": pr})
            norm.append({"match_id": item.get("id"), "match": title, "markets": m_out})
        collected.update(_collect_from_json_rows(norm, p))
    return collected


# ----------------------------------------------------------------------------
# Olasılık modeli (kaba tahmin; filtre amaçlı)
# ----------------------------------------------------------------------------
def poisson_tail(lam, k):
    """P(X >= k), X ~ Poisson(lam)"""
    if k <= 0:
        return 1.0
    term = math.exp(-lam)
    s = 0.0
    for i in range(k):
        s += term
        term *= lam / (i + 1)
    return max(0.0, 1.0 - s)


def normal_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def goal_rate(p, st, mom=40):
    xg = (st or {}).get("xg_total")
    sot = (st or {}).get("sot_total", 0)
    shots = (st or {}).get("shots_total", 0)
    corners = (st or {}).get("corners_total", 0)
    minute = p.get("minute") or 35
    xg_val = xg if xg is not None else min(2.2, (shots * 0.08) + (sot * 0.14))
    return clamp((xg_val / max(minute, 15)) * 1.15 + (sot * 0.0022) + (corners * 0.0012) + ((mom - 50) * 0.00018), 0.006, 0.065)


def bb_clock(p):
    """(geçen_dk, kalan_dk, baz_tempo) ya da None"""
    nba = "nba" in str(p.get("league", "")).lower()
    lq = 12.0 if nba else 10.0
    total_min = lq * 4
    base = BB_BASE_PPM_NBA if nba else BB_BASE_PPM
    per = p.get("period")
    if p.get("ht"):
        el = 2 * lq
    elif per is None:
        return None
    elif per >= 5:
        return total_min, 2.5, base
    else:
        cur = p.get("cur_q")
        cur_min = lq / 2 if cur is None else clamp(cur / base, 0.5, lq - 0.5)
        el = (per - 1) * lq + cur_min
    return el, max(total_min - el, 1.0), base


def bb_prob_over(p, line):
    clk = bb_clock(p)
    if not clk:
        return 50.0
    el, rem, base = clk
    ppm = (p["total"] + base * 8.0) / (el + 8.0)  # gözlenen tempo + baz tempoya çekim
    exp_rem = rem * ppm
    sd = BB_SD_PER_SQRT_MIN * math.sqrt(max(rem, 1.0))
    z = (line - p["total"] - exp_rem) / sd
    return clamp((1.0 - normal_cdf(z)) * 100.0, 2, 97)


def estimate_prob(p, st, mom, kind, line):
    if p["sport"] == "basketball":
        return bb_prob_over(p, line)
    minute = p.get("minute") or 45
    rem = max(93 - minute, 3)
    if kind == "toplam":
        lam = goal_rate(p, st, mom) * rem
        prob = poisson_tail(lam, int(math.floor(line)) + 1 - p["total"])
    elif kind == "kg":
        lam = goal_rate(p, st, mom) * rem
        prob = 1.0 - math.exp(-lam * 0.5)  # golsüz kalan takımın atma ihtimali (kaba)
    elif kind == "kart":
        cards = (st or {}).get("yc_total", 0) + (st or {}).get("rc_total", 0)
        rate = (cards + 0.045 * 15) / (minute + 15)
        prob = poisson_tail(rate * rem, int(math.floor(line)) + 1 - cards)
    elif kind == "korner":
        corners = (st or {}).get("corners_total", 0)
        rate = (corners + 0.11 * 15) / (minute + 15)
        prob = poisson_tail(rate * rem, int(math.floor(line)) + 1 - corners)
    else:
        prob = 0.5
    return clamp(prob * 100.0, 2, 97)


# ----------------------------------------------------------------------------
# Pazar kararı
# ----------------------------------------------------------------------------
def candidate_specs(p, sd, st, markets_map):
    fam = sd["family"]
    if fam == "bb_total":
        specs = []
        for e in (markets_map or {}).values():
            if e["kind"] == "toplam" and e["side"] == "ust" and e["line"] is not None and e["line"] > p["total"]:
                specs.append(("toplam", e["line"], "ust"))
        return sorted(specs, key=lambda s: s[1])
    if fam == "kg":
        return [("kg", None, "var")]
    offs = sd.get("offsets", (0, 1))
    if fam == "goal_over":
        return [("toplam", p["total"] + o + 0.5, "ust") for o in offs]
    if fam == "cards":
        c = (st or {}).get("yc_total", 0) + (st or {}).get("rc_total", 0)
        return [("kart", c + o + 0.5, "ust") for o in (0, 1, 2)]
    if fam == "corners":
        c = (st or {}).get("corners_total", 0)
        return [("korner", c + o + 0.5, "ust") for o in (0, 1, 2)]
    return []


def resolve_market_decision(p, sd, st, mom, markets_map):
    band = sd.get("band") or (MIN_TARGET_ODDS, 2.30)
    min_o, max_o = max(float(band[0]), MIN_TARGET_ODDS), float(band[1])
    specs = candidate_specs(p, sd, st, markets_map)
    if not specs:
        return {"action": "PAS", "reason": "Aday pazar yok"}

    if markets_map:
        good, reasons = [], []
        for kind, line, side in specs:
            e = markets_map.get(market_key(kind, line, side))
            if not e or not e.get("open") or e.get("odds") is None:
                continue
            odds = float(e["odds"])
            prob = estimate_prob(p, st, mom, kind, line if line is not None else 0.5)
            ev = (prob / 100.0 * odds - 1.0) * 100.0
            mk = {"kind": kind, "line": 0.5 if kind == "kg" else float(line), "side": side}
            lbl = market_label(mk)
            if odds < min_o:
                reasons.append(f"{lbl} oran {odds:.2f}<{min_o:.2f}")
            elif odds > max_o:
                reasons.append(f"{lbl} oran {odds:.2f}>{max_o:.2f}")
            elif ev < MIN_EV_PCT:
                reasons.append(f"{lbl} EV {ev:+.0f}%")
            else:
                good.append({"action": "OYNA", "has_live_odds": True, "market": mk, "pick_line": lbl,
                             "odds": round(odds, 2), "prob": round(prob), "ev": round(ev), "reason": "Açık & değerli"})
        if good:
            return max(good, key=lambda d: d["ev"])
        return {"action": "PAS", "reason": "; ".join(reasons[:3]) or "Hedef pazar kapalı/yok"}

    if REQUIRE_LIVE_ODDS_FOR_SIGNAL and not ALLOW_FALLBACK_WITHOUT_LIVE_ODDS:
        return {"action": "PAS", "reason": "Canlı oran yok (sessiz PAS)"}
    if p["sport"] == "basketball":
        return {"action": "PAS", "reason": "Basketbolda hat bilinmeden sinyal yok"}
    kind, line, side = specs[0]
    mk = {"kind": kind, "line": 0.5 if kind == "kg" else float(line), "side": side}
    return {"action": "RADAR", "has_live_odds": False, "market": mk, "pick_line": market_label(mk),
            "odds": None, "prob": None, "ev": None, "reason": "Fallback açık"}


# ----------------------------------------------------------------------------
# Filtreler / skor
# ----------------------------------------------------------------------------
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
        d_xg = max(0.0, xg - (parse_float(prev.get("xg")) or 0.0))
        d_sh = max(0, shots - (num(prev.get("shots")) or 0))
        d_co = max(0, corners - (num(prev.get("corners")) or 0))
    else:
        d_xg, d_sh, d_co = min(0.45, xg * 0.35), min(4, shots // 3), min(2, corners // 3)
    score = int(round(clamp((d_xg * 95.0) + (d_sh * 11.0) + (d_co * 9.0) + min(18, (st or {}).get("sot_total", 0) * 3), 0, 100)))
    if mid:
        store[mid] = {"xg": xg, "shots": shots, "corners": corners, "momentum_score": score, "ts": time.time()}
    return score


def calculate_signal_score(p, sd, st, mom=40):
    xg = (st or {}).get("xg_total")
    sot = (st or {}).get("sot_total", 0)
    corners = (st or {}).get("corners_total", 0)
    yc = (st or {}).get("yc_total", 0)
    rc = (st or {}).get("rc_total", 0)
    score = 40.0 + (10.0 if sd.get("id") in ("FB_KART_GERILIM_KIRILMA", "FB_UST_KADEME_KIRILMA", "FB_ACIK_MAC_DEVAM_GOL", "FB_KG_VAR_ACIK_MAC") else 0.0)
    if xg is not None:
        score += clamp((xg - 0.50) * 14.0, -6.0, 16.0)
    score += clamp(sot * 2.4, 0, 12) + clamp(corners * 1.1, 0, 8) + clamp(yc * 1.5 + rc * 5.0, 0, 10) + (mom - 50) * 0.16
    final = int(round(clamp(score, 0, 100)))
    return final, ("VIP" if final >= 85 else ("NORMAL" if final >= MIN_SIGNAL_SCORE else "LOW"))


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
        ok = st and st.get("sot_total", 0) >= MIN_IY1_00_SOT and (st.get("shots_total", 0) + st.get("corners_total", 0)) >= MIN_IY1_00_ACTIVITY
        return (True, None) if ok else (False, "0-0 baskı düşük")
    if sid == "FB_ACIK_MAC_DEVAM_GOL":
        if p.get("diff", 0) > MAX_GOAL_DIFF_FOR_MOMENTUM:
            return False, "Skor farkı yüksek"
        ok = (not ENABLE_STAT_FILTER or not st or (st.get("sot_total", 0) >= 2 and (st.get("shots_total", 0) + st.get("corners_total", 0)) >= MIN_OPEN_MATCH_ACTIVITY))
        return (True, None) if ok else (False, "İvme düşük")
    if sid == "FB_KG_VAR_ACIK_MAC":
        ok = st and st.get("sot1", 0) >= 1 and st.get("sot2", 0) >= 1 and (st.get("shots_total", 0) + st.get("corners_total", 0)) >= MIN_KG_ACTIVITY
        return (True, None) if ok else (False, "KG üretimi düşük")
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


# ----------------------------------------------------------------------------
# Telegram
# ----------------------------------------------------------------------------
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


def send_telegram_photo(png_bytes, caption=""):
    if not TOKEN or not CHAT_ID or not png_bytes:
        return False
    for _ in range(2):
        try:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", data={"chat_id": CHAT_ID, "caption": caption[:1000]},
                              files={"photo": ("signal_card.png", io.BytesIO(png_bytes), "image/png")}, timeout=15)
            if r.status_code == 200:
                return True
        except Exception as exc:
            log(f"sendPhoto hata: {exc}")
        time.sleep(2)
    return False


def _load_font(size, bold=False):
    if not HAS_PIL:
        return None
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if os.path.exists(path):
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def build_card_png(p, sd, res, dec, stake, stat_line=None):
    if not (HAS_PIL and ENABLE_PNG_CARD):
        return None
    try:
        w, h = 900, 900
        accent = (255, 198, 46) if sd.get("is_test") else (46, 255, 118)
        img = Image.new("RGB", (w, h), (7, 11, 10))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((24, 24, w - 24, h - 24), 40, fill=(14, 21, 18), outline=accent, width=6)
        draw.text((70, 80), f"CANLI MAC TAKIP BOTU V{VERSION}", fill=accent, font=_load_font(28, True))
        draw.text((70, 170), p["match"][:42], fill=(244, 248, 246), font=_load_font(40, True))
        draw.text((70, 250), res["detail"][:60], fill=(166, 180, 173), font=_load_font(28, True))
        draw.text((70, 360), f"OYNA: {dec['pick_line']}", fill=(244, 248, 246), font=_load_font(40, True))
        odds_txt = f"{dec['odds']:.2f}" if dec.get("odds") else "ONAYLI"
        draw.text((70, 450), f"Oran: {odds_txt} (Min {MIN_TARGET_ODDS:.2f})", fill=accent, font=_load_font(30, True))
        draw.text((70, 530), f"Tutar: {stake} TL", fill=(244, 248, 246), font=_load_font(30, True))
        if stat_line:
            draw.text((70, 630), stat_line[:65], fill=(166, 180, 173), font=_load_font(24, False))
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception:
        return None


def dispatch_telegram(p, sd, res, dec, stake, stat_line=None):
    icon = "⚽" if p["sport"] == "football" else "🏀"
    odds_txt = f"{dec['odds']:.2f}" if dec.get("odds") else f"{MIN_TARGET_ODDS:.2f}+"
    msg = (
        f"🚨 {sd['title']}\n"
        f"{icon} {p['match']} ({p.get('league', '')})\n"
        f"⏱ {res['detail']}\n"
        f"🎯 OYNA: {dec['pick_line']} @ {odds_txt}\n"
        f"💰 Tutar: {stake} TL | Pazar kapalıysa veya oran <{MIN_TARGET_ODDS:.2f} ise PAS"
        + (f"\n📐 Model %{dec['prob']} | EV {dec['ev']:+d}% (kaba tahmin)" if dec.get("prob") is not None else "")
        + (f"\n📈 {stat_line}" if stat_line else "")
    )
    png = build_card_png(p, sd, res, dec, stake, stat_line=stat_line)
    return send_telegram_photo(png, caption=msg) if png else send_telegram(msg)


# ----------------------------------------------------------------------------
# Stratejiler
# ----------------------------------------------------------------------------
STRATS = {}
STRAT_ORDER = []


def strat(sid, sport, market_group, family, label, title, band, is_test=False, offsets=(0, 1)):
    def deco(fn):
        STRATS[sid] = dict(id=sid, sport=sport, market_group=market_group, family=family, label=label,
                           title=title, band=band, fn=fn, is_test=is_test, offsets=offsets)
        STRAT_ORDER.append(sid)
        return fn
    return deco


def parse_fb_minute(eps):
    s = str(eps or "").strip().upper().replace("'", "").replace("’", "")
    m = re.match(r"^(\d{1,3})(?:\+(\d{1,2}))?$", s)
    return (int(m.group(1)) + (int(m.group(2)) if m.group(2) else 0)) if m else None


def parse_football(league, ev):
    eps = str(ev.get("Eps", "")).upper().strip()
    h, a = num(ev.get("Tr1")), num(ev.get("Tr2"))
    void = is_void_eps(eps)
    if (h is None or a is None) and not void:
        return None
    h, a = h or 0, a or 0
    return {
        "sport": "football", "eid": str(ev.get("Eid")), "match_id": f"fb_{ev.get('Eid')}",
        "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}", "league": league, "eps": eps,
        "minute": parse_fb_minute(eps), "ht": eps == "HT", "home": h, "away": a, "total": h + a,
        "diff": abs(h - a), "final": eps in FINAL_CODES, "void": void, "extra_time": eps in EXTRA_TIME_CODES,
    }


def fb_in(p, lo, hi, tol=1):
    m = p.get("minute")
    return m is not None and (lo - tol) <= m <= (hi + tol)


@strat("FB_KG_VAR_ACIK_MAC", "football", "2_GOL", "kg", "KG Var / Açık Maç", "OYNA: KG VAR", (MIN_TARGET_ODDS, 2.25))
def fb_kg_var(p):
    if fb_in(p, FB_KG_MIN, FB_KG_MAX) and p["total"] == 1:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}"}
    return None


@strat("FB_UST_KADEME_KIRILMA", "football", "2_GOL", "goal_over", "Üst Kademe Gol", "OYNA: ÜST KADEME GOL", (MIN_TARGET_ODDS, 2.40))
def fb_ust_kademe(p):
    if fb_in(p, 30, 68) and p["total"] >= 1 and p["diff"] <= 2:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}"}
    return None


@strat("FB_ACIK_MAC_DEVAM_GOL", "football", "5_ZAMAN", "goal_over", "Açık Maç Kırılım", "OYNA: ÜST KADEME GOL", (MIN_TARGET_ODDS, 2.25))
def fb_acik_mac(p):
    if fb_in(p, FB_OPEN_MIN_MIN, FB_OPEN_MAX_MIN) and p["total"] >= FB_OPEN_MIN_GOALS and p["diff"] <= MAX_GOAL_DIFF_FOR_MOMENTUM:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}"}
    return None


@strat("FB_IY1_00_BASKI", "football", "5_ZAMAN", "goal_over", "0-0 Erken Kırılım", "OYNA: GOL ÜST (0-0)", (MIN_TARGET_ODDS, 2.25))
def fb_iy1_00(p):
    if fb_in(p, FB_IY1_00_MIN, FB_IY1_00_MAX) and p["total"] == 0:
        return {"detail": f"{p['minute']}' | Skor 0-0"}
    return None


@strat("FB_KART_GERILIM_KIRILMA", "football", "4_TEST", "cards", "Kart Üst (Test)", "TEST: KART ÜST", (1.75, 2.50), is_test=True)
def fb_kart_test(p):
    if fb_in(p, 55, 82) and p["diff"] <= 1:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}"}
    return None


@strat("FB_KORNER_TEST", "football", "4_TEST", "corners", "Korner Üst (Test)", "TEST: KORNER ÜST", (1.75, 2.40), is_test=True)
def fb_korner_test(p):
    if fb_in(p, 45, 78) and p["diff"] <= 2:
        return {"detail": f"{p['minute']}' | Skor {p['home']}-{p['away']}"}
    return None


def parse_basketball(league, ev):
    eps = str(ev.get("Eps", "")).upper().strip()
    h, a = num(ev.get("Tr1")), num(ev.get("Tr2"))
    void = is_void_eps(eps)
    if (h is None or a is None) and not void:
        return None
    h, a = h or 0, a or 0
    m = re.match(r"^(?:Q(\d)|(\d)Q)$", eps)
    period = int(m.group(1) or m.group(2)) if m else (5 if eps == "OT" else None)

    def q_sum(i):
        x, y = num(ev.get(f"Tr1Q{i}")), num(ev.get(f"Tr2Q{i}"))
        return (x + y) if (x is not None and y is not None) else None

    qs = [q_sum(i) for i in range(1, 5)]
    cur_q = None
    if period and 1 <= period <= 4:
        prev = qs[:period - 1]
        if all(x is not None for x in prev):
            cur_q = (h + a) - sum(prev)
    return {"sport": "basketball", "eid": str(ev.get("Eid")), "match_id": f"bb_{ev.get('Eid')}",
            "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}", "league": league, "eps": eps,
            "period": period, "ht": eps == "HT", "home": h, "away": a, "total": h + a, "diff": abs(h - a),
            "q": qs, "cur_q": cur_q, "final": eps in FINAL_CODES, "void": void, "extra_time": False}


@strat("BB_HT_DUSUK_UST", "basketball", "3_BB_PERIYOT", "bb_total", "Basketbol Yarı/Toplam Üst", "OYNA: TOPLAM SAYI ÜST", (MIN_TARGET_ODDS, 2.10))
def bb_ht(p):
    if p["ht"] and 0 < p["total"] <= BB_HT_LOW:
        return {"detail": f"HT | {p['total']} sayı"}
    return None


@strat("BB_Q1_DUSUK_UST", "basketball", "3_BB_PERIYOT", "bb_total", "Basketbol Q1 Kırılım", "OYNA: TOPLAM SAYI ÜST", (MIN_TARGET_ODDS, 2.10))
def bb_q1(p):
    q1, cur = p["q"][0], p.get("cur_q")
    if p["period"] == 2 and q1 is not None and q1 <= BB_Q1_LOW and cur is not None and 0 <= cur <= BB_Q2_MAX_POINTS:
        return {"detail": f"Q2 | Q1: {q1} | Q2 şimdilik {cur}"}
    return None


@strat("BB_Q2_PERIYOT_UST", "basketball", "3_BB_PERIYOT", "bb_total", "Basketbol Q2/Yarı Tempo", "OYNA: TOPLAM SAYI ÜST", (MIN_TARGET_ODDS, 2.10))
def bb_q2_period(p):
    q1, q2, cur = p["q"][0], p["q"][1], p.get("cur_q")
    if p["period"] == 3 and q1 is not None and q2 is not None and (q1 + q2) <= BB_HT_LOW and cur is not None and cur <= BB_Q3_START_MAX:
        return {"detail": f"Q3 başı | İY: {q1 + q2} sayı"}
    return None


@strat("BB_TAKIM_TEMPO_UST", "basketball", "2_BB_SAYI", "bb_total", "Basketbol Q3 Tempo", "OYNA: TOPLAM SAYI ÜST", (MIN_TARGET_ODDS, 2.15))
def bb_team_tempo(p):
    cur = p.get("cur_q")
    if p["period"] == 3 and p["total"] >= BB_Q3_MIN_TOTAL and p["diff"] <= 8 and cur is not None and cur <= BB_Q3_MAX_CUR:
        return {"detail": f"Q3 erken | Skor {p['home']}-{p['away']} (fark {p['diff']})"}
    return None


# ----------------------------------------------------------------------------
# Kayıt / takip / sonuç
# ----------------------------------------------------------------------------
def match_already_has_signal(state, match_id):
    return any(r.get("match_id") == match_id and (r.get("status") == "pending" or r.get("sent") is True) for r in state.get("signals", {}).values())


def register_signal(state, p, sd, res, dec, stake, stat_line=None):
    key = f"{p['match_id']}|{sd['id']}"
    if key in state["signals"] or match_already_has_signal(state, p["match_id"]):
        return False
    sent = False
    if MODE == "live":
        sent = dispatch_telegram(p, sd, res, dec, stake, stat_line=stat_line)
        if not sent:
            log(f"Telegram gönderilemedi, sinyal kaydedilmedi: {p['match']}")
            return False  # gönderilmeyen sinyal istatistiğe girmesin; sonraki turda tekrar denenir
    rem = None
    if p["sport"] == "football":
        rem = 45 if p.get("ht") else (max(90 - p["minute"], 0) if p.get("minute") is not None else None)
    else:
        clk = bb_clock(p)
        rem = clk[1] if clk else None
    now = now_utc().isoformat()
    state["signals"][key] = {
        "key": key, "sport": p["sport"], "market_group": sd["market_group"], "is_test": sd.get("is_test", False),
        "match_id": p["match_id"], "eid": p.get("eid"), "match": p["match"], "league": p["league"], "strategy": sd["id"],
        "market": dec["market"], "pick": dec["pick_line"], "created": now, "last_seen": now,
        "status": "pending", "sent": sent, "result_sent": False, "history_logged": False, "hit_seen": 0,
        "last_total": p["total"], "last_home": p["home"], "last_away": p["away"],
        "last_cards": (None), "last_corners": None, "last_rem": rem,
        "signal_score": f"{p['home']}-{p['away']}", "last_score": f"{p['home']}-{p['away']}",
        "stake_tl": stake, "actual_odds": dec.get("odds"), "model_prob": dec.get("prob"), "model_ev": dec.get("ev"),
    }
    return True


def market_value(rec):
    k = rec["market"]["kind"]
    if k == "toplam":
        return rec.get("last_total") or 0
    if k == "kg":
        return min(rec.get("last_home") or 0, rec.get("last_away") or 0)
    if k == "kart":
        return rec.get("last_cards") or 0
    if k == "korner":
        return rec.get("last_corners") or 0
    return 0


def market_hit(rec):
    return market_value(rec) > rec["market"]["line"]


def refresh_rec(rec, p, stats_cache):
    rec["last_seen"] = now_utc().isoformat()
    regulation = not (p["sport"] == "football" and p.get("minute") is not None and p["minute"] > 95)
    if regulation:
        rec["last_total"], rec["last_home"], rec["last_away"] = p["total"], p["home"], p["away"]
        rec["last_score"] = f"{p['home']}-{p['away']}"
        if p["sport"] == "football":
            rec["last_rem"] = 45 if p.get("ht") else (max(90 - p["minute"], 0) if p.get("minute") is not None else rec.get("last_rem"))
        else:
            clk = bb_clock(p)
            rec["last_rem"] = clk[1] if clk else rec.get("last_rem")
    if p["sport"] == "football" and rec["market"]["kind"] in ("kart", "korner") and regulation:
        eid = p.get("eid")
        if eid not in stats_cache:
            stats_cache[eid] = fetch_fb_stats(eid)
        st = stats_cache[eid]
        if st:
            rec["last_cards"] = st["yc_total"] + st["rc_total"]  # sarı + kırmızı kart adedi
            rec["last_corners"] = st["corners_total"]


def record_history(rec):
    if rec.get("history_logged") or rec.get("status") not in ("won", "lost", "void", "unknown"):
        return
    odds = odds_value(rec.get("actual_odds"))
    exists = HISTORY_CSV_PATH.exists()
    m = rec.get("market", {})
    with HISTORY_CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not exists:
            w.writerow(["date", "match", "group", "strategy", "market", "score", "odds", "stake", "result", "profit", "flag"])
        w.writerow([now_utc().strftime("%Y-%m-%d %H:%M"), rec.get("match", ""), rec.get("market_group", ""), rec.get("strategy", ""),
                    rec.get("pick", ""), f"{rec.get('signal_score', '-')}->{rec.get('last_score', '-')}",
                    f"{odds:.2f}" if odds else "NO_ODDS", rec.get("stake_tl", ""), rec.get("status", ""),
                    f"{rec.get('profit', 0.0):+.2f}", rec.get("flag", "")])
    rec["history_logged"] = True


def _notify_result(rec, text):
    if SEND_RESULTS != "off" and not rec.get("result_sent") and rec.get("sent"):
        if send_telegram(text):
            rec["result_sent"] = True


def settle(rec, state, estimated=False, early=False):
    if rec.get("status") != "pending":
        return
    ok = market_hit(rec)
    rec["status"] = "won" if ok else "lost"
    rec["flag"] = "estimated" if estimated else ("early" if early else "")
    odds, stk = odds_value(rec.get("actual_odds")), float(rec.get("stake_tl") or 0)
    rec["profit"] = 0.0 if odds is None else round(((odds - 1.0) * stk) if ok else -stk, 2)
    state["bankroll"] = round(float(state.get("bankroll", BANKROLL)) + rec["profit"], 2)
    record_history(rec)
    icon = "⚽" if rec["sport"] == "football" else "🏀"
    tag = "✅✅ TUTTU ✅✅" if ok else "❌❌ TUTMADI ❌❌"
    note = "\n⚠️ Tahmini kapanış (maç feed'den kayboldu)" if estimated else ""
    _notify_result(rec, f"{tag}\n{icon} {rec['match']}\n🎯 {rec['pick']}\n📊 {rec.get('signal_score', '-')} ➜ {rec.get('last_score', '-')}\n💰 {rec['profit']:+.0f} TL | Kasa {state['bankroll']:.0f} TL{note}")


def settle_void(rec, state):
    if rec.get("status") != "pending":
        return
    rec["status"], rec["profit"], rec["flag"] = "void", 0.0, "void"
    record_history(rec)
    _notify_result(rec, f"↩️ İADE (maç iptal/ertelendi)\n{rec['match']}\n🎯 {rec['pick']}")


def settle_unknown(rec, state):
    if rec.get("status") != "pending":
        return
    rec["status"], rec["profit"], rec["flag"] = "unknown", 0.0, "unknown"
    record_history(rec)
    _notify_result(rec, f"❓ SONUÇ DOĞRULANAMADI\n{rec['match']}\n🎯 {rec['pick']}\nKaydı elle kontrol et.")


def update_pending(state, p, stats_cache):
    for rec in state["signals"].values():
        if rec["match_id"] != p["match_id"] or rec["status"] != "pending" or "market" not in rec:
            continue
        if p["void"]:
            settle_void(rec, state)
            continue
        refresh_rec(rec, p, stats_cache)
        if p["final"]:
            settle(rec, state, estimated=p.get("extra_time", False))
        elif market_hit(rec):
            rec["hit_seen"] = rec.get("hit_seen", 0) + 1
            if rec["hit_seen"] >= EARLY_WIN_CONFIRMS:
                settle(rec, state, early=True)
        else:
            rec["hit_seen"] = 0


def handle_missing(state, sport, seen):
    now = now_utc()
    for rec in state["signals"].values():
        if rec["sport"] != sport or rec["status"] != "pending" or rec["match_id"] in seen or "market" not in rec:
            continue
        try:
            age = (now - datetime.fromisoformat(rec.get("last_seen") or rec["created"])).total_seconds() / 60.0
        except Exception:
            age = 0
        if age < MISSING_SETTLE_MIN:
            continue
        if market_hit(rec):
            settle(rec, state, early=True)
            continue
        late = rec.get("last_rem") is not None and rec["last_rem"] <= LATE_REM_MIN
        if late and rec["market"]["kind"] in ("toplam", "kg"):
            settle(rec, state, estimated=True)
        elif age >= UNKNOWN_AFTER_MIN:
            settle_unknown(rec, state)


# ----------------------------------------------------------------------------
# Ana döngü
# ----------------------------------------------------------------------------
def scan_new_signals(state, p, sdefs, momentum_store, sport):
    st_cache, st_fetched, mom, markets_map = None, False, None, None
    for sd in sdefs:
        res = sd["fn"](p)
        if not res:
            continue
        stat_line = None
        if sport == "football":
            if not st_fetched:
                st_cache = fetch_fb_stats(p.get("eid"))
                st_fetched = True
                mom = update_momentum(momentum_store, p, st_cache)  # maç başına tek sefer
            ok, _ = passes_fb_stat_filter(p, sd, st_cache)
            if not ok:
                continue
            score, tier = calculate_signal_score(p, sd, st_cache, mom=mom)
            if score < MIN_SIGNAL_SCORE or (VIP_ONLY and tier != "VIP"):
                continue
            stat_line = format_fb_stat_line(st_cache)
        if markets_map is None:
            markets_map = fetch_live_markets(p)
        dec = resolve_market_decision(p, sd, st_cache, mom if mom is not None else 40, markets_map)
        if dec.get("action") == "PAS":
            record_skipped_no_odds(state, p, sd, dec.get("reason", "PAS"))
            continue
        if register_signal(state, p, sd, res, dec, stake_tl(state), stat_line=stat_line):
            return True
    return False


def process_sport(state, sport, momentum_store):
    data = fetch(sport)
    if data is None:
        log(f"{sport}: veri alınamadı")
        return
    parser = parse_basketball if sport == "basketball" else parse_football
    enabled = ENABLE_BASKETBALL if sport == "basketball" else ENABLE_FOOTBALL
    sdefs = [STRATS[sid] for sid in STRAT_ORDER if STRATS[sid]["sport"] == sport and sid not in DISABLED]
    seen, stats_cache, new_cnt = set(), {}, 0
    skipped_before = len(state.get("skipped_no_odds", []))

    for league, ev in iter_events(data, sport):
        p = parser(league, ev)
        if not p:
            continue
        seen.add(p["match_id"])
        update_pending(state, p, stats_cache)
        if enabled and not p["final"] and not p["void"] and not match_already_has_signal(state, p["match_id"]):
            if scan_new_signals(state, p, sdefs, momentum_store, sport):
                new_cnt += 1

    handle_missing(state, sport, seen)
    log(f"{sport}: yeni_sinyal={new_cnt} elenen={len(state.get('skipped_no_odds', [])) - skipped_before}")


def summary(state):
    lines = [f"GÜNLÜK ÖZET (v{VERSION} | {MODE.upper()} | Min {MIN_TARGET_ODDS:.2f})", ""]
    by = {}
    for rec in state.get("signals", {}).values():
        if "market" in rec:
            by.setdefault(rec["strategy"], []).append(rec)
    tot_w = tot_l = 0
    tot_stake = tot_profit = 0.0
    for sid in sorted(by):
        if HIDE_DISABLED_IN_SUMMARY and sid in DISABLED:
            continue
        recs = by[sid]
        w = sum(1 for r in recs if r["status"] == "won")
        l = sum(1 for r in recs if r["status"] == "lost")
        graded = [r for r in recs if r["status"] in ("won", "lost") and odds_value(r.get("actual_odds"))]
        stake = sum(float(r.get("stake_tl") or 0) for r in graded)
        profit = sum(float(r.get("profit") or 0) for r in graded)
        roi = f"{100 * profit / stake:+.1f}%" if stake else "-"
        rate = f"%{100 * w / (w + l):.0f}" if (w + l) else "-"
        tag = " [TEST]" if STRATS.get(sid, {}).get("is_test") else ""
        lines.append(f"{STRATS.get(sid, {}).get('label', sid)}{tag}: {w}✅/{l}❌ ({rate}) ROI {roi}")
        tot_w, tot_l, tot_stake, tot_profit = tot_w + w, tot_l + l, tot_stake + stake, tot_profit + profit
    unk = sum(1 for r in state.get("signals", {}).values() if r.get("status") == "unknown")
    void = sum(1 for r in state.get("signals", {}).values() if r.get("status") == "void")
    n = tot_w + tot_l
    lines.append("")
    lines.append(f"Toplam: {tot_w}✅/{tot_l}❌ | Kâr {tot_profit:+.0f} TL | ROI {(100 * tot_profit / tot_stake):+.1f}%" if tot_stake else f"Toplam: {tot_w}✅/{tot_l}❌")
    lines.append(f"Kasa: {state.get('bankroll', BANKROLL):.0f} TL | İade {void} | Doğrulanamadı {unk}")
    if n < 300:
        lines.append(f"⚠️ Örneklem {n}/300: sonuçlar henüz güvenilir değil.")
    lines.append(f"Sessiz elenen (oran/kilit/EV): {len(state.get('skipped_no_odds', []))}")
    send_telegram("\n".join(lines))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    state = load_state()
    momentum_store = load_momentum_store()
    if cmd == "summary":
        summary(state)
    elif cmd == "test":
        send_telegram(f"🤖 v{VERSION} aktif: gerçek hat takibi, Poisson/tempo modeli, dinamik kasa.")
    else:
        for sport, enabled in (("basketball", ENABLE_BASKETBALL), ("football", ENABLE_FOOTBALL)):
            if enabled or any(r["sport"] == sport and r["status"] == "pending" for r in state["signals"].values()):
                process_sport(state, sport, momentum_store)
                time.sleep(1)
        prune_state(state)
    save_state(state)
    save_momentum_store(momentum_store)


if __name__ == "__main__":
    main()
