#!/usr/bin/env python3
"""
Chartyaan Daily — Oracle side. Reads today's scan outputs (read-only) and writes ONE small JSON bundle
for the video builder. Standard library only (no installs on the trading server).

  python3 make_bundle.py                 # today (IST), prints path of the bundle
  python3 make_bundle.py 2026-12-04      # a given date
  python3 make_bundle.py 2026-12-04 -    # print the JSON to stdout

PRIVACY / SEBI: only "level to watch" (trigger/pivot) and "invalidation" (stop) leave this machine.
Never exported: entry/target/T1/T2, qty, book/trail qty, capital deployed, risk amount, positions.
"""
import csv, glob, json, os, sqlite3, sys, datetime as dt

HOME = os.path.expanduser("~")
TB = os.path.join(HOME, "trading_bot")
DB = os.path.join(HOME, "market_data", "daily.sqlite")
OUT = os.path.join(HOME, "chartyaan_daily", "bundles")
BARS = 160                      # daily candles per symbol for the charts

def f(x, nd=2):
    try:
        return round(float(x), nd)
    except (TypeError, ValueError):
        return None

def read_csv(p):
    if not os.path.exists(p):
        return []
    with open(p, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))

def momentum(day):
    rows = read_csv(os.path.join(TB, "reports", f"momentum_scan_{day.replace('-', '')}.csv"))
    state = {}
    try:
        state = json.load(open(os.path.join(TB, "reports", "watchlist_state.json")))
    except Exception:
        pass
    out = []
    for r in rows:
        s = r["symbol"]
        out.append({"symbol": s, "close": f(r["close"]), "score": f(r["score"], 1),
                    "perf_1m": f(r["perf_1m"], 1), "perf_3m": f(r["perf_3m"], 1),
                    "from_52wh": f(r["pct_from_52wh"], 1), "tight_pct": f(r["tight_pct"], 1),
                    "atr_c": f(r["atr_contraction"]), "vol_dryup": f(r["vol_dryup"]),
                    "level": f(r["trigger"]), "invalid": f(r["stop"]),
                    "level_dist": f(r["dist_trig"], 1), "risk_pct": f(r["risk_pct"], 1),
                    "days_on_list": (state.get(s) or {}).get("days_on_list"),
                    "new": (state.get(s) or {}).get("first_seen") == day})
    out.sort(key=lambda x: -(x["score"] or 0))
    # same filter as the Telegram "TOP 3 ACTIONABLE": level < 3.5% away, risk < 8%, ATR contraction < 1
    top = [x for x in out if (x["level_dist"] or 99) < 3.5 and (x["risk_pct"] or 99) < 8 and (x["atr_c"] or 9) < 1.0][:3]
    return {"rows": out, "top": [x["symbol"] for x in top]}

def vcp(day):
    rows = [r for r in read_csv(os.path.join(TB, "minervini_scanner", "scan_results.csv")) if r["date"] == day]
    out = []
    for r in rows:
        if r["state"] not in ("BREAKOUT", "NEAR"):
            continue
        out.append({"symbol": r["symbol"], "state": r["state"], "rs": int(float(r["rs"])), "close": f(r["cmp"]),
                    "level": f(r["pivot"]), "level_dist": f(-float(r["dist_to_pivot_%"]), 2),
                    "invalid": f(r["sl"]), "ext_50dma": f(r["ext_50dma_%"], 1), "from_52wh": f(r["pct_from_52wH"], 1),
                    "mcap_cr": int(float(r["mcap_cr"] or 0))})
    br = [x for x in out if x["state"] == "BREAKOUT"]
    near = sorted([x for x in out if x["state"] == "NEAR"], key=lambda x: abs(x["level_dist"] or 99))[:10]
    return {"breakouts": br, "near": near}

