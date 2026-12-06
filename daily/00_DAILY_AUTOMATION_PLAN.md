# Chartyaan Daily — Automatic Market Video (Plan)

Roz shaam scan khatam → video apne aap bane → YouTube pe **private** upload → aapko Telegram pe link.
Aap raat ko 2 minute dekh ke Public karo. Google verification ke baad: agli subah apne aap public (scheduled).

---

## 1. Scan ka pattern (screenshots se note kiya)

| Time | Message | Kya hai | Video me use |
|---|---|---|---|
| 4:00 PM | MOMENTUM SWING SCAN | Watchlist (14), naye/purane, **Top 3 actionable** | Watchlist + top setups |
| 6:00 PM | Breakout Monitor | VCP breakouts (pivot cleared) + 10 near-breakout | VCP section |
| 6:45 PM | EMA-PULLBACK Setups / Actions | Pullback setups (pattern, RSI, vol) | EMA pullback section |
| 8:00 AM (Fri/Sat) | VIDEO PREP + `video_prep_*.md` | Top 3 ka fundamental + technical | Weekly deep-dive video |
| 8:31 AM | Recent-IPO VCP Scan | IPO stocks: breakout / near / basing | Agle din ke video me "IPO corner" |

**Daily video ka trigger:** 7:15 PM. Sab scans khatam hone ke baad, jo bhi data aa gaya ho us se video banegi. Koi scan fail hua to wo section skip hoga, video phir bhi banegi.

---

## 2. Kahan chalega? → **Oracle (recommended)**

| | Oracle server | Aapka PC |
|---|---|---|
| Hamesha on | ✅ | ❌ (roz chalu chhod ke jaana, update/restart ka risk) |
| Scan data | ✅ wahi pada hai, Telegram parse karne ki zaroorat nahi | Oracle se copy karna padega |
| Render | CPU pe ~30–60 min (raat ko, koi jaldi nahi) | Tez |
| Bijli/internet | Free tier | Aapka |

**Shart:** Oracle instance **Ampere A1 (ARM, 4 OCPU / 24 GB)** hona chahiye. Agar sirf E2.1.Micro (1 GB) hai to render nahi chalega. Tab ya to A1 instance banayein (free tier me milta hai), ya PC pe render karein.

**Blender:** daily video ke liye zaroorat nahi. HyperFrames (jo hum use kar rahe hain) charts ke liye behtar aur server pe chalta hai. Blender sirf ek baar ke 3D intro/logo ke liye kaam aa sakta hai.

**Chart ka screenshot (screen scroll karke):** ho sakta hai, par mat karo. PC on aur unlocked rehna chahiye, website ka layout badle to toot jaata hai, aur TradingView jaisi sites automatic screenshot ki ijazat nahi deti. **Behtar:** scan ke OHLC data se hum khud animated candle charts banayenge, jaise EP 1–6 me banaye (pivot line, VCP contractions, EMA, volume). Clean, brand wale, 100% automatic.

---

## 3. Daily video ka format (~7–9 min, faceless, AI voice)

| # | Section | Time | Kya dikhega |
|---|---|---|---|
| 1 | Hook | 0:00–0:15 | "Aaj 3 VCP breakout, Nifty +0.8%…" bade numbers |
| 2 | Market wrap | 0:15–2:30 | **Nifty, Bank Nifty, Sensex**: aaj ki candle, % change, high/low, 20/50 EMA, kal ke important levels |
| 3 | Market ka mood | 2:30–3:00 | Sector heatmap (kaun upar/neeche), FII/DII data (agar mila) |
| 4 | VCP breakouts | 3:00–5:00 | Har stock: animated chart, contractions ke box, pivot line, volume dry-up |
| 5 | EMA pullback | 5:00–6:15 | Chart pe 20/50 EMA, pullback zone |
| 6 | ATH / near-breakout watchlist | 6:15–7:15 | Table: stock, pivot se kitna door, tags (tight, vol-dry) |
| 7 | Aaj ka concept (30 sec) | 7:15–7:45 | Rotating: VCP kya hai, RS kya hai, risk kaise naapo… |
| 8 | Close + disclaimer | 7:45–8:15 | Educational only, SEBI registered nahi |

Saath me apne aap: **thumbnail** (Nifty % + top stock chart), **title**, **description + chapters**, **tags**, **1 Short** (top breakout, 9:16).

**Weekly (Saturday):** `video_prep_*.md` wale top 3 pe 10–12 min ka deep-dive (business, fundamentals, chart). Isme Screener wale khaali khane hain. Ya to aap bharo, ya un lines ko video se hata denge.

---

## 4. ⚠️ SEBI, sabse zaroori (main lawyer nahi hun, lekin risk saaf hai)

Aapke Telegram messages me **"Buy > 1898.80 | SL 1775 | T1 / T2"** aur EMA wale me **Qty, Deploy (capital ka 12%)** hai. Ye YouTube pe public daala to ye **stock recommendation** ban jaata hai. SEBI ke Research Analyst Regulations me bina registration buy/sell recommendation dena mana hai, aur sirf disclaimer laga dene se bachav nahi hota. Daily video me naam lekar entry/SL/target batana sabse bada risk hai.

**Video me kya karenge (default):**
- ❌ "Buy", "Entry", "Target", "Qty", "Deploy", capital %: **kabhi nahi**. Ye aapka private trading data hai.
- ✅ "Level to watch", "Invalidation zone", "pivot se X% door". Ye wording aapki `video_prep` sheet jaisi hai, aur pattern ki padhai (education) ke roop me hai.
- ✅ Har section pe on-screen disclaimer + description me poora disclaimer.
- ✅ Hafte me ek "Scan report card": pichhle hafte ke breakouts ka kya hua, jeet aur haar dono. Isse trust banta hai aur ye educational hai.

