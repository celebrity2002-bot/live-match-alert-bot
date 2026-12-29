#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Baskı Sinyal Botu v6.1.1 (futbol, oransız, ölçüm odaklı)

Hipotez: Yüksek baskı skoru olan anlardan sonraki WINDOW_MIN dakikada gol olma
ihtimali, aynı dakikadaki sıradan anlardan yüksektir.

Nasıl çalışır:
- Her maç için her 10 dakikalık dilimde bir "örnek" alınır (xG/şut/korner/kart).
- Her örneğe 0-100 baskı skoru verilir. Skor eşiği geçerse SİNYAL gönderilir.
- Örnek de sinyal de aynı kuralla sonuçlanır: sonraki WINDOW_MIN dk içinde gol oldu mu?
- Özet: skor bantlarına göre gerçek gol oranı + sinyaller, aynı dakika dağılımındaki
  sıradan örneklerle karşılaştırılır. Fark yoksa üstünlük yoktur.
- BOT_MODE=live ise sinyal ve sonuç mesajı gönderilir; değilse sessiz kayıt tutar.

NOT: Bu bot oran kullanmaz. Gol gelmesi kâr demek değildir; oran bu bilgiyi zaten
fiyatlamış olabilir. Önce "baskı gerçekten fazladan gol getiriyor mu" ölçülür.
"""
import csv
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

VERSION = "6.1.1"
BASE = Path(__file__).resolve().parent
STATE_PATH = BASE / "state.json"
LOG_CSV_PATH = BASE / "signal_history_v2.csv"

TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def env_num(name, default, cast=float):
    try:
        return cast(os.getenv(name, "").strip() or default)
    except ValueError:
        return cast(default)


MODE = (os.getenv("BOT_MODE", "shadow") or "shadow").strip().lower()
if os.getenv("GITHUB_EVENT_NAME") == "schedule":
    MODE = "shadow"  # Scheduled Telegram delivery belongs to V7 only.
WINDOW = env_num("WINDOW_MIN", 15, int)              # sonuç penceresi (dk)
TOL = env_num("OBS_TOLERANCE_MIN", 3, int)           # gözlem gecikmesi toleransı (dk)
SAMPLE_MIN = env_num("SAMPLE_MIN", 10, int)
SAMPLE_MAX = env_num("SAMPLE_MAX", 70, int)
SIGNAL_MIN_SCORE = env_num("SIGNAL_MIN_SCORE", 65, int)
MAX_DIFF = env_num("MAX_GOAL_DIFF", 2, int)
SIGNAL_GAP_MIN = env_num("SIGNAL_GAP_MIN", 20, int)
MAX_SIGNALS_PER_MATCH = env_num("MAX_SIGNALS_PER_MATCH", 3, int)
MAX_SIGNALS_PER_RUN = env_num("MAX_SIGNALS_PER_RUN", 3, int)
MAX_STATS_PER_RUN = env_num("MAX_STATS_PER_RUN", 50, int)
STATS_BUDGET_SEC = env_num("STATS_BUDGET_SEC", 150, int)  # istatistik çekimi için süre bütçesi (job timeout 4 dk)
MISSING_MIN = env_num("MISSING_MIN", 25, int)
SEND_RESULTS = (os.getenv("SEND_RESULTS", "on") or "on").strip().lower()

default_football_keywords = (
    "super lig,süper lig,premier league,la liga,serie a,bundesliga,ligue 1,"
    "champions league,europa league,conference league,eredivisie,liga portugal,"
    "super league greece,pro league"
)
ALLOWED = {x.strip().lower() for x in (os.getenv("ALLOWED_FOOTBALL_KEYWORDS") or default_football_keywords).split(",") if x.strip()}
default_blocked = "ghana,nigeria,kenya,tanzania,uganda,zambia,ethiopia,rwanda,reserve,reserves,u19,u21,u23,youth,women,fem"
BLOCKED = {x.strip().lower() for x in (os.getenv("BLOCKED_FOOTBALL_KEYWORDS") or default_blocked).split(",") if x.strip()}

LIVE_URL = "https://prod-public-api.livescore.com/v1/api/app/live/soccer/1?MD=1"
STATS_URL = "https://prod-public-api.livescore.com/v1/api/app/statistics/soccer/{eid}"
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36",
]
FINAL_CODES = {"FT", "AET", "AP", "AOT", "ENDED", "FINISHED", "AFTER ET", "AFTER PEN"}
VOID_PREFIXES = ("POSTP", "CANC", "ABAN", "ABND", "SUSP", "WO", "W.O")
BANDS = [(0, 30, "0-29"), (30, 50, "30-49"), (50, 65, "50-64"), (65, 80, "65-79"), (80, 101, "80+")]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def now_utc():
    return datetime.now(timezone.utc)


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def num(v):
    try:
        return int(str(v).strip())
    except (ValueError, TypeError):
        return None


def parse_float(v):
    try:
        if v is None or str(v).strip() == "":
            return None
        return float(str(v).replace(",", ".").strip())
    except (ValueError, TypeError):
        return None


# ----------------------------------------------------------------------------
# Durum
# ----------------------------------------------------------------------------
def new_v6():
    return {"pending": {}, "last_feat": {}, "last_bucket": {}, "meta": {}, "seen_ts": {},
            "stats": {"band": {}, "minute": {}, "signal": {"n": 0, "g": 0}, "signal_min": {}, "unknown": 0, "void": 0, "nodata": 0}}


def load_state():
    state = {}
    if STATE_PATH.exists():
        try:
            d = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                state = d
        except Exception as exc:
            raise SystemExit(f"state.json okunamadı: {exc}")
    v = state.get("v6")
    if not isinstance(v, dict):
        v = new_v6()
    base = new_v6()
    for k, val in base.items():
        v.setdefault(k, val)
    for k, val in base["stats"].items():
        v["stats"].setdefault(k, val)
    state["v6"] = v
    return state


def save_state(state):
    tmp = STATE_PATH.with_name(f"{STATE_PATH.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


# ----------------------------------------------------------------------------
# Veri
# ----------------------------------------------------------------------------
def fetch_live():
    for attempt in range(3):
        try:
            r = requests.get(LIVE_URL, headers={"User-Agent": random.choice(USER_AGENTS), "Referer": "https://www.livescore.com/"}, timeout=12)
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            log(f"canlı veri hatası {exc} (deneme {attempt + 1})")
        time.sleep(2)
    return None


def fetch_stats(eid):
    try:
        r = requests.get(STATS_URL.format(eid=eid), headers={"User-Agent": random.choice(USER_AGENTS), "Referer": "https://www.livescore.com/"}, timeout=10)
        if r.status_code != 200:
            return None
        sl = (r.json() or {}).get("Stat")
        if not isinstance(sl, list) or len(sl) < 2:
            return None
        t1, t2 = sl[0] or {}, sl[1] or {}
        xg1, xg2 = parse_float(t1.get("Xg")), parse_float(t2.get("Xg"))
        s1, s2 = num(t1.get("Shon")) or 0, num(t2.get("Shon")) or 0
        f1, f2 = num(t1.get("Shof")) or 0, num(t2.get("Shof")) or 0
        sot, shof = s1 + s2, f1 + f2
        return {
            "xg": ((xg1 or 0.0) + (xg2 or 0.0)) if (xg1 is not None or xg2 is not None) else None,
            "sot": sot, "shots": sot + shof,
            "sot1": s1, "sot2": s2, "shots1": s1 + f1, "shots2": s2 + f2,
            "c1": num(t1.get("Cos")) or 0, "c2": num(t2.get("Cos")) or 0,
            "corners": (num(t1.get("Cos")) or 0) + (num(t2.get("Cos")) or 0),
            "yc": (num(t1.get("Ycs")) or 0) + (num(t2.get("Ycs")) or 0),
            "rc": (num(t1.get("Rcs")) or 0) + (num(t2.get("Rcs")) or 0),
        }
    except Exception:
        return None


def team_name(ev, key):
    t = ev.get(key)
    if isinstance(t, list) and t:
        t = t[0]
    return str(t.get("Nm", "?")).strip() if isinstance(t, dict) else "?"


def parse_minute(eps):
    s = str(eps or "").strip().upper().replace("'", "").replace("’", "")
    m = re.match(r"^(\d{1,3})(?:\+(\d{1,2}))?$", s)
    return (int(m.group(1)) + (int(m.group(2)) if m.group(2) else 0)) if m else None


def parse_football(league, ev):
    eps = str(ev.get("Eps", "")).upper().strip()
    h, a = num(ev.get("Tr1")), num(ev.get("Tr2"))
    void = any(eps.startswith(x) for x in VOID_PREFIXES)
    if (h is None or a is None) and not void:
        return None
    h, a = h or 0, a or 0
    return {"mid": f"fb_{ev.get('Eid')}", "eid": str(ev.get("Eid")), "match": f"{team_name(ev, 'T1')} - {team_name(ev, 'T2')}",
            "league": league, "eps": eps, "minute": parse_minute(eps), "ht": eps == "HT", "home": h, "away": a,
            "total": h + a, "diff": abs(h - a), "final": eps in FINAL_CODES, "void": void}


def iter_events(data):
    for stage in (data or {}).get("Stages", []) or []:
        league = " ".join(x for x in (str(stage.get("Cnm", "")).strip(), str(stage.get("Snm", "")).strip()) if x)
        low = league.lower()
        if any(b in low for b in BLOCKED):
            continue
        if ALLOWED and not any(k in low for k in ALLOWED):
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


# ----------------------------------------------------------------------------
# Baskı skoru (deneysel hipotez; ağırlıklar ölçümle güncellenmeli)
# ----------------------------------------------------------------------------
def pressure_score(f, prev):
    m = max(f["minute"], 10)
    attack = f["xg"] if f["xg"] is not None else f["sot"] * 0.10 + max(f["shots"] - f["sot"], 0) * 0.03
    s = attack / m * 90 * 12 + f["corners"] / m * 90 * 0.8 + f["sot"] / m * 90 * 1.0
    has_delta = False
    if prev and f["minute"] - prev["minute"] >= 4:
        dt = f["minute"] - prev["minute"]
        recent = ((f["shots"] - prev["shots"]) + 1.5 * (f["corners"] - prev["corners"]) + 2.0 * (f["sot"] - prev["sot"])) * (10.0 / dt)
        s += min(max(recent, 0) * 2.0, 35)
        has_delta = True
    return int(round(clamp(s, 0, 100))), has_delta


def pressure_side(f):
    """Baskıyı kuran taraf: H ev, A deplasman, E dengeli (şut kalitesi + korner)."""
    a = f.get("sot1", 0) * 2 + (f.get("shots1", 0) - f.get("sot1", 0)) + f.get("c1", 0)
    b = f.get("sot2", 0) * 2 + (f.get("shots2", 0) - f.get("sot2", 0)) + f.get("c2", 0)
    if a > 1.3 * b + 1:
        return "H"
    if b > 1.3 * a + 1:
        return "A"
    return "E"


def band_of(score):
    for lo, hi, name in BANDS:
        if lo <= score < hi:
            return name
    return BANDS[-1][2]


def add_stat(d, key, won):
    e = d.setdefault(key, {"n": 0, "g": 0})
    e["n"] += 1
    e["g"] += 1 if won else 0


def rate_ci(g, n):
    if n == 0:
        return 0.0, 0.0
    p = g / n
    return p * 100, 1.96 * math.sqrt(p * (1 - p) / n) * 100


# ----------------------------------------------------------------------------
# Örnek takibi ve sonuç
# ----------------------------------------------------------------------------
CSV_HEADER = ["date", "match", "league", "minute0", "score0", "pressure", "band", "is_signal", "xg", "sot", "shots",
              "corners", "yc", "rc", "has_delta", "result", "goal_obs_min", "no_data", "pressure_side", "scorer_side", "reason"]


def append_csv(s, result, reason=""):
    if LOG_CSV_PATH.exists():  # eski başlığı yeni kolonlara taşı (eski satırlar boş kolonla tamamlanır)
        with LOG_CSV_PATH.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        if rows and rows[0] != CSV_HEADER:
            body = [r + [""] * (len(CSV_HEADER) - len(r)) for r in rows[1:]]
            with LOG_CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(CSV_HEADER)
                w.writerows(body)
    exists = LOG_CSV_PATH.exists()
    f = s["feat"]
    with LOG_CSV_PATH.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if not exists:
            w.writerow(CSV_HEADER)
        w.writerow([now_utc().strftime("%Y-%m-%d %H:%M"), s["match"], s["league"], s["minute0"], f"{s['home0']}-{s['away0']}",
                    s["pressure"], s["band"], int(s["is_signal"]), "" if f["xg"] is None else f"{f['xg']:.2f}",
                    f["sot"], f["shots"], f["corners"], f["yc"], f["rc"], int(s["has_delta"]), result, s.get("goal_obs_min", ""),
                    int(s.get("no_data", False)), s.get("pressure_side", ""), s.get("scorer_side", ""), reason])


def finish(v, s, result, reason=""):
    v["pending"].pop(s["id"], None)
    st = v["stats"]
    if s.get("no_data") and result in ("won", "lost"):
        st["nodata"] += 1  # veri yok: istatistiğe katma, CSV'ye işaretli yaz
    elif result in ("won", "lost"):
        won = result == "won"
        add_stat(st["band"], s["band"], won)
        add_stat(st["minute"], str(s["minute0"] // 10), won)
        if s["is_signal"]:
            st["signal"]["n"] += 1
            st["signal"]["g"] += 1 if won else 0
            add_stat(st["signal_min"], str(s["minute0"] // 10), won)
    elif result == "void":
        st["void"] += 1
    else:
        st["unknown"] += 1
    append_csv(s, result, reason)
    if s["is_signal"] and MODE == "live" and SEND_RESULTS != "off" and result in ("won", "lost", "void"):
        if result == "won":
            txt = f"✅✅ TUTTU ✅✅ Gol geldi\n⚽ {s['match']}\n⏱ {s['minute0']}' ➜ gol ~{s.get('goal_obs_min', '?')}' | Baskı {s['pressure']}"
        elif result == "lost":
            txt = f"❌❌ TUTMADI ❌❌ {WINDOW} dk içinde gol yok\n⚽ {s['match']}\n⏱ {s['minute0']}' | Baskı {s['pressure']}"
        else:
            txt = f"↩️ İPTAL (maç iptal/erken bitti)\n⚽ {s['match']}"
        send_telegram(txt)


def observe_pending(v, p):
    for s in list(v["pending"].values()):
        if s["mid"] != p["mid"]:
            continue
        s["last_seen"] = now_utc().isoformat()
        if p["void"]:
            finish(v, s, "void", "void")
            continue
        if p["ht"]:
            continue
        obs = 95 if p["final"] else p["minute"]
        if obs is None:
            continue
        deadline = s["minute0"] + WINDOW
        if p["total"] > s["total0"]:
            s["goal_obs_min"] = obs
            s["scorer_side"] = ("H" if p["home"] > s["home0"] else "") + ("A" if p["away"] > s["away0"] else "")
            if obs <= deadline + TOL:
                finish(v, s, "won")
            else:
                finish(v, s, "unknown", "late_obs_final" if p["final"] else "late_obs")
        elif obs >= deadline:
            finish(v, s, "lost")


def handle_missing(v, seen):
    now = now_utc()
    for s in list(v["pending"].values()):
        if s["mid"] in seen:
            continue
        try:
            age = (now - datetime.fromisoformat(s["last_seen"])).total_seconds() / 60.0
        except Exception:
            age = 0
        if age >= MISSING_MIN:
            finish(v, s, "unknown", "missing")


def historical_line(v, band):
    e = v["stats"]["band"].get(band)
    if e and e["n"] >= 30:
        r, ci = rate_ci(e["g"], e["n"])
        return f"📊 Geçmiş: bu bantta %{r:.0f} (±{ci:.0f}, n={e['n']})"
    return "📊 Geçmiş: henüz yeterli veri yok"


def signal_allowed(v, mid, minute):
    meta = v["meta"].get(mid, {"count": 0, "last_min": None})
    if meta["count"] >= MAX_SIGNALS_PER_MATCH:
        return False
    return meta["last_min"] is None or minute - meta["last_min"] >= SIGNAL_GAP_MIN


def send_signal(v, s, p):
    f = s["feat"]
    parts = []
    if f["xg"] is not None:
        parts.append(f"xG {f['xg']:.2f}")
    parts += [f"Şut {f['sot']}/{f['shots']}", f"Korner {f['corners']}", f"Sarı {f['yc']}"]
    if f["rc"]:
        parts.append(f"Kırmızı {f['rc']}")
    msg = (
        f"🔥 BASKI SİNYALİ (Baskı {s['pressure']}/100)\n"
        f"⚽ {s['match']} ({s['league']})\n"
        f"⏱ {s['minute0']}' | Skor {p['home']}-{p['away']}\n"
        f"📈 {' | '.join(parts)}\n"
        f"🎯 Beklenti: önümüzdeki {WINDOW} dk içinde en az 1 gol\n"
        f"{historical_line(v, s['band'])}\n"
        f"⚠️ Oran bu bilgiyi zaten yansıtmış olabilir; oranı kendin kontrol et."
    )
    return send_telegram(msg)


def process(state):
    v = state["v6"]
    data = fetch_live()
    if data is None:
        raise SystemExit("Canlı veri alınamadı")
    if not isinstance(data, dict) or not isinstance(data.get("Stages"), list):
        raise SystemExit("Canlı veri biçimi geçersiz")
    fetched = now_utc().isoformat()
    seen, candidates, stats_calls, new_samples, capped = set(), [], 0, 0, 0
    t0 = time.time()
    for league, ev in iter_events(data):
        p = parse_football(league, ev)
        if not p:
            continue
        seen.add(p["mid"])
        observe_pending(v, p)
        if p["final"] or p["void"] or p["ht"]:
            continue
        m = p["minute"]
        if m is None or not (SAMPLE_MIN <= m <= SAMPLE_MAX):
            continue
        bucket = m // 10
        if v["last_bucket"].get(p["mid"]) == bucket:
            continue
        if stats_calls >= MAX_STATS_PER_RUN or time.time() - t0 > STATS_BUDGET_SEC:
            capped += 1  # bu turda atlandı; dilim bitmeden sonraki turda denenir
            continue
        st = fetch_stats(p["eid"])
        stats_calls += 1
        if not st:
            continue
        no_data = (st["shots"] == 0 and m >= 20) or (st["shots"] == 0 and st["corners"] == 0 and m >= 15)
        feat = {"minute": m, **st}
        prev = v["last_feat"].get(p["mid"])
        score, has_delta = pressure_score(feat, prev)
        s = {"id": f"{p['mid']}|{bucket}", "mid": p["mid"], "match": p["match"], "league": p["league"], "minute0": m,
             "total0": p["total"], "home0": p["home"], "away0": p["away"], "pressure": score, "band": band_of(score),
             "has_delta": has_delta, "is_signal": False, "feat": feat, "no_data": no_data, "pressure_side": pressure_side(feat),
             "created": now_utc().isoformat(),
             "last_seen": now_utc().isoformat()}
        v["pending"][s["id"]] = s
        v["last_feat"][p["mid"]] = feat
        v["last_bucket"][p["mid"]] = bucket
        new_samples += 1
        if not no_data and score >= SIGNAL_MIN_SCORE and p["diff"] <= MAX_DIFF and signal_allowed(v, p["mid"], m):
            candidates.append((score, s, p))

    sent = 0
    for score, s, p in sorted(candidates, key=lambda x: -x[0])[:MAX_SIGNALS_PER_RUN]:
        if MODE == "live":
            if not send_signal(v, s, p):
                continue
        s["is_signal"] = True
        meta = v["meta"].setdefault(s["mid"], {"count": 0, "last_min": None})
        meta["count"] += 1
        meta["last_min"] = s["minute0"]
        sent += 1
    handle_missing(v, seen)
    now_ts = time.time()
    for mid in seen:
        v["seen_ts"][mid] = now_ts
    for mid in [k for k, t in v["seen_ts"].items() if t < now_ts - 6 * 3600]:
        for key in ("seen_ts", "last_feat", "last_bucket", "meta"):
            v[key].pop(mid, None)
    v["last_scan_utc"] = fetched
    v["last_scan_matches"] = len(seen)
    log(f"örnek={new_samples} sinyal={sent} bekleyen={len(v['pending'])} stat_istek={stats_calls} atlanan_limit={capped}")


# ----------------------------------------------------------------------------
# Özet
# ----------------------------------------------------------------------------
def summary(state):
    v = state["v6"]
    st = v["stats"]
    tot_n = sum(e["n"] for e in st["band"].values())
    tot_g = sum(e["g"] for e in st["band"].values())
    lines = [f"📊 BİRİKİMLİ BASKI ÖZETİ (v{VERSION} | pencere {WINDOW} dk)", ""]
    if tot_n == 0:
        lines.append("Henüz sonuçlanmış örnek yok.")
        send_telegram("\n".join(lines))
        return
    base, base_ci = rate_ci(tot_g, tot_n)
    lines.append(f"Tüm örnekler: n={tot_n}, gol oranı %{base:.0f} (±{base_ci:.0f})")
    lines.append("")
    lines.append("Baskı skoru bandına göre:")
    for _, _, name in BANDS:
        e = st["band"].get(name)
        if not e:
            continue
        r, ci = rate_ci(e["g"], e["n"])
        lines.append(f"• {name}: %{r:.0f} (±{ci:.0f}) n={e['n']} | kat {r / base:.2f}x" if base else f"• {name}: %{r:.0f} n={e['n']}")
    sg = st["signal"]
    lines.append("")
    if sg["n"]:
        r, ci = rate_ci(sg["g"], sg["n"])
        exp_n = sum(e["n"] * (st["minute"][k]["g"] / st["minute"][k]["n"]) for k, e in st["signal_min"].items() if k in st["minute"] and st["minute"][k]["n"])
        exp = 100 * exp_n / sg["n"]
        lines.append(f"🎯 Sinyaller: {sg['g']}✅/{sg['n'] - sg['g']}❌ (%{r:.0f} ±{ci:.0f})")
        lines.append(f"Aynı dakika gruplarında tüm gözlemler (sinyaller dahil): %{exp:.0f}")
        diff = r - exp
        lines.append(f"Fark: {diff:+.0f} puan")
        if sg["n"] < 100:
            lines.append(f"⚠️ Sinyal örneklemi {sg['n']}/100: sonuç henüz güvenilir değil.")
        elif abs(diff) <= ci:
            lines.append("➡️ Fark hata payı içinde: üstünlük kanıtlanmadı.")
        elif diff > 0:
            lines.append("➡️ Gözlenen fark pozitif. Bağımsız doğrulama gerekli.")
        else:
            lines.append("➡️ Gözlenen fark negatif. Bağımsız doğrulama gerekli.")
    else:
        lines.append("Henüz sonuçlanmış sinyal yok.")
    lines.append(f"\nİptal {st['void']} | Doğrulanamadı {st['unknown']} | Veri yok (hariç) {st['nodata']} | Bekleyen {len(v['pending'])}")
    send_telegram("\n".join(lines))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    state = load_state()
    if cmd == "summary" and os.getenv("GITHUB_EVENT_NAME") == "schedule":
        return  # Daily summary handled by V7 only
    if cmd == "summary":
        summary(state)
    elif cmd == "test":
        send_telegram(f"🤖 v{VERSION} aktif: baskı → gol ölçümü. Mod: {MODE}.")
    else:
        process(state)
    save_state(state)


if __name__ == "__main__":
    main()
