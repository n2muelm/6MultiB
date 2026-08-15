"""
in_technical.py — 6MultiB technical tier: INDIA POSITIONAL (weekly VCP).

Engine 2 for 8POS (the India positional delivery repo, mirroring 7USPos):

  POSITIONAL  close > EMA20 > EMA50, rising EMA50 slope, entry within
              +12% of EMA50, and (weekly Mega VCP door OR daily Wave-3
              impulse OR near 50-day high).
              Stop-loss = EMA50 x 0.995 (EMA-ladder rung 2), floor 1.5%.

  WATCH       Wave-3 structure detected but close below EMA50 — no valid
              ladder stop, reported watch-only (never traded).

Engine 1 = the 6MultiB fundamental gate (internal 4★/5★ results AND
order/contract events — the existing multi-factor ratings).

Risk: ₹5,000 INR per trade → qty = floor(5000 / sl_pts / 10) * 10, min 10.
Guard rails: price >= ₹50, 20-day avg volume >= 100k, market cap >= ₹500 Cr.
Weekly VCP composite: NIFTY regime + 26-week RS vs NIFTY (2Swing c12/c13
convention), identical 12-point structure to the 4US weekly engine.
Daily/weekly bars cached 18h in the scanner's SQLite (tech_cache table).
"""

import json
import math
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import requests

YAHOO_CHART = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    "?range={period}&interval={interval}"
)
REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (6MultiB-8POS technical tier)",
    "Accept": "application/json",
}

MIN_PRICE = 50.0
MIN_AVG_VOLUME = 100_000
MIN_MARKET_CAP_CR = 500.0

RISK_INR = 5000
SL_BUFFER = 0.995
MIN_SL_DIST_PCT = 1.5
POS_EMA50_DIST_MAX_PCT = 12.0
POS_NEAR_50D_HIGH_PCT = 3.0

MAX_PER_CATEGORY = 10
CACHE_TTL_HOURS = 18
FETCH_PAUSE_SECONDS = 0.15


# --------------------------------------------------------------------------- #
# series math
# --------------------------------------------------------------------------- #
def _ema(values: List[float], span: int) -> List[float]:
    if len(values) < span:
        return []
    alpha = 2.0 / (span + 1)
    out = [float(values[0])]
    for v in values[1:]:
        out.append(alpha * float(v) + (1 - alpha) * out[-1])
    return out


def _sma(values: List[float], span: int) -> List[float]:
    if len(values) < span:
        return []
    out, window = [], []
    for v in values:
        window.append(float(v))
        if len(window) > span:
            window.pop(0)
        out.append(sum(window) / len(window))
    return out


def _slope_pct(series: List[float], lookback: int = 5) -> float:
    if len(series) < lookback + 1 or series[-1 - lookback] == 0:
        return 0.0
    return (series[-1] - series[-1 - lookback]) / series[-1 - lookback] * 100.0


def find_zigzag_pivots(highs, lows, window: int = 7) -> List[dict]:
    pivots = []
    n = len(highs)
    for i in range(window, n - window):
        h, l = highs[i], lows[i]
        if h == max(highs[i - window : i + window + 1]):
            pivots.append({"idx": i, "type": "H", "price": h})
        elif l == min(lows[i - window : i + window + 1]):
            pivots.append({"idx": i, "type": "L", "price": l})
    return pivots


def evaluate_wave3(pivots: List[dict], close: float) -> tuple:
    """Wave-3 impulse on DAILY pivots: L->H->L, W2 low > W0 low,
    W2 retrace 38.2%-88.6%, current close >= W1 high."""
    if len(pivots) < 3:
        return False, ""
    for i in range(len(pivots) - 3, -1, -1):
        p0, p1, p2 = pivots[i], pivots[i + 1], pivots[i + 2]
        if p0["type"] == "L" and p1["type"] == "H" and p2["type"] == "L":
            w0_low, w1_high, w2_low = p0["price"], p1["price"], p2["price"]
            if w2_low <= w0_low:
                continue
            leg = max(w1_high - w0_low, 1e-9)
            retrace = (w1_high - w2_low) / leg
            if 0.382 <= retrace <= 0.886 and close >= w1_high * 0.99:
                return True, "Wave3"
    return False, ""