**Salah:** kisi SEBI-registered RA ya CA/lawyer se ek baar puchh lo. Lambe samay ke liye NISM Research Analyst exam + RA registration socho, agar naam lekar levels batane hain.

---

## 5. Kaise banega (technical)

```
Oracle (cron)
 ├─ 4:00–6:45 PM  aapke scans  →  JSON files save karein (scan_YYYYMMDD_<type>.json)   ← chhota sa badlaav
 ├─ 7:15 PM  daily_video.py
 │    1. Aaj ki saari JSON padho (+ Nifty/BankNifty/Sensex OHLC)
 │    2. Script banao (template + variety, numbers sirf data se, galti ka chance zero)
 │    3. AI voice (edge-tts, Madhur) + captions
 │    4. Charts + scenes (HyperFrames) → render MP4 + thumbnail + Short
 │    5. YouTube API: private upload + thumbnail + description/chapters/tags
 │    6. Telegram bot: "✅ Video ready (private): <link>"  ya  "❌ error: …"
 └─ Agle din subah (verification ke baad): publishAt = 7:30 AM (scheduled public)
```

- **Telegram parse nahi karenge.** Scan code me ek line jodkar result JSON me save karwa denge. Ye pakka hai, message ka format badle tab bhi kuch nahi tootega. Bot token sirf "video ready" message bhejne ke liye, Oracle ki `.env` file me rahega (chat me paste mat karna).
- **YouTube API:** Google Cloud me project + OAuth client (main step-by-step bataunga). Sign-in aur permission **aap khud** karoge, ek baar. Uske baad refresh token se roz upload hoga.
  - Unverified project ki videos **private hi rehti hain**. Audit form bharna hoga, approve hone tak aap khud Public karoge.
  - Custom thumbnail ke liye channel **phone-verified** hona chahiye.
  - Quota: ek upload ≈ 1,600 units, roz 10,000 milte hain. Daily video + Short aaraam se ho jayenge.

---

## 6. Phases

| Phase | Kaam | Kaun |
|---|---|---|
| 1 | Oracle access + scan code dekhna, JSON output jodna | Main (aap access do) |
| 2 | `daily_video.py` PC pe banana, 4 Dec ke data se sample video | Main |
| 3 | Aap sample dekh ke format approve karo | Aap |
| 4 | Oracle pe install (Chrome, ffmpeg, Node, HyperFrames) + cron | Main |
| 5 | Google Cloud project + OAuth (aap sign-in), private upload test | Saath me |
| 6 | 1 hafta daily private, aap check karo, phir audit form | Aap |
| 7 | Verification ke baad: scheduled public 7:30 AM | Main |

---

## 6b. Oracle pe kya mila (6 Dec 2026 · ubuntu@80.225.194.45 · 2 core x86 · 1 GB RAM)

⚠️ Is server pe live trading bots bhi chalte hain (`supervisorctl trading`), isliye Oracle pe sirf read karenge. Scan code nahi chhedenge.

| Cron (IST) | Scan | Output file (yahi padhenge) |
|---|---|---|
| 3:30 PM Mon–Fri | `daily_store.py --update` | `~/market_data/daily.sqlite` (table `daily`: symbol, d, OHLCV; 529 stocks + 17 index) |
| 4:00 PM Mon–Fri | `daily_watchlist.py` (momentum) | `~/trading_bot/reports/watchlist_state.json`, `momentum_scan_*.csv` |
| 5:00 PM Mon–Fri | Minervini VCP scanner | `~/trading_bot/minervini_scanner/scan_results.csv` |
| 6:00 PM Mon–Fri | Breakout monitor | `minervini_scanner/watchlist.json`, `alerted.json` |
| 6:45 PM Mon–Fri | EMA pullback | `~/swing_ema/signals_log.csv` (⚠️ isme qty/capital hai, filter karna hai) |
| Sat 8:00 AM | `video_prep.py` | `~/trading_bot/reports/video_prep_YYYYMMDD.md` |
| Sun 8:30 AM | IPO VCP | `minervini_scanner/ipo_scan_results.csv` |
| Sun 7:00 PM | Weekend swing scan (long + short) | `trading_bot/swing_scanner/` |

- Index data (`NIFTY 50`, `NIFTY BANK`, sector indices) DB me **10 Aug 2026 ke baad update nahi hua**. Stocks 4 Dec tak update hain. Video ke liye Nifty, Bank Nifty aur Sensex yfinance se lenge (`^NSEI`, `^NSEBANK`, `^BSESN`). Sensex DB me hai hi nahi.
- Oracle pe `git` nahi hai. Bundle GitHub API (curl) se bhejenge, kuch install karne ki zaroorat nahi.

**Final architecture:** Oracle 7:00 PM → chhota "daily bundle" (scan results + chart data, ~1 MB) GitHub pe bheje → GitHub Actions video banaye → YouTube private upload → Telegram pe link.

## 7. Mujhe chahiye

1. **Oracle access:** SSH host/IP, username, aur PC pe private key ka path (key ka content chat me mat bhejna). Aur instance ka shape (A1 ya Micro?).
2. **Scan code:** Oracle pe kis folder me hai, aur kis language me (Python?). Data kahan se aata hai (yfinance / NSE / broker API)?
3. ~~Section 4 ka faisla~~ ✅ **Tay hua (6 Dec 2026): "Level to watch / Invalidation zone" wording.** Buy/Entry/Target/Qty/Deploy kabhi nahi.
4. Ek ATH-breakout scan ka message bhi bhejo (screenshots me VCP, EMA, Momentum aur IPO the, ATH wala nahi dikha).
