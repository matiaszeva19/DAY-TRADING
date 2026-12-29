#!/usr/bin/env python3
"""
orderflow.py — Institutional Orderflow, Time Machine & Risk Gate CLI for Wallet Perps (Walt MCP).

Pure Python 3.8+ standard library (zero pip installs, zero API keys).
Primary data source: public Binance Futures API (https://fapi.binance.com).
Automatic transparent fallback: public OKX Perpetual Swap API (https://www.okx.com)
when Binance Futures returns HTTP 451/403 due to regional IP restrictions (e.g. US cloud VMs).

Subcommands:
  analyze     <SYMBOL> --interval 15m [--source auto|binance|okx]
  timemachine <SYMBOL> --side long|short --entry E --stop S --target T [--interval 15m --horizon 32 --runs 5000 --fee-pct 0.0009 --source auto|binance|okx]
  riskcheck   --balance B --margin M --leverage L --side long|short --entry E --stop S --target T --maint-bps BPS [--fee-pct 0.0009]
"""

import argparse
import hashlib
import json
import random
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BINANCE_BASE = "https://fapi.binance.com"
OKX_BASE = "https://www.okx.com"
USER_AGENT = "Mozilla/5.0 (compatible; walt-orderflow-trader/1.0)"
HTTP_TIMEOUT = 15


class GeoBlockedError(RuntimeError):
    """Raised when Binance Futures returns HTTP 451 or 403."""


def normalize_base(raw: str) -> str:
    sym = raw.strip().upper().replace("-", "").replace("/", "")
    if sym.endswith("USDTSWAP"):
        sym = sym[:-8]
    if sym.endswith("USDT"):
        sym = sym[:-4]
    return sym


def normalize_binance_symbol(raw: str) -> str:
    return normalize_base(raw) + "USDT"


def normalize_okx_inst(raw: str) -> str:
    return f"{normalize_base(raw)}-USDT-SWAP"


def okx_bar(interval: str) -> str:
    mapping = {
        "1m": "1m",
        "3m": "3m",
        "5m": "5m",
        "15m": "15m",
        "30m": "30m",
        "1h": "1H",
        "2h": "2H",
        "4h": "4H",
        "6h": "6H",
        "12h": "12H",
        "1d": "1D",
    }
    return mapping.get(interval.lower(), "15m")