def evaluate_weekly_vcp(closes, highs, lows, volumes, nifty_meta: dict) -> Optional[dict]:
    """Engine-2 weekly Mega VCP (2Swing port, NIFTY benchmark)."""
    closes = [float(c) for c in closes if c is not None]
    highs = [float(h) if h is not None else c for h, c in zip(highs, closes)]
    lows = [float(l) if l is not None else c for l, c in zip(lows, closes)]
    volumes = [float(v) if v is not None else 0 for v in volumes]
    if len(closes) < 60:
        return None

    curr_close = closes[-1]
    curr_vol = volumes[-1]
    if curr_close <= MIN_PRICE or curr_vol <= MIN_AVG_VOLUME / 2:
        return None

    def rng_pct(lo: int, hi) -> float:
        seg_h = highs[lo:hi] or highs[-3:]
        seg_l = lows[lo:hi] or lows[-3:]
        return (max(seg_h) - min(seg_l)) / curr_close * 100

    w1 = rng_pct(-3, None)
    w2 = rng_pct(-8, -3)
    w3 = rng_pct(-20, -8)
    coil = (w1 < w2) and (w2 < w3)

    v3 = sum(volumes[-3:]) / 3
    v8 = sum(volumes[-8:]) / 8
    v3_prev = sum(volumes[-6:-3]) / 3 if len(volumes) >= 6 else v3
    dry = (v3 < v8) and (v3 < v3_prev)

    wsma10 = _sma(closes, 10)
    wsma30 = _sma(closes, 30)
    wsma40 = _sma(closes, 40)
    if not wsma40:
        return None
    w10, w30, w40 = wsma10[-1], wsma30[-1], wsma40[-1]

    high52w = max(highs[-52:])
    low52w = min(lows[-52:])

    c1 = curr_close > w30 and curr_close > w40
    c2 = w30 > w40
    c3 = w40 > wsma40[-5]
    c4 = w30 > wsma30[-5]
    c5 = curr_close >= high52w * 0.75
    c6 = curr_close >= low52w * 1.30
    c7 = curr_close > w10
    c8 = curr_close >= MIN_PRICE
    c9 = curr_vol >= MIN_AVG_VOLUME / 2
    nifty_close = float(nifty_meta.get("close") or 0)
    nifty_sma30 = float(nifty_meta.get("sma30") or 0)
    c10 = bool(nifty_close > 0 and nifty_sma30 > 0 and nifty_close > nifty_sma30)
    ret26 = curr_close / closes[-27] if len(closes) >= 27 and closes[-27] > 0 else 1.0
    nifty_ret26 = float(nifty_meta.get("ret26") or 1.0)
    c11 = ret26 > nifty_ret26
    c12 = coil and dry

    score = sum([c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11, c12])
    stage2 = bool(c1 and c2 and w10 > w30)
    door = bool(score >= 10 and (coil or (c1 and c2 and c7)))
    stars = 5 if (score >= 11 and coil) else (4 if score >= 10 else 0)

    return {
        "score": score,
        "coil": coil,
        "dry": dry,
        "stage2": stage2,
        "door": door,
        "stars": stars,
        "w1_pct": round(w1, 2),
        "w2_pct": round(w2, 2),
        "w3_pct": round(w3, 2),
    }


def compute_profile(tv_symbol: str, closes, highs, lows, volumes) -> Optional[dict]:
    closes = [float(c) for c in closes if c is not None]
    highs = [float(h) if h is not None else c for h, c in zip(highs, closes)]
    lows = [float(l) if l is not None else c for l, c in zip(lows, closes)]
    if len(closes) < 60:
        return None
    ema10 = _ema(closes, 10)
    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    if not ema50:
        return None
    close = closes[-1]
    e10, e20, e50 = ema10[-1], ema20[-1], ema50[-1]
    vol_tail = [float(v) for v in volumes[-20:] if v is not None]
    avg_volume = sum(vol_tail) / len(vol_tail) if vol_tail else 0.0
    pivots = find_zigzag_pivots(highs, lows)
    wave3, wave_label = evaluate_wave3(pivots, close)
    high_50d = max(highs[-50:]) if len(highs) >= 50 else max(highs)
    return {
        "symbol": tv_symbol,
        "close": round(close, 4),
        "ema10": round(e10, 4),
        "ema20": round(e20, 4),
        "ema50": round(e50, 4),
        "ema50_slope_pct": round(_slope_pct(ema50), 3),
        "wave3": wave3,
        "wave_label": wave_label,
        "avg_volume_20d": round(avg_volume, 0),
        "dist_ema50_pct": round((close - e50) / e50 * 100, 2) if e50 else 0.0,
        "near_50d_high": close >= high_50d * (1 - POS_NEAR_50D_HIGH_PCT / 100.0),
    }


def _entry_plan(close: float, sl_raw: float, risk_inr: int = RISK_INR) -> dict:
    sl = min(sl_raw, close * (1 - MIN_SL_DIST_PCT / 100.0))
    sl_pts = close - sl
    qty = max(10, int(math.floor(risk_inr / sl_pts / 10.0) * 10)) if sl_pts > 0 else 0
    return {"sl": round(sl, 2), "sl_pts": round(sl_pts, 2), "qty": qty, "risk_inr": risk_inr}


