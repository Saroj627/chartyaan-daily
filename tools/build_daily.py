"""
Chartyaan Daily — market wrap + scan video from one Oracle bundle.

  python tools/build_daily.py daily/sample_data/bundle_2026-12-04.json            # build composition
  python tools/build_daily.py daily/sample_data/bundle_2026-12-04.json --render   # + render MP4, thumbnail, upload text

Output: daily/out/<date>/  (episode.json, Chartyaan_Daily_<date>.mp4, thumbnail.jpg, upload.json, upload.md)

SEBI / privacy rule (decided 2026-12-06): only "level to watch" + "invalidation" wording.
Never Buy/Entry/Target/Qty/Deploy. The Oracle bundle already drops those fields.
"""
import datetime as dt, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
NAMES = os.path.join(ROOT, "daily", "names.json")
MONTHS_HI = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

INDICES = [("NIFTY 50", "^NSEI"), ("BANK NIFTY", "^NSEBANK"), ("SENSEX", "^BSESN")]
SECTORS = [("IT", "^CNXIT"), ("Bank", "^NSEBANK"), ("Auto", "^CNXAUTO"), ("Pharma", "^CNXPHARMA"), ("FMCG", "^CNXFMCG"),
           ("Metal", "^CNXMETAL"), ("Realty", "^CNXREALTY"), ("Energy", "^CNXENERGY"), ("PSU Bank", "^CNXPSUBANK"),
           ("Media", "^CNXMEDIA"), ("Infra", "^CNXINFRA"), ("Fin Service", "NIFTY_FIN_SERVICE.NS")]

PATTERN_HI = {"BREAK_PREV_HIGH": "आज पिछले दिन का high तोड़ कर ऊपर निकला", "BULLISH_ENGULFING": "आज एक bullish engulfing candle बनी",
              "STRONG_GREEN": "आज एक मज़बूत green candle बनी", "HAMMER": "आज hammer candle बनी"}

CONCEPTS = [  # rotating 30-second lesson
    ("VCP क्या है? Mark Minervini का Volatility Contraction Pattern. Price हर बार पहले से छोटी गिरावट लेता है — जैसे 20, फिर 10, फिर 5 percent. "
     "और volume सूखने लगता है. मतलब sellers ख़त्म हो रहे हैं. Pivot के ऊपर volume के साथ निकलना — यही breakout है.",
     [["VCP", "VCP = SIKUDTA PRICE", "amber", "big"], ["20", "20% → 10% → 5%", "white", "mid"], ["volume", "VOLUME SOOKHTA HAI", "teal", "mid"], ["Pivot", "PIVOT + VOLUME = BREAKOUT", "green", "mid"]]),
    ("RS rating क्या है? ये बताता है कि stock ने पिछले एक साल में बाकी market के मुक़ाबले कैसा perform किया. "
     "RS 90 का मतलब — ये stock 90 percent stocks से मज़बूत रहा. Leaders अक्सर ऊँचे RS वाले stocks होते हैं.",
     [["RS", "RS RATING", "amber", "big"], ["90", "RS 90 = TOP 10%", "green", "mid"], ["Leaders", "LEADERS = HIGH RS", "white", "mid"]]),
    ("Invalidation का मतलब है — वो level, जिसके नीचे आपका setup ग़लत साबित हो जाता है. Trade से पहले ही ये तय कर लीजिए. "
     "और position इतनी रखिए कि वहाँ तक जाने पर भी account का सिर्फ़ 1 percent जाए.",
     [["Invalidation", "INVALIDATION", "red", "big"], ["पहले", "TRADE SE PEHLE TAY", "white", "mid"], ["1", "RISK: ACCOUNT KA 1%", "green", "mid"]]),
    ("EMA pullback क्या है? Uptrend में price बार-बार अपनी 20 या 50 EMA तक आता है और वहाँ से फिर ऊपर जाता है. "
     "Pullback पर घबराना नहीं — पर entry तभी, जब price फिर से ताक़त दिखाए, जैसे पिछले दिन का high तोड़ना.",
     [["pullback", "EMA PULLBACK", "amber", "big"], ["20", "20 / 50 EMA = SUPPORT", "white", "mid"], ["ताक़त", "PEHLE TAAKAT, PHIR SOCHO", "green", "mid"]]),
    ("Volume dry-up क्या है? Base के अंदर जब volume औसत से बहुत कम हो जाता है, तो इसका मतलब है बेचने वाले बचे नहीं. "
     "0.5x का मतलब — आज का volume, औसत का आधा. Breakout के दिन फिर volume बढ़ना चाहिए.",
     [["dry", "VOLUME DRY-UP", "teal", "big"], ["0.5", "0.5x = AADHA VOLUME", "white", "mid"], ["Breakout", "BREAKOUT DAY: VOLUME ↑", "green", "mid"]]),
    ("Watchlist और signal में फ़र्क है. Watchlist candidates की list है — जो तैयार हो रहे हैं. Signal तब बनता है, जब price level पार करे, volume के साथ. "
     "List देख कर पहले से कूदना — यही सबसे आम ग़लती है.",
     [["Watchlist", "WATCHLIST ≠ SIGNAL", "amber", "big"], ["पार", "LEVEL PAAR + VOLUME", "green", "mid"], ["ग़लती", "PEHLE KOODNA = GALTI", "red", "mid"]]),
]