def ema(day):
    out = []
    for r in read_csv(os.path.join(HOME, "swing_ema", "signals_log.csv")):
        if r.get("signal_date") != day:
            continue
        out.append({"symbol": r["symbol"].replace(".NS", ""), "sector": r["sector"].replace("NIFTY_", "").replace("_", " "),
                    "pattern": r["pattern"], "close": f(r["ltp"]), "ema20": f(r["ema20"]), "ema50": f(r["ema50"]),
                    "rsi": f(r["rsi"], 1), "vol_x": f(r["vol_x_avg"]),
                    "pullback_pct": f(r["pullback_depth_pct"], 1),
                    "level": f(r["entry"]), "invalid": f(r["sl"]), "risk_pct": f(r["sl_pct"], 1)})
    seen, uniq = set(), []
    for x in out:                       # the log repeats a row when the scanner runs twice
        if x["symbol"] not in seen:
            seen.add(x["symbol"]); uniq.append(x)
    return uniq

def ipo(day):
    rows = read_csv(os.path.join(TB, "minervini_scanner", "ipo_scan_results.csv"))
    if not rows:
        return None
    d0 = rows[0]["date"]
    if (dt.date.fromisoformat(day) - dt.date.fromisoformat(d0)).days > 6:
        return None
    br = [{"symbol": r["symbol"], "rs": int(float(r["rs"])), "close": f(r["cmp"]), "level": f(r["pivot"]),
           "invalid": f(r["sl"]), "state": r["state"]} for r in rows if r["state"] in ("BREAKOUT", "NEAR")]
    return {"date": d0, "rows": br[:8]}

def ohlc(symbols, day):
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = {}
    for s in symbols:
        rows = c.execute("select d, open, high, low, close, volume from daily where symbol=? and d<=? order by d desc limit ?",
                         (s, day, BARS)).fetchall()
        if rows:
            out[s] = [[d, round(o, 2), round(h, 2), round(l, 2), round(cl, 2), int(v or 0)] for d, o, h, l, cl, v in rows[::-1]]
    c.close()
    return out

def market_open(day):
    """True if the daily store has a candle for `day` (False = market holiday, or daily_store.py did not run)."""
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return any(c.execute("select 1 from daily where symbol=? and d=?", (s, day)).fetchone()
                   for s in ("RELIANCE", "HDFCBANK", "INFY", "SBIN", "ITC"))
    finally:
        c.close()

def nifty_days(day, n=4):
    """Last few Nifty daily candles built from the broker 1-minute file (backup when Yahoo misses a day)."""
    p = os.path.join(HOME, "market_data", "nifty_1m.csv")
    try:
        with open(p, "rb") as fh:
            fh.seek(max(os.path.getsize(p) - 250_000, 0))
            rows = [l.split(",") for l in fh.read().decode("utf-8", "ignore").splitlines()[1:]]
    except OSError:
        return []
    out = {}
    for r in rows:
        if len(r) < 5 or r[0][:10] > day:
            continue
        o, h, l, c = map(float, r[1:5])
        d = out.setdefault(r[0][:10], [r[0][:10], o, h, l, c, 0, r[0][11:16]])
        d[2], d[3], d[4], d[6] = max(d[2], h), min(d[3], l), c, r[0][11:16]
    return [out[k] for k in sorted(out)][-n:]      # last item = time of the last row (15:38+ means settled close)

def main():
    args = [a for a in sys.argv[1:]]
    day = args[0] if args and args[0] != "-" else (dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)).date().isoformat()
    b = {"date": day, "generated_at": dt.datetime.utcnow().isoformat() + "Z",
         "momentum": momentum(day), "vcp": vcp(day), "ema": ema(day), "ipo": ipo(day)}
    syms = set(b["momentum"]["top"]) | {x["symbol"] for x in b["vcp"]["breakouts"]} \
        | {x["symbol"] for x in b["vcp"]["near"][:5]} | {x["symbol"] for x in b["ema"]}
    b["ohlc"] = ohlc(sorted(syms), day)
    b["market_open"] = market_open(day)
    b["nifty_days"] = nifty_days(day)
    b["counts"] = {"momentum": len(b["momentum"]["rows"]), "vcp_breakouts": len(b["vcp"]["breakouts"]),
                   "vcp_near": len(b["vcp"]["near"]), "ema": len(b["ema"])}
    js = json.dumps(b, ensure_ascii=False, separators=(",", ":"))
    if "-" in args:
        print(js); return
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f"bundle_{day}.json")
    open(p, "w", encoding="utf-8").write(js)
    print(p, len(js), "bytes", b["counts"])

if __name__ == "__main__":
    main()