def classify_positional(profile: dict, vcp: Optional[dict]) -> Optional[dict]:
    """POSITIONAL only (SWING belongs to 2Swing). Returns plan or None."""
    if not profile:
        return None
    close = profile["close"]
    if close < MIN_PRICE:
        return None
    if profile["avg_volume_20d"] < MIN_AVG_VOLUME:
        return None
    e20, e50 = profile["ema20"], profile["ema50"]
    vcp_trigger = bool(vcp and vcp.get("door") and vcp.get("stage2"))
    if (
        close > e50
        and e20 > e50
        and profile["ema50_slope_pct"] > 0
        and profile["dist_ema50_pct"] <= POS_EMA50_DIST_MAX_PCT
        and (profile["wave3"] or profile["near_50d_high"] or vcp_trigger)
    ):
        plan = _entry_plan(close, e50 * SL_BUFFER)
        if vcp_trigger:
            trigger = (
                f"Weekly VCP score {vcp['score']}/12 "
                f"(coil {vcp['w1_pct']}%<{vcp['w2_pct']}%<{vcp['w3_pct']}%)"
            )
        elif profile["wave3"]:
            trigger = "Wave-3 impulse"
        else:
            trigger = "near 50-day high"
        result = {
            "category": "POSITIONAL",
            "entry": round(close, 2),
            "stop_ema": "EMA50",
            "reason": f"EMA20>EMA50 stack, EMA50 slope +{profile['ema50_slope_pct']}%, {trigger}",
            **plan,
        }
        if vcp and vcp.get("stars"):
            result["vcp_stars"] = vcp["stars"]
            if vcp.get("dry") and "VCP" in result["reason"]:
                result["reason"] += " • VCP dry-up"
        return result
    return None


def watchlist_note(profile: dict) -> Optional[dict]:
    if profile.get("wave3") and profile["close"] < profile["ema50"]:
        return {
            "tv_symbol": profile["symbol"],
            "close": profile["close"],
            "ema50": profile["ema50"],
            "note": (
                "Wave-3 structure detected but close is below EMA50 — "
                "no valid EMA-ladder stop (EMA50 is above entry). Watch-only."
            ),
        }
    return None


# --------------------------------------------------------------------------- #
# fetching + caching
# --------------------------------------------------------------------------- #
def _yahoo_symbol(tv_symbol: str) -> Optional[str]:
    """NSE:XXX -> XXX.NS, BSE:XXX -> XXX.BO."""
    parts = str(tv_symbol).split(":", 1)
    ticker = (parts[1] if len(parts) == 2 else parts[0]).strip().upper()
    if not ticker:
        return None
    prefix = parts[0].upper() if len(parts) == 2 else "NSE"
    return f"{ticker}.{'NS' if prefix == 'NSE' else 'BO'}"