SAY = {"Nifty 50": "Nifty fifty", "SEBI": "सेबी", "Bank Nifty": "Bank Nifty", "52-week": "fifty two week"}

NAME_FIX = {"GROWW": "Groww", "MCX": "MCX", "SAILIFE": "Sai Life Sciences"}   # brand name people know (listed name is different)

def ema(vals, n):
    out, k, e = [], 2 / (n + 1), None
    for i, v in enumerate(vals):
        if i + 1 < n:
            out.append(None); continue
        e = sum(vals[i + 1 - n:i + 1]) / n if e is None else v * k + e * (1 - k)
        out.append(round(e, 2))
    return out

def yf_bars(ticker, day, n=160):
    import yfinance as yf
    end = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    start = (dt.date.fromisoformat(day) - dt.timedelta(days=int(n * 1.6) + 10)).isoformat()
    df = yf.download(ticker, start=start, end=end, interval="1d", progress=False, auto_adjust=False)
    if df is None or df.empty:
        return []
    if hasattr(df.columns, "levels") and len(df.columns.levels) > 1:
        df.columns = df.columns.get_level_values(0)
    rows = [[i.date().isoformat(), float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"]), float(r.get("Volume", 0) or 0)]
            for i, r in df.iterrows() if r["Close"] == r["Close"]]
    return [[d, round(o, 2), round(h, 2), round(l, 2), round(c, 2), int(v)] for d, o, h, l, c, v in rows][-n:]

def nifty_settled(day):
    """NSE sets the final index close around 3:39 PM; before that Yahoo shows the last traded value (up to 0.3% off)."""
    import yfinance as yf
    try:
        t = yf.Ticker("^NSEI").get_history_metadata().get("regularMarketTime")
        t = dt.datetime.fromtimestamp(t, dt.timezone(dt.timedelta(hours=5, minutes=30)))
        return t.strftime("%Y-%m-%d %H:%M") >= f"{day} 15:35"
    except Exception:
        return True          # no time info: the date checks still apply

def fill_prev(bars, prev_day, broker_days):
    """Put the previous day's candle back from the broker data if Yahoo skipped it (only a settled close, 15:38+)."""
    if len(bars) >= 2 and bars[-2][0] < prev_day:
        for d in broker_days or []:
            if d[0] == prev_day and d[6] >= "15:35":
                print(f"Yahoo me {prev_day} ka Nifty candle nahi tha -> broker data se bhara")
                return bars[:-1] + [d[:6]] + bars[-1:]
    return bars

def names_for(symbols):
    cache = json.load(open(NAMES, encoding="utf-8")) if os.path.exists(NAMES) else {}
    miss = [s for s in symbols if s not in cache]
    if miss:
        import yfinance as yf
        for s in miss:
            try:
                info = yf.Ticker(s + ".NS").info
                nm = info.get("longName") or info.get("shortName") or s
            except Exception:
                nm = s
            for suf in (" Limited", " Ltd.", " Ltd", " LIMITED", " LTD"):
                nm = nm.replace(suf, "")
            cache[s] = NAME_FIX.get(s, nm.replace(" (India)", "").strip())
        os.makedirs(os.path.dirname(NAMES), exist_ok=True)
        json.dump(cache, open(NAMES, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    return cache

def n0(v):   # spoken / shown whole number with Indian grouping
    s = f"{round(v):,}"
    if len(s.replace(",", "")) > 5:
        x = str(round(v)); head, tail = x[:-3], x[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        s = ",".join(([head] if head else []) + parts + [tail])
    return s

def price_say(v):
    return n0(v) if v >= 100 else f"{v:.1f}"

def spark(bars, n=30):
    return [b[4] for b in bars[-n:]]

def build_episode(b):
    day = b["date"]
    d = dt.date.fromisoformat(day)
    nice = f"{d.day} {MONTHS_HI[d.month]}"
    syms = sorted(set(b["ohlc"]))
    names = names_for(syms)
    nm = lambda s: names.get(s, s)

    # ---- indices + sectors (yfinance)
    # The run now starts soon after the close, so today's candle may lag a little: wait for it, and never
    # publish yesterday's numbers under today's date.
    # Yahoo sometimes misses the previous day too (23 Dec 2026: change was measured from 2 days back), so both the
    # last two candles must be the last two trading days, as seen in our own stock data.
    prev_day = sorted({v[-2][0] for v in b["ohlc"].values() if len(v) > 1 and v[-1][0] == day} or {""})[-1]
    if not prev_day:
        raise SystemExit(f"{day} ka stock data bundle me nahi hai - video nahi banayi (chhutti?).")
    idx = {}
    for attempt in range(7):
        idx = {}
        for name, tk in INDICES:
            bars = [x for x in yf_bars(tk, day) if x[0] <= day]
            if name == "NIFTY 50":
                bars = fill_prev(bars, prev_day, b.get("nifty_days"))
            if len(bars) >= 2 and bars[-1][0] == day and bars[-2][0] == prev_day:
                idx[name] = bars
        settled = nifty_settled(day)
        if "NIFTY 50" in idx and settled and (len(idx) == len(INDICES) or attempt >= 2):
            break
        if attempt < 6:
            print(f"index data for {day} not complete yet ({', '.join(idx) or 'none'}), waiting 90s ...", flush=True)
            time.sleep(90)
    nifty = idx.get("NIFTY 50") if settled else None
    if not nifty:
        raise SystemExit(f"Nifty ka {day} ka data nahi mila - video nahi banayi (chhutti, ya Yahoo data late).")
    def chg(bars):
        c, p = bars[-1][4], bars[-2][4]
        return round(c - p, 2), round((c - p) / p * 100, 2)
    secs = []
    for name, tk in SECTORS:
        try:
            bars = [x for x in yf_bars(tk, day, 5) if x[0] <= day]
            if len(bars) >= 2 and bars[-1][0] == day and bars[-2][0] == prev_day:
                secs.append({"name": name, "pct": chg(bars)[1]})
        except Exception as e:
            print("sector skip", name, e)
    secs.sort(key=lambda r: -r["pct"])

    n_ch, n_pct = chg(nifty)
    dirw = "ऊपर" if n_pct >= 0 else "नीचे"
    br, near, ema_rows = b["vcp"]["breakouts"], b["vcp"]["near"], b["ema"]
    mom = {r["symbol"]: r for r in b["momentum"]["rows"]}
    top_mom = [s for s in b["momentum"]["top"] if s not in {x["symbol"] for x in br}][:2]

    scenes = []
    # 1. hook
    hook_beats = [["Nifty", f"NIFTY {'+' if n_pct >= 0 else '−'}{abs(n_pct):.2f}%", "green" if n_pct >= 0 else "red", "big"]]
    hook = f"{nice}. Nifty आज {abs(n_pct):.2f} percent {dirw} बंद हुआ. और हमारे scanners ने आज पकड़े — "
    parts = []
    if br:
        parts.append(f"{len(br)} VCP breakout"); hook_beats.append(["breakout", f"{len(br)} VCP BREAKOUT", "green", "mid"])
    if near:
        parts.append(f"{len(near)} stocks जो breakout के क़रीब हैं"); hook_beats.append(["क़रीब", f"{len(near)} NEAR BREAKOUT", "amber", "mid"])
    if ema_rows:
        parts.append(f"और {len(ema_rows)} EMA pullback"); hook_beats.append(["pullback", f"{len(ema_rows)} EMA PULLBACK", "teal", "mid"])
    hook += ", ".join(parts) + ". चलिए, एक-एक करके देखते हैं."
    hook_beats.append(["देखते", "CHALIYE DEKHTE HAIN", "white", "mid"])
    scenes.append({"id": "cold", "type": "statement", "vo": hook, "beats": hook_beats,
                   "opener": [[f"CHARTYAAN DAILY · {d.day} {MONTHS_HI[d.month][:3].upper()} {d.year}", "amber", "small"],
                              ["AAJ KA MARKET", "white", "big"], ["+ SCAN REPORT", "green", "mid"]],
                   "chapter": "Aaj ka summary"})
    scenes.append({"id": "brand", "type": "brand", "vo": "Chartyaan में आपका स्वागत है. Money, Mindset और Market — आज का सच."})

    # 2. market wrap
    panels, says = [], []
    for name, key in (("NIFTY 50", "Nifty"), ("BANK NIFTY", "Bank"), ("SENSEX", "Sensex")):
        if name not in idx:
            continue
        c, p = chg(idx[name])
        panels.append({"name": name, "close": idx[name][-1][4], "chg": c, "pct": p, "spark": spark(idx[name]), "key": key})
        says.append(f"{'Nifty 50' if key == 'Nifty' else ('Bank Nifty' if key == 'Bank' else 'Sensex')} {n0(idx[name][-1][4])} पर, "
                    f"{n0(abs(c))} अंक {'ऊपर' if c >= 0 else 'नीचे'} — यानी {abs(p):.2f} percent")
    scenes.append({"id": "market", "type": "indices", "label": f"MARKET WRAP · {d.day} {MONTHS_HI[d.month][:3].upper()}",
                   "vo": "पहले market. आज " + ". ".join(says) + ".", "panels": panels, "chapter": "Market wrap: Nifty, Bank Nifty, Sensex"})

    # 3. nifty chart + levels
    nb = nifty[-60:]
    closes = [x[4] for x in nifty]
    e20, e50 = ema(closes, 20)[-60:], ema(closes, 50)[-60:]
    last = nifty[-1][4]
    h20 = max(x[2] for x in nifty[-20:]); l20 = min(x[3] for x in nifty[-20:])
    above = last >= (e20[-1] or last)
    vo = (f"Nifty का chart देखिए. Price अभी 20 EMA के {'ऊपर' if above else 'नीचे'} है, "
          f"{'यानी short-term trend मज़बूत है' if above else 'यानी short-term में कमज़ोरी है'}. "
          f"ऊपर {n0(h20)} का level देखने वाला है — ये पिछले 20 दिन का high है. "
          f"और नीचे {n0(l20)} — पिछले 20 दिन का low. इन दोनों के बीच market range में है.")
    scenes.append({"id": "nifty", "type": "indexchart", "label": "NIFTY 50 · DAILY · 60 DIN", "vo": vo, "bars": nb, "ema20": e20, "ema50": e50,
                   "keys": {"ema": "EMA"},
                   "levels": [{"key": "ऊपर", "price": h20, "label": "20-DIN HIGH", "color": "#2EDB7A"},
                              {"key": "नीचे", "price": l20, "label": "20-DIN LOW", "color": "#FF5A5A"}],
                   "chapter": "Nifty chart: levels to watch"})

    # 4. sectors
    if len(secs) >= 4:
        t1, t2, w1, w2 = secs[0], secs[1], secs[-1], secs[-2]
        vo = (f"Sectors में आज सबसे मज़बूत रहा {t1['name']}, {abs(t1['pct']):.1f} percent, और फिर {t2['name']}. "
              f"सबसे कमज़ोर रहे {w1['name']} और {w2['name']}. यानी पैसा आज किस तरफ़ जा रहा है — ये list बताती है.")
        scenes.append({"id": "sectors", "type": "sectors", "vo": vo, "rows": secs, "keys": {"top": "मज़बूत", "bottom": "कमज़ोर"},
                       "chapter": "Sectors: kaun mazboot, kaun kamzor"})

    def stock_scene(sid, sym, tag, vo, level, invalid, info, keys, label=None, with_ema=True):
        bars = b["ohlc"][sym]
        cl = [x[4] for x in bars]
        sc = {"id": sid, "type": "stock", "sym": sym, "name": nm(sym), "tag": tag, "vo": vo, "bars": bars[-90:],
              "level": level, "invalid": invalid, "info": info, "keys": keys}
        if with_ema:
            sc["ema20"], sc["ema50"] = ema(cl, 20)[-90:], ema(cl, 50)[-90:]
        if label:
            sc["label"] = label
        return sc

    # 5. VCP breakouts
    for i, x in enumerate(br[:3]):
        s = x["symbol"]
        if s not in b["ohlc"]:
            continue
        risk = (x["close"] - x["invalid"]) / x["close"] * 100
        vo = (f"{'पहला' if i == 0 else ('दूसरा' if i == 1 else 'तीसरा')} VCP breakout — {nm(s)}. Relative strength {x['rs']}. "
              f"आज price ने {price_say(x['level'])} का pivot पार किया, और {price_say(x['close'])} पर बंद हुआ. "
              f"ये अपने 52-week high से सिर्फ़ {abs(x['from_52wh']):.1f} percent दूर है. "
              f"Price {price_say(x['level'])} के ऊपर टिका रहे, तो base मज़बूत है. और {price_say(x['invalid'])} के नीचे, ये setup invalid हो जाता है — "
              f"यानी close से लगभग {risk:.0f} percent नीचे.")
        info = [("CLOSE", "₹" + price_say(x["close"])), ("RS RATING", str(x["rs"])), ("52W HIGH SE", f"{x['from_52wh']:.1f}%"),
                ("50 DMA SE", f"+{x['ext_50dma']:.1f}%"), ("MCAP", f"₹{n0(x['mcap_cr'])} Cr")]
        scenes.append(stock_scene(f"vcp{i + 1}", s, "VCP BREAKOUT", vo, x["level"], x["invalid"], info,
                                  {"level": "टिका", "invalid": "invalid"}, f"VCP BREAKOUT · {s}"))
        if i == 0:
            scenes[-1]["chapter"] = "VCP breakouts"

    # 6. near-breakout watchlist
    if near:
        top = near[:3]
        vo = ("अब वो stocks, जो अपने pivot के बिल्कुल क़रीब हैं. सबसे क़रीब " + nm(top[0]["symbol"]) +
              f" — pivot से सिर्फ़ {abs(top[0]['level_dist']):.2f} percent दूर. " +
              (f"फिर {nm(top[1]['symbol'])}, {abs(top[1]['level_dist']):.1f} percent. " if len(top) > 1 else "") +
              (f"और {nm(top[2]['symbol'])}, {abs(top[2]['level_dist']):.1f} percent. " if len(top) > 2 else "") +
              "पूरी list screen पर है. याद रखिए — ये candidates हैं, signal नहीं.")
        rows = [{"sym": x["symbol"], "close": x["close"], "level": x["level"], "dist": abs(x["level_dist"]), "note": f"RS {x['rs']}"} for x in near]
        scenes.append({"id": "near", "type": "watch", "label": "VCP · BREAKOUT KE KAREEB", "vo": vo, "rows": rows,
                       "chapter": "Breakout ke kareeb (watchlist)"})

    # 7. momentum top (not already shown)
    for i, s in enumerate(top_mom):
        x = mom[s]
        if s not in b["ohlc"]:
            continue
        vo = (f"Momentum scan से — {nm(s)}. Score {x['score']:.0f}. पिछले 3 महीने में {x['perf_3m']:.0f} percent ऊपर, "
              f"और 52-week high से सिर्फ़ {abs(x['from_52wh']):.1f} percent दूर. पिछले 5 दिन में range सिर्फ़ {x['tight_pct']:.1f} percent — "
              f"यानी price सिकुड़ रहा है, और volume औसत का {x['vol_dryup']:.2f} गुना. "
              f"Level to watch {price_say(x['level'])}, जो आज के close से {x['level_dist']:.1f} percent ऊपर है. और invalidation {price_say(x['invalid'])}.")
        info = [("CLOSE", "₹" + price_say(x["close"])), ("SCORE", f"{x['score']:.0f}"), ("3M RETURN", f"+{x['perf_3m']:.1f}%"),
                ("5-DIN RANGE", f"{x['tight_pct']:.1f}%"), ("VOLUME DRY-UP", f"{x['vol_dryup']:.2f}x")]
        scenes.append(stock_scene(f"mom{i + 1}", s, "MOMENTUM", vo, x["level"], x["invalid"], info,
                                  {"level": "Level", "invalid": "invalidation"}, f"MOMENTUM SCAN · {s}"))
        if i == 0:
            scenes[-1]["chapter"] = "Momentum scan"

    # 8. EMA pullback
    for i, x in enumerate(ema_rows[:2]):
        s = x["symbol"]
        if s not in b["ohlc"]:
            continue
        vo = (f"EMA pullback scan से — {nm(s)}, {x['sector']} sector. Price 20 EMA की तरफ़ pullback के बाद, "
              f"{PATTERN_HI.get(x['pattern'], 'आज फिर से ताक़त दिखाई')}. RSI {x['rsi']:.0f}. "
              f"Level to watch {price_say(x['level'])}, और invalidation {price_say(x['invalid'])} — यानी लगभग {x['risk_pct']:.1f} percent.")
        info = [("CLOSE", "₹" + price_say(x["close"])), ("SECTOR", x["sector"]), ("RSI", f"{x['rsi']:.0f}"),
                ("VOLUME", f"{x['vol_x']:.2f}x avg"), ("20 EMA", "₹" + price_say(x["ema20"]))]
        scenes.append(stock_scene(f"ema{i + 1}", s, "EMA PULLBACK", vo, x["level"], x["invalid"], info,
                                  {"level": "Level", "invalid": "invalidation"}, f"EMA PULLBACK · {s}"))
        if i == 0:
            scenes[-1]["chapter"] = "EMA pullback"

    # 9. concept of the day
    cvo, cbeats = CONCEPTS[d.toordinal() % len(CONCEPTS)]
    scenes.append({"id": "concept", "type": "statement", "vo": "आज का concept. " + cvo, "beats": cbeats, "chapter": "Aaj ka concept"})

    # 10. close + disclaimer
    scenes.append({"id": "close", "type": "statement", "chapter": "Disclaimer",
                   "vo": ("तो ये था आज का market और scan. याद रखिए — ये list candidates की है, signal नहीं. Level पार होने पर ही सोचिए, "
                          "और हर trade में risk पहले तय कीजिए. कल फिर मिलेंगे, नए scan के साथ. Video काम का लगे तो Chartyaan को subscribe कीजिए. "
                          "ये video सिर्फ educational है. मैं SEBI registered नहीं हूँ, और ये कोई buy या sell recommendation नहीं है."),
                   "beats": [["candidates", "CANDIDATES ≠ SIGNAL", "amber", "big"], ["risk", "RISK PEHLE TAY", "white", "mid"],
                             ["subscribe", "SUBSCRIBE · CHARTYAAN", "teal", "mid"],
                             ["educational", "Educational only · Not SEBI registered · Not a buy/sell recommendation", "muted", "small"]]})

    for sc in scenes:   # say English words the English way (TTS reads "50" in Hindi and spells SEBI)
        for k, v in SAY.items():
            sc["vo"] = sc["vo"].replace(k, v)
    ep = {"ep": 0, "daily": True, "slug": f"daily-{day.replace('-', '')}", "title": f"Chartyaan Daily {nice}",
          "header": f"DAILY · {d.day} {MONTHS_HI[d.month][:3].upper()} {d.year} · MARKET + SCAN",
          "series": "Money · Mindset · Market", "voice": "hi-IN-MadhurNeural", "voice_rate": "+16%", "tail_pad": 0.85, "avatar": False, "thumb_photo": False,
          "out_name": f"Chartyaan_Daily_{day}.mp4", "skip_images": [], "scenes": scenes,
          "_meta": {"nifty_pct": n_pct, "nifty_close": last, "breakouts": [x["symbol"] for x in br], "near": [x["symbol"] for x in near[:5]],
                    "ema": [x["symbol"] for x in ema_rows], "momentum": top_mom, "sectors": secs[:2] + secs[-2:], "names": {s: nm(s) for s in syms}}}
    return ep

# ---------------------------------------------------------------- thumbnail + upload text
def make_thumb(ep, b, out):
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1280, 720
    m = ep["_meta"]
    up = m["nifty_pct"] >= 0
    img = Image.new("RGB", (W, H), (8, 14, 32))
    px = img.load()
    for y in range(H):
        for x in range(0, W, 2):
            r = min(1, ((x - 900) ** 2 / 900 ** 2 + (y - 330) ** 2 / 620 ** 2) ** .5)
            c = (int(20 * (1 - r) + 6 * r), int(60 * (1 - r) + 10 * r), int(110 * (1 - r) + 24 * r))
            px[x, y] = c
            if x + 1 < W:
                px[x + 1, y] = c
    d = ImageDraw.Draw(img)
    def F(n, size):   # Windows: Impact / Segoe; Linux (GitHub Actions): Anton (free Impact look-alike) / DejaVu Bold
        cands = [os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", n)]
        cands += [os.path.join(ROOT, "motivation-engine", "assets", "fonts", "Anton-Regular.ttf")] if n == "impact.ttf" else []
        cands += ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        for c in cands:
            if os.path.exists(c):
                return ImageFont.truetype(c, size)
        return ImageFont.load_default()
    bold = F("seguibl.ttf", 44)
    # chart of the first breakout (or Nifty)
    sym = (m["breakouts"] or m["momentum"] or list(b["ohlc"]))[0]
    bars = b["ohlc"][sym][-60:]
    lo, hi = min(x[3] for x in bars), max(x[2] for x in bars)
    x0, y0, x1, y1 = 640, 70, 1240, 560
    d.rounded_rectangle((x0 - 20, y0 - 50, x1 + 20, y1 + 30), 24, fill=(10, 16, 30), outline=(60, 80, 120), width=3)
    d.text((x0, y0 - 42), f"{sym} · DAILY", font=F("seguibl.ttf", 30), fill=(200, 214, 234))
    cw = (x1 - x0) / len(bars)
    Y = lambda p: y0 + (hi - p) / ((hi - lo) or 1) * (y1 - y0)
    for i, (_, o, h, l, c, v) in enumerate(bars):
        col = (46, 219, 122) if c >= o else (255, 90, 90)
        cx = x0 + cw * (i + .5)
        d.line((cx, Y(h), cx, Y(l)), fill=col, width=2)
        d.rectangle((cx - cw * .32, Y(max(o, c)), cx + cw * .32, max(Y(min(o, c)), Y(max(o, c)) + 2)), fill=col)
    def T(xy, s, f, fill, st=8):
        d.text(xy, s, font=f, fill=fill, stroke_width=st, stroke_fill=(0, 0, 0))
    n_br = len(m["breakouts"])
    big = f"{n_br} BREAKOUTS" if n_br else "SCAN REPORT"
    size = 150
    while size > 60 and d.textlength(big, font=F("impact.ttf", size)) > 600:
        size -= 6
    T((36, 30), big, F("impact.ttf", size), (255, 255, 255), 10)
    T((40, 30 + size + 10), f"NIFTY {'+' if up else '−'}{abs(m['nifty_pct']):.2f}%", F("impact.ttf", 96), (46, 219, 122) if up else (255, 90, 90), 8)
    names = " · ".join(m["breakouts"][:3] or m["momentum"][:3])
    fs = 64
    while fs > 30 and d.textlength(names, font=F("impact.ttf", fs)) > 580:
        fs -= 4
    T((40, 30 + size + 130), names, F("impact.ttf", fs), (245, 184, 65), 6)
    dd = dt.date.fromisoformat(b["date"])
    badge = f"DAILY · {dd.day} {MONTHS_HI[dd.month][:3].upper()}"
    d.rounded_rectangle((36, 610, 60 + d.textlength(badge, font=F("impact.ttf", 56)), 690), 16, fill=(245, 184, 65))
    d.text((48, 616), badge, font=F("impact.ttf", 56), fill=(10, 14, 28))
    T((1000, 640), "CHARTYAAN", F("impact.ttf", 48), (255, 255, 255), 5)
    img.save(out, quality=92)

def upload_text(ep, b, times, outdir):
    m = ep["_meta"]
    d = dt.date.fromisoformat(b["date"])
    nice = f"{d.day} {MONTHS_HI[d.month][:3]} {d.year}"
    up = m["nifty_pct"] >= 0
    br = m["breakouts"]
    title = f"Stock Market Today {nice} | Nifty {'+' if up else '−'}{abs(m['nifty_pct']):.2f}% | " + \
            (f"{len(br)} VCP Breakouts: {', '.join(br[:3])}" if br else "Scan Report")
    if len(title) > 95:
        title = title[:92].rsplit(",", 1)[0] + "…"
    if len(title) + 12 <= 100:
        title += " | Chartyaan"
    def ts(x):
        x = int(x); return f"{x // 60}:{x % 60:02d}"
    chapters = [f"{ts(times[s['id']][0])} {s['chapter']}" for s in ep["scenes"] if s.get("chapter")]
    names = m["names"]
    lines = [f"Aaj ka market ({nice}) + Chartyaan scanners ki report: VCP breakouts, breakout ke kareeb stocks, momentum aur EMA pullback.",
             "", "📊 Is video me:"]
    if br:
        lines.append("🟢 VCP breakouts: " + ", ".join(f"{s} ({names.get(s, s)})" for s in br))
    if m["near"]:
        lines.append("🟡 Breakout ke kareeb: " + ", ".join(m["near"]))
    if m["momentum"]:
        lines.append("🚀 Momentum: " + ", ".join(m["momentum"]))
    if m["ema"]:
        lines.append("📈 EMA pullback: " + ", ".join(m["ema"]))
    lines += ["", "⏱️ CHAPTERS"] + chapters + ["",
              "Levels video me \"Level to watch\" aur \"Invalidation\" ke roop me hain — ye candidates ki list hai, signal nahi.",
              "Data: NSE (end of day) · Chartyaan scanners", "",
              "⚠️ DISCLAIMER",
              "Ye video sirf educational purpose ke liye hai. Main SEBI registered investment adviser / research analyst nahi hun. "
              "Ye koi buy/sell recommendation ya financial advice nahi hai. Market me nuksan ka risk hota hai. Nivesh se pehle apne financial advisor se salah lein.",
              "", "#Chartyaan #StockMarketToday #Nifty #VCP #SwingTrading"]
    desc = "\n".join(lines)
    tags = ["stock market today", "nifty today", "share market news", "vcp breakout", "breakout stocks", "swing trading hindi",
            "stocks to watch", "momentum stocks", "ema pullback", "nifty analysis", "bank nifty", "sensex today", "chartyaan",
            "stock market hindi"] + [s.lower() for s in (br + m["momentum"])[:5]]
    up_ = {"title": title, "description": desc, "tags": tags, "categoryId": "27", "defaultLanguage": "hi", "privacyStatus": "private"}
    json.dump(up_, open(os.path.join(outdir, "upload.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(outdir, "upload.md"), "w", encoding="utf-8").write(f"# {title}\n\n```\n{desc}\n```\n\n**Tags:** {', '.join(tags)}\n")
    return title

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    bpath = args[0]
    b = json.load(open(bpath, encoding="utf-8"))
    outdir = os.path.join(ROOT, "daily", "out", b["date"])
    os.makedirs(outdir, exist_ok=True)
    ep = build_episode(b)
    json.dump(ep, open(os.path.join(outdir, "episode.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    env = dict(os.environ, CHARTYAAN_EPDIR=outdir)
    cmd = [sys.executable, os.path.join(TOOLS, "build_motivation.py"), ep["slug"]] + (["--render"] if "--render" in sys.argv else [])
    subprocess.run(cmd, check=True, env=env)
    mp4 = os.path.join(outdir, ep["out_name"])
    if "--render" in sys.argv and os.path.exists(mp4):   # AI voice comes out ~-14 LUFS; YouTube-friendly -16
        tmp = mp4 + ".tmp.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", tmp], check=True)
        os.replace(tmp, mp4)
    times = json.load(open(os.path.join(outdir, "scene_times.json")))
    make_thumb(ep, b, os.path.join(outdir, "thumbnail.jpg"))
    print("Title:", upload_text(ep, b, times, outdir))
    print("Out:", outdir)

if __name__ == "__main__":
    main()