def http_get_json(base_url: str, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    url = f"{base_url}{path}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        if e.code in (451, 403):
            raise GeoBlockedError(f"HTTP {e.code} on {base_url}{path}: {body}") from e
        raise RuntimeError(f"HTTP {e.code} on {base_url}{path}: {body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error on {base_url}{path}: {e.reason}") from e


def fetch_binance(path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    return http_get_json(BINANCE_BASE, path, params)


def fetch_binance_safe(path: str, params: Optional[Dict[str, Any]] = None) -> Tuple[Any, Optional[str]]:
    try:
        return fetch_binance(path, params), None
    except Exception as exc:
        return None, str(exc)


def fetch_okx(path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    res = http_get_json(OKX_BASE, path, params)
    if str(res.get("code")) != "0":
        raise RuntimeError(f"OKX error on {path}: {res.get('msg', res)}")
    return res.get("data", [])


def fetch_okx_safe(path: str, params: Optional[Dict[str, Any]] = None) -> Tuple[Any, Optional[str]]:
    try:
        return fetch_okx(path, params), None
    except Exception as exc:
        return None, str(exc)


def parse_binance_klines(raw_klines: List[List[Any]], drop_open: bool = True) -> List[Dict[str, float]]:
    if not raw_klines:
        return []
    rows = raw_klines[:-1] if (drop_open and len(raw_klines) > 1) else raw_klines
    parsed = []
    for k in rows:
        vol = float(k[5])
        taker_buy = float(k[9])
        taker_sell = max(0.0, vol - taker_buy)
        parsed.append({
            "open_time": int(k[0]),
            "open": float(k[1]),
            "high": float(k[2]),
            "low": float(k[3]),
            "close": float(k[4]),
            "volume": vol,
            "close_time": int(k[6]),
            "delta": taker_buy - taker_sell,
        })
    return parsed


def parse_okx_klines(raw_klines: List[List[Any]]) -> List[Dict[str, float]]:
    # OKX returns newest-first: [ts, o, h, l, c, volContracts, volCcy, volCcyQuote, confirm]
    closed = [k for k in raw_klines if len(k) >= 9 and str(k[8]) == "1"]
    closed.reverse()
    parsed = []
    for k in closed:
        o = float(k[1])
        h = float(k[2])
        l = float(k[3])
        c = float(k[4])
        vol = float(k[6])  # native base currency volume
        rng = h - l
        # Intrabar delta proxy when exchange klines do not split taker buy volume
        pressure = ((c - l) - (h - c)) / rng if rng > 0 else 0.0
        parsed.append({
            "open_time": int(k[0]),
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": vol,
            "close_time": int(k[0]),
            "delta": vol * pressure,
        })
    return parsed


def fetch_okx_candles(inst_id: str, bar: str, count: int) -> List[Dict[str, float]]:
    # OKX max limit per request is 100-300 depending on endpoint; paginate cleanly if needed
    all_raw: List[List[Any]] = []
    after: Optional[str] = None
    while len(all_raw) < count + 2:
        params: Dict[str, Any] = {"instId": inst_id, "bar": bar, "limit": min(100, (count + 2) - len(all_raw))}
        if after:
            params["after"] = after
        batch = fetch_okx("/api/v5/market/candles", params)
        if not batch:
            break
        all_raw.extend(batch)
        after = str(batch[-1][0])
        if len(batch) < 100:
            break
    candles = parse_okx_klines(all_raw)
    return candles[-count:]


def compute_atr(candles: List[Dict[str, float]], period: int = 14) -> Optional[float]:
    if len(candles) < period + 1:
        return None
    trs: List[float] = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        l = candles[i]["low"]
        pc = candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = ((atr * (period - 1)) + tr) / period
    return atr


def compute_volume_profile(candles_24h: List[Dict[str, float]], bins: int = 40) -> Dict[str, Any]:
    if not candles_24h:
        return {}
    lo = min(c["low"] for c in candles_24h)
    hi = max(c["high"] for c in candles_24h)
    if hi <= lo:
        return {
            "vah": hi,
            "poc": hi,
            "val": lo,
            "lvn": [],
            "high_24h": hi,
            "low_24h": lo,
            "amt_state": "FLAT",
        }

    step = (hi - lo) / bins
    vol_bins = [0.0] * bins
    for c in candles_24h:
        b_start = max(0, min(bins - 1, int((c["low"] - lo) / step)))
        b_end = max(0, min(bins - 1, int((c["high"] - lo) / step)))
        share = c["volume"] / ((b_end - b_start) + 1)
        for b in range(b_start, b_end + 1):
            vol_bins[b] += share

    total_vol = sum(vol_bins)
    poc_idx = max(range(bins), key=lambda i: vol_bins[i])
    poc_price = lo + (poc_idx + 0.5) * step

    va_target = total_vol * 0.70
    va_vol = vol_bins[poc_idx]
    left = poc_idx
    right = poc_idx
    while va_vol < va_target and (left > 0 or right < bins - 1):
        v_left = vol_bins[left - 1] if left > 0 else -1.0
        v_right = vol_bins[right + 1] if right < bins - 1 else -1.0
        if v_right >= v_left and right < bins - 1:
            right += 1
            va_vol += vol_bins[right]
        elif left > 0:
            left -= 1
            va_vol += vol_bins[left]
        else:
            break

    val_price = lo + left * step
    vah_price = lo + (right + 1) * step

    mean_bin_vol = total_vol / bins if bins else 0.0
    lvns: List[float] = []
    for i in range(1, bins - 1):
        if vol_bins[i] < 0.40 * mean_bin_vol and vol_bins[i] <= vol_bins[i - 1] and vol_bins[i] <= vol_bins[i + 1]:
            lvns.append(round(lo + (i + 0.5) * step, 8))

    last_close = candles_24h[-1]["close"]
    dist_vah_pct = ((last_close - vah_price) / vah_price) * 100.0
    dist_val_pct = ((last_close - val_price) / val_price) * 100.0
    dist_poc_pct = ((last_close - poc_price) / poc_price) * 100.0

    # Hard Filter #2: >0.25% outside VAH/VAL on closed 15m candle
    if dist_vah_pct > 0.25:
        amt_state = "ABOVE_VAH_ACCEPTANCE"
    elif dist_vah_pct > 0.0:
        amt_state = "ABOVE_VAH_MARGINAL"
    elif dist_val_pct < -0.25:
        amt_state = "BELOW_VAL_ACCEPTANCE"
    elif dist_val_pct < 0.0:
        amt_state = "BELOW_VAL_MARGINAL"
    else:
        amt_state = "INSIDE_VALUE"

    return {
        "vah": round(vah_price, 8),
        "poc": round(poc_price, 8),
        "val": round(val_price, 8),
        "lvn": lvns[:6],
        "high_24h": round(hi, 8),
        "low_24h": round(lo, 8),
        "last_closed_15m": round(last_close, 8),
        "dist_to_vah_pct": round(dist_vah_pct, 4),
        "dist_to_val_pct": round(dist_val_pct, 4),
        "dist_to_poc_pct": round(dist_poc_pct, 4),
        "amt_state": amt_state,
    }


def classify_quadrant(price_chg_pct: float, oi_chg_pct: float) -> Tuple[str, str]:
    if price_chg_pct >= 0 and oi_chg_pct >= 0:
        return "Q1", "NEW_LONGS_CONTINUATION"
    if price_chg_pct >= 0 and oi_chg_pct < 0:
        return "Q2", "SHORT_COVERING_DO_NOT_CHASE"
    if price_chg_pct < 0 and oi_chg_pct >= 0:
        return "Q3", "NEW_SHORTS_CONTINUATION"
    return "Q4", "LONG_LIQUIDATION_WAIT_FLUSH_ABSORPTION"


def analyze_effort_vs_result(candles: List[Dict[str, float]], atr: Optional[float]) -> Dict[str, Any]:
    if len(candles) < 20 or not atr or atr <= 0:
        return {"signals": [], "latest_signal": "NONE", "cvd_divergence": "NONE"}

    recent = candles[-12:]
    ref = candles[-48:] if len(candles) >= 48 else candles
    avg_vol = statistics.mean(c["volume"] for c in ref)
    avg_abs_delta = statistics.mean(abs(c["delta"]) for c in ref)

    signals = []
    for idx, c in enumerate(recent):
        body = abs(c["close"] - c["open"])
        rng = max(1e-12, c["high"] - c["low"])
        vol_ratio = c["volume"] / avg_vol if avg_vol > 0 else 1.0
        delta_ratio = abs(c["delta"]) / avg_abs_delta if avg_abs_delta > 0 else 1.0
        body_atr = body / atr

        if vol_ratio >= 1.4 and delta_ratio >= 1.3:
            if c["delta"] < 0 and (c["close"] >= c["open"] or body_atr < 0.35 or (min(c["open"], c["close"]) - c["low"]) / rng > 0.45):
                signals.append({
                    "candles_ago": len(recent) - 1 - idx,
                    "type": "BUY_ABSORPTION",
                    "vol_ratio": round(vol_ratio, 2),
                    "delta_ratio": round(delta_ratio, 2),
                    "body_to_atr": round(body_atr, 2),
                    "close": c["close"],
                })
            elif c["delta"] > 0 and (c["close"] <= c["open"] or body_atr < 0.35 or (c["high"] - max(c["open"], c["close"])) / rng > 0.45):
                signals.append({
                    "candles_ago": len(recent) - 1 - idx,
                    "type": "SELL_ABSORPTION",
                    "vol_ratio": round(vol_ratio, 2),
                    "delta_ratio": round(delta_ratio, 2),
                    "body_to_atr": round(body_atr, 2),
                    "close": c["close"],
                })

    window = candles[-16:]
    cvd_series = []
    running = 0.0
    for c in window:
        running += c["delta"]
        cvd_series.append(running)

    cvd_div = "NONE"
    if min(c["low"] for c in window[8:]) < min(c["low"] for c in window[:8]) and min(cvd_series[8:]) > min(cvd_series[:8]):
        cvd_div = "BULLISH_CVD_DIVERGENCE"
    elif max(c["high"] for c in window[8:]) > max(c["high"] for c in window[:8]) and max(cvd_series[8:]) < max(cvd_series[:8]):
        cvd_div = "BEARISH_CVD_DIVERGENCE"

    return {
        "signals": signals[-5:],
        "latest_signal": signals[-1]["type"] if signals else "NONE",
        "cvd_divergence": cvd_div,
    }


def analyze_micro_footprint(normalized_trades: List[Tuple[float, float, bool]], big_trade_usd: float = 25000.0) -> Dict[str, Any]:
    """normalized_trades: list of (price, usd_notional, is_aggressive_sell)."""
    if not normalized_trades:
        return {}
    prices = [t[0] for t in normalized_trades]
    lo, hi = min(prices), max(prices)
    mid = (lo + hi) / 2.0
    span = hi - lo
    bucket = max(span / 20.0, mid * 0.0002) if mid > 0 else 1.0

    levels: Dict[float, Dict[str, float]] = {}
    big_buys = []
    big_sells = []
    total_buy_usd = 0.0
    total_sell_usd = 0.0

    for p, usd, is_aggr_sell in normalized_trades:
        lvl = round(round(p / bucket) * bucket, 8)
        if lvl not in levels:
            levels[lvl] = {"bid_usd": 0.0, "ask_usd": 0.0}
        if is_aggr_sell:
            levels[lvl]["bid_usd"] += usd
            total_sell_usd += usd
            if usd >= big_trade_usd:
                big_sells.append({"price": p, "usd": round(usd, 2)})
        else:
            levels[lvl]["ask_usd"] += usd
            total_buy_usd += usd
            if usd >= big_trade_usd:
                big_buys.append({"price": p, "usd": round(usd, 2)})

    sorted_lvls = sorted(levels.keys())
    avg_lvl_usd = (total_buy_usd + total_sell_usd) / max(1, len(sorted_lvls))
    min_imb_usd = max(5000.0, avg_lvl_usd * 0.5)

    buy_imbalances = []
    sell_imbalances = []
    for lvl in sorted_lvls:
        b = levels[lvl]["bid_usd"]
        a = levels[lvl]["ask_usd"]
        if a >= min_imb_usd and (b == 0 or (a / b) >= 3.0):
            buy_imbalances.append({
                "level": lvl,
                "ask_usd": round(a, 1),
                "bid_usd": round(b, 1),
                "ratio": round(a / b, 2) if b > 0 else 99.0,
            })
        elif b >= min_imb_usd and (a == 0 or (b / a) >= 3.0):
            sell_imbalances.append({
                "level": lvl,
                "bid_usd": round(b, 1),
                "ask_usd": round(a, 1),
                "ratio": round(b / a, 2) if a > 0 else 99.0,
            })

    return {
        "trades_analyzed": len(normalized_trades),
        "price_range": [round(lo, 8), round(hi, 8)],
        "aggressive_buy_usd": round(total_buy_usd, 2),
        "aggressive_sell_usd": round(total_sell_usd, 2),
        "net_delta_usd": round(total_buy_usd - total_sell_usd, 2),
        "buy_imbalances_3x": buy_imbalances[-5:],
        "sell_imbalances_3x": sell_imbalances[-5:],
        "big_trades_threshold_usd": big_trade_usd,
        "big_buys_count": len(big_buys),
        "big_buys_total_usd": round(sum(x["usd"] for x in big_buys), 2),
        "big_sells_count": len(big_sells),
        "big_sells_total_usd": round(sum(x["usd"] for x in big_sells), 2),
        "largest_big_trades": sorted(
            [{"side": "BUY", **x} for x in big_buys] + [{"side": "SELL", **x} for x in big_sells],
            key=lambda x: x["usd"],
            reverse=True,
        )[:5],
    }


def detect_layering_and_walls(levels_px_usd: List[Tuple[float, float]], side_name: str) -> Dict[str, Any]:
    if not levels_px_usd:
        return {"total_usd": 0.0, "top20_usd": 0.0, "median_level_usd": 0.0, "walls": [], "layering_zones": []}

    notionals = [u for _, u in levels_px_usd]
    med = statistics.median(notionals) if notionals else 0.0
    wall_thresh = max(med * 3.0, 1.0)
    layer_thresh = max(med * 1.5, 1.0)

    walls = [
        {"price": p, "usd": round(u, 2), "x_median": round(u / med, 2) if med > 0 else 0.0}
        for p, u in levels_px_usd
        if u >= wall_thresh
    ]
    walls.sort(key=lambda x: x["usd"], reverse=True)

    zones = []
    run: List[Tuple[float, float]] = []
    for p, u in levels_px_usd:
        if u >= layer_thresh:
            run.append((p, u))
        else:
            if len(run) >= 3:
                zones.append({
                    "side": side_name,
                    "levels": len(run),
                    "price_start": run[0][0],
                    "price_end": run[-1][0],
                    "total_usd": round(sum(x for _, x in run), 2),
                })
            run = []
    if len(run) >= 3:
        zones.append({
            "side": side_name,
            "levels": len(run),
            "price_start": run[0][0],
            "price_end": run[-1][0],
            "total_usd": round(sum(x for _, x in run), 2),
        })

    return {
        "total_usd": round(sum(notionals), 2),
        "top20_usd": round(sum(notionals[:20]), 2),
        "median_level_usd": round(med, 2),
        "walls": walls[:5],
        "layering_zones": zones[:5],
    }


def analyze_orderbook(bids_px_usd: List[Tuple[float, float]], asks_px_usd: List[Tuple[float, float]]) -> Dict[str, Any]:
    bid_info = detect_layering_and_walls(bids_px_usd, "BID")
    ask_info = detect_layering_and_walls(asks_px_usd, "ASK")

    ratio_all = bid_info["total_usd"] / ask_info["total_usd"] if ask_info["total_usd"] > 0 else 0.0
    ratio_top20 = bid_info["top20_usd"] / ask_info["top20_usd"] if ask_info["top20_usd"] > 0 else 0.0

    if ratio_all >= 1.35:
        bias = "BID_HEAVY"
    elif ratio_all <= 0.74:
        bias = "ASK_HEAVY"
    else:
        bias = "BALANCED"

    best_bid = bids_px_usd[0][0] if bids_px_usd else 0.0
    best_ask = asks_px_usd[0][0] if asks_px_usd else 0.0
    spread_bps = ((best_ask - best_bid) / best_bid * 10000.0) if best_bid > 0 else 0.0

    return {
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread_bps": round(spread_bps, 2),
        "bid_ask_ratio_top20": round(ratio_top20, 3),
        "bid_ask_ratio_100": round(ratio_all, 3),
        "book_bias": bias,
        "bids": bid_info,
        "asks": ask_info,
    }


def fetch_analyze_binance(raw_symbol: str, interval: str) -> Dict[str, Any]:
    symbol = normalize_binance_symbol(raw_symbol)
    warnings: List[str] = []

    raw_k_main = fetch_binance("/fapi/v1/klines", {"symbol": symbol, "interval": interval, "limit": 120})
    raw_k_15m = raw_k_main if interval == "15m" else fetch_binance("/fapi/v1/klines", {"symbol": symbol, "interval": "15m", "limit": 120})
    raw_k_1h = fetch_binance("/fapi/v1/klines", {"symbol": symbol, "interval": "1h", "limit": 60})
    ticker = fetch_binance("/fapi/v1/ticker/24hr", {"symbol": symbol})
    prem = fetch_binance("/fapi/v1/premiumIndex", {"symbol": symbol})
    oi_now, err = fetch_binance_safe("/fapi/v1/openInterest", {"symbol": symbol})
    if err:
        warnings.append(f"openInterest: {err}")
    oi_hist, err = fetch_binance_safe("/futures/data/openInterestHist", {"symbol": symbol, "period": interval, "limit": 30})
    if err:
        warnings.append(f"openInterestHist: {err}")
    ls_ratio, err = fetch_binance_safe("/futures/data/topLongShortPositionRatio", {"symbol": symbol, "period": interval, "limit": 10})
    if err:
        warnings.append(f"topLongShortPositionRatio: {err}")
    agg_trades = fetch_binance("/fapi/v1/aggTrades", {"symbol": symbol, "limit": 1000})
    depth = fetch_binance("/fapi/v1/depth", {"symbol": symbol, "limit": 100})

    c_main = parse_binance_klines(raw_k_main, drop_open=True)
    c_15m = parse_binance_klines(raw_k_15m, drop_open=True)
    c_1h = parse_binance_klines(raw_k_1h, drop_open=True)

    oi_native_now = float(oi_now["openInterest"]) if oi_now and "openInterest" in oi_now else None
    oi_series = [float(x["sumOpenInterest"]) for x in oi_hist] if isinstance(oi_hist, list) else []

    top_ls_latest = None
    if isinstance(ls_ratio, list) and ls_ratio:
        last_ls = ls_ratio[-1]
        top_ls_latest = {
            "long_short_ratio": float(last_ls["longShortRatio"]),
            "long_account_pct": round(float(last_ls["longAccount"]) * 100.0, 2),
            "short_account_pct": round(float(last_ls["shortAccount"]) * 100.0, 2),
        }

    norm_trades = [(float(t["p"]), float(t["p"]) * float(t["q"]), bool(t["m"])) for t in agg_trades]
    bids = [(float(p), float(p) * float(q)) for p, q in depth.get("bids", [])]
    asks = [(float(p), float(p) * float(q)) for p, q in depth.get("asks", [])]

    return {
        "data_source": "binance_futures",
        "symbol": symbol,
        "base": normalize_base(raw_symbol),
        "c_main": c_main,
        "c_15m": c_15m,
        "c_1h": c_1h,
        "last_price": float(ticker["lastPrice"]),
        "mark_price": float(prem["markPrice"]),
        "price_chg_24h": float(ticker["priceChangePercent"]),
        "funding_rate_8h_pct": float(prem["lastFundingRate"]) * 100.0,
        "oi_native_now": oi_native_now,
        "oi_series": oi_series,
        "top_ls_latest": top_ls_latest,
        "norm_trades": norm_trades,
        "bids": bids,
        "asks": asks,
        "warnings": warnings,
    }


def fetch_analyze_okx(raw_symbol: str, interval: str, fallback_reason: Optional[str] = None) -> Dict[str, Any]:
    inst_id = normalize_okx_inst(raw_symbol)
    base = normalize_base(raw_symbol)
    warnings: List[str] = []
    if fallback_reason:
        warnings.append(f"Fallback to OKX Perpetuals: {fallback_reason}")

    inst_data = fetch_okx("/api/v5/public/instruments", {"instType": "SWAP", "instId": inst_id})
    ct_val = float(inst_data[0]["ctVal"]) if inst_data else 1.0

    c_15m = fetch_okx_candles(inst_id, "15m", 115)
    c_main = c_15m if interval == "15m" else fetch_okx_candles(inst_id, okx_bar(interval), 115)
    c_1h = fetch_okx_candles(inst_id, "1H", 55)

    ticker = fetch_okx("/api/v5/market/ticker", {"instId": inst_id})[0]
    funding_rows, err = fetch_okx_safe("/api/v5/public/funding-rate", {"instId": inst_id})
    if err:
        warnings.append(f"funding-rate: {err}")
    oi_rows, err = fetch_okx_safe("/api/v5/public/open-interest", {"instId": inst_id})
    if err:
        warnings.append(f"open-interest: {err}")
    oi_hist_rows, err = fetch_okx_safe(
        "/api/v5/rubik/stat/contracts/open-interest-history",
        {"instId": inst_id, "period": okx_bar(interval), "limit": 30},
    )
    if err:
        warnings.append(f"open-interest-history: {err}")
    ls_rows, err = fetch_okx_safe(
        "/api/v5/rubik/stat/contracts/long-short-position-ratio-contract-top-trader",
        {"instId": inst_id, "period": okx_bar(interval), "limit": 10},
    )
    if err:
        warnings.append(f"top-trader-ls: {err}")

    # Fetch up to 1000 recent trades (2 pages of 500)
    trades_p1 = fetch_okx("/api/v5/market/trades", {"instId": inst_id, "limit": 500})
    trades_all = list(trades_p1)
    if len(trades_p1) == 500:
        last_tid = trades_p1[-1]["tradeId"]
        trades_p2, _ = fetch_okx_safe("/api/v5/market/history-trades", {"instId": inst_id, "type": "1", "after": last_tid, "limit": 100})
        if isinstance(trades_p2, list):
            trades_all.extend(trades_p2)

    books = fetch_okx("/api/v5/market/books", {"instId": inst_id, "sz": 100})[0]

    last_price = float(ticker["last"])
    open_24h = float(ticker["open24h"])
    price_chg_24h = ((last_price - open_24h) / open_24h * 100.0) if open_24h > 0 else 0.0
    funding_rate_8h_pct = float(funding_rows[0]["fundingRate"]) * 100.0 if funding_rows else 0.0
    oi_native_now = float(oi_rows[0]["oiCcy"]) if oi_rows else None

    # OKX oi_hist is newest-first: [ts, oiContracts, oiCcy, oiUsd]
    oi_series: List[float] = []
    if isinstance(oi_hist_rows, list) and oi_hist_rows:
        oi_series = [float(row[2]) for row in reversed(oi_hist_rows)]

    top_ls_latest = None
    if isinstance(ls_rows, list) and ls_rows:
        ratio = float(ls_rows[0][1])
        long_pct = (ratio / (1.0 + ratio)) * 100.0
        top_ls_latest = {
            "long_short_ratio": round(ratio, 4),
            "long_account_pct": round(long_pct, 2),
            "short_account_pct": round(100.0 - long_pct, 2),
        }

    norm_trades = [
        (float(t["px"]), float(t["px"]) * float(t["sz"]) * ct_val, str(t["side"]).lower() == "sell")
        for t in trades_all
    ]
    bids = [(float(row[0]), float(row[0]) * float(row[1]) * ct_val) for row in books.get("bids", [])]
    asks = [(float(row[0]), float(row[0]) * float(row[1]) * ct_val) for row in books.get("asks", [])]

    return {
        "data_source": "okx_perpetuals_fallback" if fallback_reason else "okx_perpetuals",
        "symbol": normalize_binance_symbol(raw_symbol),
        "base": base,
        "c_main": c_main,
        "c_15m": c_15m,
        "c_1h": c_1h,
        "last_price": last_price,
        "mark_price": last_price,
        "price_chg_24h": price_chg_24h,
        "funding_rate_8h_pct": funding_rate_8h_pct,
        "oi_native_now": oi_native_now,
        "oi_series": oi_series,
        "top_ls_latest": top_ls_latest,
        "norm_trades": norm_trades,
        "bids": bids,
        "asks": asks,
        "warnings": warnings,
    }


def cmd_analyze(args: argparse.Namespace) -> Dict[str, Any]:
    interval = args.interval
    source = args.source

    if source == "okx":
        raw = fetch_analyze_okx(args.symbol, interval)
    elif source == "binance":
        raw = fetch_analyze_binance(args.symbol, interval)
    else:
        try:
            raw = fetch_analyze_binance(args.symbol, interval)
        except GeoBlockedError as exc:
            raw = fetch_analyze_okx(args.symbol, interval, fallback_reason=f"Binance geo-blocked ({str(exc)[:60]})")

    c_main = raw["c_main"]
    c_15m = raw["c_15m"]
    c_1h = raw["c_1h"]
    last_price = raw["last_price"]
    price_chg_24h = raw["price_chg_24h"]
    funding_rate_8h_pct = raw["funding_rate_8h_pct"]

    atr_15m = compute_atr(c_15m, 14)
    atr_1h = compute_atr(c_1h, 14)
    # Volatility regime (inspired by CloddsBot RiskEngine): compare current 15m ATR to 24h median candle range
    ranges_24h = [c["high"] - c["low"] for c in c_15m[-96:] if c["high"] >= c["low"]]
    med_range_15m = statistics.median(ranges_24h) if ranges_24h else (atr_15m or 0.0)
    atr_ratio = (atr_15m / med_range_15m) if (atr_15m and med_range_15m > 0) else 1.0
    if atr_ratio >= 2.2:
        vol_regime = "EXTREME"
    elif atr_ratio >= 1.4:
        vol_regime = "HIGH"
    elif atr_ratio <= 0.6:
        vol_regime = "LOW"
    else:
        vol_regime = "NORMAL"
    vp_24h = compute_volume_profile(c_15m[-96:], bins=40)

    oi_series = raw["oi_series"]
    oi_chg_1h_pct = None
    oi_chg_4h_pct = None
    if len(oi_series) >= 5:
        latest_oi = oi_series[-1]
        step_1h = 4 if interval == "15m" else 1
        step_4h = 16 if interval == "15m" else 4
        if len(oi_series) > step_1h and oi_series[-1 - step_1h] > 0:
            oi_chg_1h_pct = ((latest_oi - oi_series[-1 - step_1h]) / oi_series[-1 - step_1h]) * 100.0
        if len(oi_series) > step_4h and oi_series[-1 - step_4h] > 0:
            oi_chg_4h_pct = ((latest_oi - oi_series[-1 - step_4h]) / oi_series[-1 - step_4h]) * 100.0

    p_chg_1h = ((c_15m[-1]["close"] - c_15m[-5]["close"]) / c_15m[-5]["close"]) * 100.0 if len(c_15m) >= 5 else 0.0
    p_chg_4h = ((c_15m[-1]["close"] - c_15m[-17]["close"]) / c_15m[-17]["close"]) * 100.0 if len(c_15m) >= 17 else 0.0
    cvd_1h = sum(c["delta"] for c in c_15m[-4:])
    cvd_4h = sum(c["delta"] for c in c_15m[-16:])
    cvd_24h = sum(c["delta"] for c in c_15m[-96:])

    q_1h, q_1h_desc = classify_quadrant(p_chg_1h, oi_chg_1h_pct if oi_chg_1h_pct is not None else 0.0)
    q_4h, q_4h_desc = classify_quadrant(p_chg_4h, oi_chg_4h_pct if oi_chg_4h_pct is not None else 0.0)

    effort_result = analyze_effort_vs_result(c_main, atr_15m if interval == "15m" else atr_1h)
    footprint = analyze_micro_footprint(raw["norm_trades"], big_trade_usd=25000.0)
    orderbook = analyze_orderbook(raw["bids"], raw["asks"])

    has_bid_layering = len(orderbook["bids"]["layering_zones"]) > 0
    has_ask_layering = len(orderbook["asks"]["layering_zones"]) > 0

    hard_filters = {
        "price_change_24h_pct": round(price_chg_24h, 2),
        "block_short_bid_layering_after_5pct_drop": bool(price_chg_24h <= -5.0 and (has_bid_layering or orderbook["book_bias"] == "BID_HEAVY")),
        "block_long_ask_layering_after_5pct_pump": bool(price_chg_24h >= 5.0 and (has_ask_layering or orderbook["book_bias"] == "ASK_HEAVY")),
        "amt_15m_closed_state": vp_24h.get("amt_state"),
        "q1_funding_overheated": bool(q_1h == "Q1" and funding_rate_8h_pct >= 0.04),
        "q2_short_covering_warning": bool(q_1h == "Q2" or q_4h == "Q2"),
        "extreme_volatility_warning": vol_regime == "EXTREME",
        "spread_gt_10bps_warning": orderbook["spread_bps"] > 10.0,
    }

    return {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_source": raw["data_source"],
        "symbol": raw["symbol"],
        "interval": interval,
        "price": {
            "last": last_price,
            "mark": raw["mark_price"],
            "change_24h_pct": round(price_chg_24h, 3),
            "funding_8h_pct": round(funding_rate_8h_pct, 5),
        },
        "volatility": {
            "atr_15m": round(atr_15m, 8) if atr_15m else None,
            "atr_15m_pct": round((atr_15m / last_price) * 100.0, 4) if atr_15m else None,
            "atr_1h": round(atr_1h, 8) if atr_1h else None,
            "atr_1h_pct": round((atr_1h / last_price) * 100.0, 4) if atr_1h else None,
            "atr_ratio_vs_24h_median": round(atr_ratio, 2),
            "regime": vol_regime,
        },
        "volume_profile_24h": vp_24h,
        "oi_cvd_matrix": {
            "oi_native_current": round(raw["oi_native_now"], 4) if raw["oi_native_now"] is not None else None,
            "oi_unit": raw["base"],
            "price_chg_1h_pct": round(p_chg_1h, 3),
            "oi_chg_1h_pct": round(oi_chg_1h_pct, 3) if oi_chg_1h_pct is not None else None,
            "quadrant_1h": q_1h,
            "quadrant_1h_meaning": q_1h_desc,
            "price_chg_4h_pct": round(p_chg_4h, 3),
            "oi_chg_4h_pct": round(oi_chg_4h_pct, 3) if oi_chg_4h_pct is not None else None,
            "quadrant_4h": q_4h,
            "quadrant_4h_meaning": q_4h_desc,
            "cvd_1h_native": round(cvd_1h, 4),
            "cvd_4h_native": round(cvd_4h, 4),
            "cvd_24h_native": round(cvd_24h, 4),
            "top_trader_position_ratio": raw["top_ls_latest"],
        },
        "effort_vs_result": effort_result,
        "micro_footprint": footprint,
        "orderbook_l2": orderbook,
        "hard_filters": hard_filters,
        "warnings": raw["warnings"],
    }


def cmd_timemachine(args: argparse.Namespace) -> Dict[str, Any]:
    symbol = normalize_binance_symbol(args.symbol)
    side = args.side.lower()
    entry = float(args.entry)
    stop = float(args.stop)
    target = float(args.target)
    interval = args.interval
    horizon = int(args.horizon)
    runs = int(args.runs)
    fee_pct = float(args.fee_pct)
    source = args.source

    if side == "long":
        if not (stop < entry < target):
            raise ValueError("For LONG, must satisfy stop < entry < target")
    elif side == "short":
        if not (target < entry < stop):
            raise ValueError("For SHORT, must satisfy target < entry < stop")
    else:
        raise ValueError("side must be 'long' or 'short'")

    data_source = "binance_futures"
    if source == "okx":
        candles = fetch_okx_candles(normalize_okx_inst(args.symbol), okx_bar(interval), 200)
        data_source = "okx_perpetuals"
    elif source == "binance":
        raw_k = fetch_binance("/fapi/v1/klines", {"symbol": symbol, "interval": interval, "limit": 201})
        candles = parse_binance_klines(raw_k, drop_open=True)[-200:]
    else:
        try:
            raw_k = fetch_binance("/fapi/v1/klines", {"symbol": symbol, "interval": interval, "limit": 201})
            candles = parse_binance_klines(raw_k, drop_open=True)[-200:]
        except GeoBlockedError:
            candles = fetch_okx_candles(normalize_okx_inst(args.symbol), okx_bar(interval), 200)
            data_source = "okx_perpetuals_fallback"

    if len(candles) < 30:
        raise RuntimeError(f"Insufficient historical candles ({len(candles)}) for {symbol}")

    returns = []
    for c in candles:
        o = c["open"]
        if o <= 0:
            continue
        returns.append((
            (c["high"] - o) / o,
            (c["low"] - o) / o,
            (c["close"] - o) / o,
        ))

    stop_dist = abs(entry - stop)
    target_dist = abs(target - entry)
    stop_dist_pct = stop_dist / entry
    target_dist_pct = target_dist / entry
    rr_gross = target_dist / stop_dist
    fee_drag_r = (2.0 * fee_pct) / stop_dist_pct
    rr_net = rr_gross - fee_drag_r

    seed_str = f"{symbol}|{side}|{entry}|{stop}|{target}|{interval}|{horizon}|{runs}|{candles[-1]['close_time']}"
    seed = int(hashlib.sha256(seed_str.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)

    tp_hits = 0
    sl_hits = 0
    open_end = 0
    gross_rs: List[float] = []
    net_rs: List[float] = []
    n_ret = len(returns)

    for _ in range(runs):
        price = entry
        outcome = "OPEN"
        for _step in range(horizon):
            r_hi, r_lo, r_cl = returns[rng.randrange(n_ret)]
            step_hi = price * (1.0 + r_hi)
            step_lo = price * (1.0 + r_lo)
            step_cl = price * (1.0 + r_cl)

            if side == "long":
                hit_sl = step_lo <= stop
                hit_tp = step_hi >= target
            else:
                hit_sl = step_hi >= stop
                hit_tp = step_lo <= target

            if hit_sl:
                sl_hits += 1
                gross_rs.append(-1.0)
                net_rs.append(-1.0 - fee_drag_r)
                outcome = "SL"
                break
            if hit_tp:
                tp_hits += 1
                gross_rs.append(rr_gross)
                net_rs.append(rr_gross - fee_drag_r)
                outcome = "TP"
                break
            price = step_cl

        if outcome == "OPEN":
            open_end += 1
            mtm_r = ((price - entry) / stop_dist) if side == "long" else ((entry - price) / stop_dist)
            gross_rs.append(mtm_r)
            net_rs.append(mtm_r - fee_drag_r)

    tp_pct = (tp_hits / runs) * 100.0
    sl_pct = (sl_hits / runs) * 100.0
    open_pct = (open_end / runs) * 100.0
    ev_gross_r = sum(gross_rs) / runs
    ev_net_r = sum(net_rs) / runs

    sl_to_tp_ratio = (sl_hits / tp_hits) if tp_hits > 0 else 999.0
    passes_ev = ev_net_r > 0.05
    passes_ratio = sl_to_tp_ratio <= 2.5
    passes_fee = fee_drag_r <= 0.25
    passes_all = passes_ev and passes_ratio and passes_fee

    return {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_source": data_source,
        "symbol": symbol,
        "side": side,
        "interval": interval,
        "candles_used": len(returns),
        "horizon_candles": horizon,
        "runs": runs,
        "deterministic_seed": seed,
        "setup": {
            "entry": entry,
            "stop": stop,
            "target": target,
            "stop_dist_pct": round(stop_dist_pct * 100.0, 4),
            "target_dist_pct": round(target_dist_pct * 100.0, 4),
            "rr_gross": round(rr_gross, 3),
            "fee_pct_per_side": fee_pct,
            "fee_drag_R": round(fee_drag_r, 4),
            "rr_net": round(rr_net, 3),
        },
        "results": {
            "target_first_pct": round(tp_pct, 2),
            "stop_first_pct": round(sl_pct, 2),
            "still_open_pct": round(open_pct, 2),
            "stop_to_target_ratio": round(sl_to_tp_ratio, 3),
            "ev_gross_R": round(ev_gross_r, 4),
            "ev_net_R": round(ev_net_r, 4),
        },
        "filter_check": {
            "passes_ev_gt_0_05R": passes_ev,
            "passes_sl_le_2_5x_tp": passes_ratio,
            "passes_fee_drag_le_0_25R": passes_fee,
            "verdict": "PASS" if passes_all else "BLOCK",
        },
    }


def load_config(config_path: Optional[str]) -> Dict[str, Any]:
    candidates = []
    if config_path:
        candidates.append(Path(config_path))
    script_root = Path(__file__).resolve().parents[3]
    candidates.append(script_root / "trader" / "config.json")
    candidates.append(Path.cwd() / "trader" / "config.json")

    for p in candidates:
        if p.is_file():
            with p.open("r", encoding="utf-8") as f:
                return json.load(f)
    raise FileNotFoundError(f"Could not find trader/config.json in {[str(c) for c in candidates]}")


def cmd_riskcheck(args: argparse.Namespace) -> Dict[str, Any]:
    cfg = load_config(args.config)
    balance = float(args.balance)
    margin = float(args.margin)
    leverage = float(args.leverage)
    side = args.side.lower()
    entry = float(args.entry)
    stop = float(args.stop) if args.stop is not None else None
    target = float(args.target)
    maint_bps = float(args.maint_bps)
    fee_pct = float(args.fee_pct)
    daily_loss = float(args.daily_loss)
    trades_today = int(args.trades_today)

    violations: List[str] = []

    if cfg.get("require_stop", True) and stop is None:
        violations.append("STOP_REQUIRED: require_stop is true in config.json")
        return {"verdict": "BLOCK", "violations": violations}

    assert stop is not None
    if side == "long":
        if not (stop < entry < target):
            violations.append("GEOMETRY_INVALID: For LONG, require stop < entry < target")
    elif side == "short":
        if not (target < entry < stop):
            violations.append("GEOMETRY_INVALID: For SHORT, require target < entry < stop")
    else:
        violations.append("SIDE_INVALID: side must be 'long' or 'short'")

    if violations:
        return {"verdict": "BLOCK", "violations": violations}

    # Real Walt notional: margin = notional/leverage + notional*fee_pct
    notional = margin / ((1.0 / leverage) + fee_pct)
    qty = notional / entry
    stop_dist_pct = abs(entry - stop) / entry
    target_dist_pct = abs(target - entry) / entry

    fee_roundtrip_usd = notional * (2.0 * fee_pct)
    fee_drag_r = (2.0 * fee_pct) / stop_dist_pct

    gross_loss_usd = notional * stop_dist_pct
    net_loss_usd = gross_loss_usd + fee_roundtrip_usd
    gross_profit_usd = notional * target_dist_pct
    net_profit_usd = gross_profit_usd - fee_roundtrip_usd

    rr_gross = gross_profit_usd / gross_loss_usd if gross_loss_usd > 0 else 0.0
    rr_net = net_profit_usd / net_loss_usd if net_loss_usd > 0 else 0.0

    mmr = maint_bps / 10000.0
    if side == "long":
        liq_price = entry * (1.0 - (1.0 / leverage) + mmr)
    else:
        liq_price = entry * (1.0 + (1.0 / leverage) - mmr)

    liq_dist_pct = abs(entry - liq_price) / entry
    liq_safety_ratio = liq_dist_pct / stop_dist_pct if stop_dist_pct > 0 else 0.0

    cash_after_margin = balance - margin
    cash_buffer_pct_actual = (cash_after_margin / balance * 100.0) if balance > 0 else 0.0
    margin_pct_of_balance = (margin / balance * 100.0) if balance > 0 else 100.0

    min_order_usd = float(cfg["min_order_usd"])
    max_leverage = float(cfg["max_leverage"])
    max_margin_pct = float(cfg["max_margin_pct_of_balance"])
    min_cash_buffer_pct = float(cfg["cash_buffer_pct"])
    max_loss_trade = float(cfg["max_loss_per_trade_usd"])
    max_daily_loss = float(cfg["max_daily_loss_usd"])
    max_trades_day = int(cfg["max_trades_per_day"])
    max_fee_drag_r = float(cfg["max_fee_drag_r"])
    min_rr = float(cfg["min_reward_risk"])
    min_liq_ratio = float(cfg["min_liq_safety_ratio"])

    if notional < min_order_usd:
        violations.append(f"MIN_ORDER: notional ${notional:.2f} < min_order_usd ${min_order_usd:.2f}")
    if leverage > max_leverage:
        violations.append(f"MAX_LEVERAGE: {leverage}x > max_leverage {max_leverage}x")
    if margin_pct_of_balance > max_margin_pct:
        violations.append(f"MAX_MARGIN_PCT: {margin_pct_of_balance:.2f}% > {max_margin_pct:.2f}%")
    if cash_buffer_pct_actual < min_cash_buffer_pct:
        violations.append(f"CASH_BUFFER: remaining cash {cash_buffer_pct_actual:.2f}% < {min_cash_buffer_pct:.2f}%")
    if net_loss_usd > max_loss_trade:
        violations.append(f"MAX_LOSS_PER_TRADE: net loss ${net_loss_usd:.4f} > ${max_loss_trade:.2f}")
    if (daily_loss + net_loss_usd) > max_daily_loss:
        violations.append(f"MAX_DAILY_LOSS: projected daily loss ${daily_loss + net_loss_usd:.4f} > ${max_daily_loss:.2f}")
    if trades_today >= max_trades_day:
        violations.append(f"MAX_TRADES_PER_DAY: trades_today {trades_today} >= {max_trades_day}")
    if fee_drag_r > max_fee_drag_r:
        violations.append(f"FEE_DRAG_R: {fee_drag_r:.4f}R > max_fee_drag_r {max_fee_drag_r:.2f}R")
    if rr_net < min_rr:
        violations.append(f"MIN_REWARD_RISK_NET: net R:R {rr_net:.3f} < min_reward_risk {min_rr:.2f}")
    if liq_safety_ratio < min_liq_ratio:
        violations.append(f"LIQ_SAFETY_RATIO: {liq_safety_ratio:.2f}x < min_liq_safety_ratio {min_liq_ratio:.2f}x")
    if side == "long" and stop <= liq_price:
        violations.append(f"STOP_BEYOND_LIQ: stop {stop} <= est liq {liq_price:.6f}")
    if side == "short" and stop >= liq_price:
        violations.append(f"STOP_BEYOND_LIQ: stop {stop} >= est liq {liq_price:.6f}")

    return {
        "verdict": "PASS" if not violations else "BLOCK",
        "inputs": {
            "balance_usd": balance,
            "margin_usd": margin,
            "leverage": leverage,
            "side": side,
            "entry": entry,
            "stop": stop,
            "target": target,
            "maint_bps": maint_bps,
            "fee_pct_per_side": fee_pct,
            "daily_loss_usd": daily_loss,
            "trades_today": trades_today,
        },
        "metrics": {
            "walt_notional_usd": round(notional, 4),
            "qty": round(qty, 8),
            "stop_dist_pct": round(stop_dist_pct * 100.0, 4),
            "target_dist_pct": round(target_dist_pct * 100.0, 4),
            "fee_roundtrip_usd": round(fee_roundtrip_usd, 4),
            "fee_drag_R": round(fee_drag_r, 4),
            "gross_loss_usd": round(gross_loss_usd, 4),
            "net_loss_usd": round(net_loss_usd, 4),
            "gross_profit_usd": round(gross_profit_usd, 4),
            "net_profit_usd": round(net_profit_usd, 4),
            "rr_gross": round(rr_gross, 3),
            "rr_net": round(rr_net, 3),
            "est_liquidation_price": round(liq_price, 6),
            "liq_dist_pct": round(liq_dist_pct * 100.0, 4),
            "liq_safety_ratio": round(liq_safety_ratio, 3),
            "margin_pct_of_balance": round(margin_pct_of_balance, 2),
            "remaining_cash_buffer_pct": round(cash_buffer_pct_actual, 2),
        },
        "violations": violations,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Walt Orderflow Trader CLI (stdlib only)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze live perpetual futures orderflow for a symbol")
    p_an.add_argument("symbol", help="Symbol e.g. BTC or BTCUSDT")
    p_an.add_argument("--interval", default="15m", help="Kline interval (default: 15m)")
    p_an.add_argument("--source", default="auto", choices=["auto", "binance", "okx"])

    p_tm = sub.add_parser("timemachine", help="Deterministic Monte Carlo bootstrap over last 200 closed candles")
    p_tm.add_argument("symbol", help="Symbol e.g. BTC or BTCUSDT")
    p_tm.add_argument("--side", required=True, choices=["long", "short"])
    p_tm.add_argument("--entry", required=True, type=float)
    p_tm.add_argument("--stop", required=True, type=float)
    p_tm.add_argument("--target", required=True, type=float)
    p_tm.add_argument("--interval", default="15m")
    p_tm.add_argument("--horizon", type=int, default=32)
    p_tm.add_argument("--runs", type=int, default=5000)
    p_tm.add_argument("--fee-pct", type=float, default=0.0009)
    p_tm.add_argument("--source", default="auto", choices=["auto", "binance", "okx"])

    p_rc = sub.add_parser("riskcheck", help="PASS/BLOCK risk gate reading trader/config.json")
    p_rc.add_argument("--balance", required=True, type=float)
    p_rc.add_argument("--margin", required=True, type=float)
    p_rc.add_argument("--leverage", required=True, type=float)
    p_rc.add_argument("--side", required=True, choices=["long", "short"])
    p_rc.add_argument("--entry", required=True, type=float)
    p_rc.add_argument("--stop", required=True, type=float)
    p_rc.add_argument("--target", required=True, type=float)
    p_rc.add_argument("--maint-bps", required=True, type=float)
    p_rc.add_argument("--fee-pct", type=float, default=0.0009)
    p_rc.add_argument("--daily-loss", type=float, default=0.0)
    p_rc.add_argument("--trades-today", type=int, default=0)
    p_rc.add_argument("--config", default=None, help="Optional path to config.json")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "analyze":
            out = cmd_analyze(args)
        elif args.command == "timemachine":
            out = cmd_timemachine(args)
        elif args.command == "riskcheck":
            out = cmd_riskcheck(args)
        else:
            parser.error("Unknown command")
            return 2
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