def _fetch(symbol: str, period: str, interval: str) -> Optional[dict]:
    try:
        response = requests.get(
            YAHOO_CHART.format(symbol=symbol, period=period, interval=interval),
            headers=REQUEST_HEADERS,
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        result = (payload.get("chart") or {}).get("result") or []
        if not result:
            return None
        quote = (result[0].get("indicators") or {}).get("quote") or [{}]
        return {
            "closes": quote[0].get("close") or [],
            "highs": quote[0].get("high") or [],
            "lows": quote[0].get("low") or [],
            "volumes": quote[0].get("volume") or [],
        }
    except (requests.RequestException, ValueError, KeyError):
        return None


def ensure_cache_table(conn: sqlite3.Connection):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS tech_cache("
        "symbol TEXT PRIMARY KEY, payload TEXT, fetched_at TEXT)"
    )
    conn.commit()


def cached(conn: sqlite3.Connection, key: str) -> Optional[dict]:
    try:
        row = conn.execute(
            "SELECT payload, fetched_at FROM tech_cache WHERE symbol=?", (key,)
        ).fetchone()
        if row:
            fetched = datetime.fromisoformat(row[1])
            if datetime.now(timezone.utc) - fetched < timedelta(hours=CACHE_TTL_HOURS):
                return json.loads(row[0])
    except (ValueError, TypeError):
        pass
    return None


def store(conn: sqlite3.Connection, key: str, payload: dict):
    conn.execute(
        "INSERT OR REPLACE INTO tech_cache VALUES(?,?,?)",
        (key, json.dumps(payload), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()


def nifty_weekly_meta(conn: sqlite3.Connection) -> dict:
    key = "BENCHMARK:NIFTY:WEEKLY"
    data = cached(conn, key)
    if data:
        closes = [c for c in data.get("closes", []) if c is not None]
        sma30 = _sma(closes, 30)
        return {
            "close": closes[-1],
            "sma30": sma30[-1] if sma30 else 0,
            "ret26": closes[-1] / closes[-27] if len(closes) >= 27 and closes[-27] > 0 else 1.0,
        }
    data = _fetch("%5ENSEI", "5y", "1wk")
    if not data:
        return {}
    store(conn, key, data)
    closes = [c for c in data.get("closes", []) if c is not None]
    sma30 = _sma(closes, 30)
    return {
        "close": closes[-1],
        "sma30": sma30[-1] if sma30 else 0,
        "ret26": closes[-1] / closes[-27] if len(closes) >= 27 and closes[-27] > 0 else 1.0,
    }


def classify_events(
    conn: sqlite3.Connection, alerts4: List[dict]
) -> Dict[str, List[dict]]:
    """
    alerts4: list of 6MultiB full_json entries (get_top(min_rating=4)).
    Returns {"POSITIONAL": [...], "WATCH": [...]}.
    """
    ensure_cache_table(conn)
    nifty_meta = nifty_weekly_meta(conn)
    tier: Dict[str, List[dict]] = {"POSITIONAL": [], "WATCH": []}

    # Dedupe alerts by tv_symbol: keep the highest star rating, then the
    # most recent filing (same stock can file both NSE and BSE events).
    best: Dict[str, dict] = {}
    for alert in alerts4:
        sym = alert.get("tv_symbol") or ""
        if not sym:
            continue
        stars = int((alert.get("rating") or {}).get("stars") or alert.get("star_rating") or 0)
        if stars < 4:
            continue
        prev = best.get(sym)
        if prev is None:
            best[sym] = alert
            continue
        prev_stars = int((prev.get("rating") or {}).get("stars") or prev.get("star_rating") or 0)
        if stars > prev_stars:
            best[sym] = alert
        elif stars == prev_stars:
            prev_time = str(prev.get("filing_time") or "")
            this_time = str(alert.get("filing_time") or "")
            if this_time > prev_time:
                best[sym] = alert

    for alert in best.values():
        tv_symbol = alert.get("tv_symbol") or ""
        if not tv_symbol:
            continue
        try:
            price = float(alert.get("price") or 0)
            market_cap = float(alert.get("market_cap_cr") or 0)
        except (TypeError, ValueError):
            continue
        stars = int((alert.get("rating") or {}).get("stars") or alert.get("star_rating") or 0)
        if stars < 4 or price < MIN_PRICE or market_cap < MIN_MARKET_CAP_CR:
            continue

        ysym = _yahoo_symbol(tv_symbol)
        if not ysym:
            continue

        daily = cached(conn, f"{tv_symbol}:DAILY")
        if daily is None:
            daily = _fetch(ysym, "2y", "1d")
            time.sleep(FETCH_PAUSE_SECONDS)
            if daily:
                store(conn, f"{tv_symbol}:DAILY", daily)
        if not daily:
            continue
        profile = compute_profile(tv_symbol, daily["closes"], daily["highs"], daily["lows"], daily["volumes"])
        if not profile:
            continue

        vcp = None
        if profile["close"] > profile["ema50"]:
            weekly = cached(conn, f"{tv_symbol}:WEEKLY")
            if weekly is None:
                weekly = _fetch(ysym, "5y", "1wk")
                time.sleep(FETCH_PAUSE_SECONDS)
                if weekly:
                    store(conn, f"{tv_symbol}:WEEKLY", weekly)
            if weekly:
                vcp = evaluate_weekly_vcp(
                    weekly["closes"], weekly["highs"], weekly["lows"],
                    weekly["volumes"], nifty_meta,
                )

        plan = classify_positional(profile, vcp)
        if plan:
            tier["POSITIONAL"].append(
                {
                    "tv_symbol": tv_symbol,
                    "company_name": alert.get("company") or "",
                    "stars": stars,
                    "trigger_type": alert.get("trigger_type", "RESULT"),
                    "recognized_on": (alert.get("profile") or {}).get("recognized_on", ""),
                    "vcp_score": vcp.get("score") if vcp else None,
                    "vcp_coil": vcp.get("coil") if vcp else None,
                    **plan,
                }
            )
            continue
        note = watchlist_note(profile)
        if note:
            note["stars"] = stars
            note["company_name"] = alert.get("company") or ""
            note["trigger_type"] = alert.get("trigger_type", "RESULT")
            tier["WATCH"].append(note)

    tier["POSITIONAL"].sort(key=lambda x: (-x["stars"], x["sl_pts"]))
    tier["POSITIONAL"] = tier["POSITIONAL"][:MAX_PER_CATEGORY]
    tier["WATCH"].sort(key=lambda x: -(x.get("stars") or 0))
    tier["WATCH"] = tier["WATCH"][:20]
    return tier
