"""
Chartyaan — Weekly Stock Scan -> YouTube video builder (v2).

  python tools/build_video.py            # voice + captions + scenes + index.html
  python tools/build_video.py --render   # ...then render MP4 with HyperFrames (+ cuts the channel intro as its own file)

Reads data/week.json.
Voice: your own Tella recordings in video-engine/assets/voice_user/<scene>.(mp3|wav|m4a) win over AI voice (edge-tts).
Music: any .mp3/.wav/.m4a in video-engine/assets/music/ (Epidemic Sound) is mixed under the voice.
"""
import asyncio, hashlib, json, os, subprocess, sys, html, random, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENG = os.path.join(ROOT, "video-engine")
COMP = os.path.join(ENG, "compositions")
VOICE = os.path.join(ENG, "assets", "voice")
VOICE_USER = os.path.join(ENG, "assets", "voice_user")
MUSIC = os.path.join(ENG, "assets", "music")
OUT = os.path.join(ROOT, "output")
for d in (COMP, VOICE, VOICE_USER, MUSIC, OUT):
    os.makedirs(d, exist_ok=True)

D = json.load(open(os.path.join(ROOT, "data", "week.json"), encoding="utf-8"))
E = html.escape
PAD_IN, PAD_OUT = 0.45, 0.75

# ---------------------------------------------------------------- audio + word timings
def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip())

async def tts(text, path):
    import edge_tts
    c = edge_tts.Communicate(text, D["voice"], rate=D.get("voice_rate", "+0%"), boundary="WordBoundary")
    words = []
    with open(path, "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append({"t": ch["text"], "s": ch["offset"] / 1e7, "e": (ch["offset"] + ch["duration"]) / 1e7})
    if not words:
        raise RuntimeError("no word timings")
    json.dump(words, open(path + ".words.json", "w", encoding="utf-8"), ensure_ascii=False)

def even_words(text, dur):
    """No timings (user recording): spread the script's words over the clip by character count."""
    ws = text.replace("—", " ").split()
    total = sum(len(w) + 1 for w in ws) or 1
    t, out = 0.0, []
    for w in ws:
        d = dur * (len(w) + 1) / total
        out.append({"t": w.strip(".,!?"), "s": t, "e": t + d * 0.92})
        t += d
    return out

def voice_for(sid, text):
    """Return (src, duration, words). User recording > cached TTS > new TTS."""
    out = os.path.join(VOICE, sid + ".mp3")
    stamp = out + ".src"
    for ext in ("mp3", "wav", "m4a", "aac", "webm"):
        u = os.path.join(VOICE_USER, f"{sid}.{ext}")
        if os.path.exists(u):
            key = f"user:{os.path.getmtime(u)}"
            if not (os.path.exists(out) and os.path.exists(stamp) and open(stamp).read() == key):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", u, "-af",
                                "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
                                "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
                                "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-b:a", "192k", out],
                               check=True)
                open(stamp, "w").write(key)
            dur = probe(out)
            return f"assets/voice/{sid}.mp3", dur, even_words(text, dur)
    key = hashlib.md5((D["voice"] + D.get("voice_rate", "") + text + "wb").encode()).hexdigest()
    wpath = out + ".words.json"
    if not (os.path.exists(out) and os.path.exists(wpath) and os.path.exists(stamp) and open(stamp).read() == key):
        print("  TTS ->", sid)
        for attempt in range(12):
            try:
                asyncio.run(tts(text, out)); break
            except Exception as ex:
                print("    retry", attempt + 1, type(ex).__name__)
                time.sleep(8)
        else:
            raise SystemExit("TTS failed for " + sid + " - check internet and run again")
        open(stamp, "w").write(key)
    return f"assets/voice/{sid}.mp3", probe(out), json.load(open(wpath, encoding="utf-8"))

def word_time(words, *keys, default=None):
    for w in words:
        if any(k in w["t"].lower() for k in keys):
            return w["s"]
    return default

# ---------------------------------------------------------------- shared look
NAVY = "#0B1A36"
CSS = """
#root{position:absolute;inset:0;font-family:Inter,sans-serif;color:#EEF3FA}
.wrap{position:absolute;inset:0}
.disp{font-family:Oswald,sans-serif;font-weight:700;letter-spacing:.01em;text-transform:uppercase}
.mono{font-family:'JetBrains Mono',monospace}
.amber{color:#F5B841}.green{color:#2EDB7A}.red{color:#FF6363}.muted{color:#A3B3CC}.teal{color:#2DD4BF}
.panel{background:linear-gradient(160deg,rgba(28,46,86,.86),rgba(15,28,58,.86));border:1px solid rgba(160,190,255,.16);border-radius:22px;box-shadow:0 30px 80px rgba(2,8,24,.55)}
.chip{display:inline-block;padding:10px 22px;border-radius:999px;border:1px solid rgba(245,184,65,.5);color:#F5B841;font-size:30px;font-weight:700;margin-right:14px;background:rgba(245,184,65,.10)}
.tag{font-family:'JetBrains Mono',monospace;font-size:28px;letter-spacing:.18em;color:#F5B841}
.h2{font-family:Oswald,sans-serif;font-weight:700;font-size:78px;text-transform:uppercase;line-height:1}
"""

def fmt_money(v):
    s = f"{v:,.2f}"
    return "₹" + (s[:-3] if s.endswith(".00") else s)

def fmt_pts(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".")

def scene(sid, dur, body, css="", js="", fade_in=True):
    t_out = max(dur - 0.45, 0.6)
    enter = (f'tl.fromTo("#{sid}-wrap", {{ opacity: 0, scale: 1.025 }}, {{ opacity: 1, scale: 1, duration: 0.45, ease: "power3.out" }}, 0);'
             if fade_in else "")
    return f"""<template>
<style>{CSS}{css}</style>
<div id="root" data-composition-id="{sid}" data-width="1920" data-height="1080">
<div id="{sid}-wrap" class="wrap">
{body}
</div>
</div>
<script>
(function(){{
const tl = gsap.timeline({{ paused: true }});
const S = (q) => "#{sid}-wrap " + q;
{enter}
{js}
tl.to("#{sid}-wrap", {{ opacity: 0, y: -16, duration: 0.35, ease: "power2.in" }}, {t_out:.2f});
window.__timelines["{sid}"] = tl;
}})();
</script>
</template>
"""

def rise(sel, t, y=40, d=0.6):
    return f'tl.fromTo(S("{sel}"), {{opacity:0, y:{y}}}, {{opacity:1, y:0, duration:{d}, ease:"power3.out"}}, {t:.2f});\n'

def count_up(sel, to, t, d=1.2, dec=0, prefix="", suffix=""):
    """Number rolls up from 0. Text is a pure function of tween progress, so seeking stays deterministic."""
    return (f'(function(){{const el=document.querySelector(S("{sel}"));const o={{v:0}};'
            f'tl.fromTo(o,{{v:0}},{{v:{to},duration:{d},ease:"power2.out",onUpdate:()=>{{el.textContent="{prefix}"+'
            f'o.v.toLocaleString("en-IN",{{minimumFractionDigits:{dec},maximumFractionDigits:{dec}}})+"{suffix}";}}}},{t:.2f});}})();\n')

def candles_svg(seed, n, w, h, up=True):
    """Deterministic candlestick b-roll (seeded random walk)."""
    rnd = random.Random(seed)
    p, pts = 50.0, []
    for i in range(n):
        o = p
        p += rnd.uniform(-2.2, 3.2 if up else 2.2)
        c = p
        hi, lo = max(o, c) + rnd.uniform(0.3, 2.0), min(o, c) - rnd.uniform(0.3, 2.0)
        pts.append((o, c, hi, lo))
    mn, mx = min(x[3] for x in pts), max(x[2] for x in pts)
    Y = lambda v: h - (v - mn) / (mx - mn) * h
    cw = w / n
    g = []
    for i, (o, c, hi, lo) in enumerate(pts):
        x = i * cw + cw / 2
        col = "#2EDB7A" if c >= o else "#FF6363"
        top, bot = Y(max(o, c)), Y(min(o, c))
        g.append(f'<g class="cd cd{i}" style="transform-origin:{x:.1f}px {bot:.1f}px"><line x1="{x:.1f}" x2="{x:.1f}" y1="{Y(hi):.1f}" y2="{Y(lo):.1f}" stroke="{col}" stroke-width="3"/>'
                 f'<rect x="{x - cw*0.32:.1f}" y="{top:.1f}" width="{cw*0.64:.1f}" height="{max(bot-top,3):.1f}" fill="{col}" rx="2"/></g>')
    return f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">{"".join(g)}</svg>'

LOGO_SVG = """<svg viewBox="0 0 120 120" width="100%" height="100%">
<rect x="4" y="4" width="112" height="112" rx="28" fill="#0F2347" stroke="#F5B841" stroke-width="6"/>
<g class="lg-c"><line x1="30" y1="62" x2="30" y2="98" stroke="#2DD4BF" stroke-width="4"/><rect x="23" y="70" width="14" height="22" rx="3" fill="#2DD4BF"/></g>
<g class="lg-c"><line x1="54" y1="44" x2="54" y2="88" stroke="#2DD4BF" stroke-width="4"/><rect x="47" y="52" width="14" height="28" rx="3" fill="#2DD4BF"/></g>
<g class="lg-c"><path d="M80 18 L92 38 L86 38 L86 72 L74 72 L74 38 L68 38 Z" fill="#F5B841"/><path d="M75 76 L80 92 L85 76 Z" fill="#FF8A3D"/></g>
</svg>"""

# ---------------------------------------------------------------- scene builders
def stars_html(seed, n, cls):
    """Deterministic star field (cinematic space backdrop)."""
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        x, y, r = rnd.uniform(0, 1920), rnd.uniform(0, 1080), rnd.choice([1.5, 2, 2, 2.5, 3, 4])
        out.append(f'<div class="{cls} {cls}{i % 4}" style="position:absolute;left:{x:.0f}px;top:{y:.0f}px;width:{r*2}px;height:{r*2}px;border-radius:50%;background:#FFFFFF;box-shadow:0 0 {r*4:.0f}px rgba(255,255,255,.8)" data-layout-ignore></div>')
    return "".join(out)

def chart_path(seed, x0, y0, x1, y1, n=26):
    """Rising zig-zag price line from (x0,y0) to (x1,y1). Returns (svg path d, length, candle list)."""
    rnd = random.Random(seed)
    pts = []
    for i in range(n + 1):
        f = i / n
        ease = f ** 1.6  # slow start, strong finish = breakout
        x = x0 + (x1 - x0) * f
        y = y0 + (y1 - y0) * ease + (rnd.uniform(-38, 38) if 0 < i < n else 0)
        pts.append((x, y))
    d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    L = sum(((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5 for i in range(n))
    return d, L, pts

ROCKET_SVG = """<svg viewBox="0 0 60 120" width="100%" height="100%">
<g class="rk-fl" style="transform-origin:30px 72px"><path d="M19 70 L30 116 L41 70Z" fill="#FF8A3D"/><path d="M24 70 L30 98 L36 70Z" fill="#FFE08A"/></g>
<path d="M16 52 L3 80 L17 73Z" fill="#2DD4BF"/><path d="M44 52 L57 80 L43 73Z" fill="#2DD4BF"/>
<path d="M30 2 C45 18 47 42 44 72 L16 72 C13 42 15 18 30 2Z" fill="#F5B841"/>
<circle cx="30" cy="34" r="8" fill="#0B1A36" stroke="#2DD4BF" stroke-width="3"/>
</svg>"""

def launch_block(p, x0, y0, x1, y1, seed, top_exit, rk_w=70):
    """Chart line draws, last point becomes a rocket that launches upward. Returns (html, js builder)."""
    d, L, pts = chart_path(seed, x0, y0, x1, y1)
    cand = ""
    for i, (x, y) in enumerate(pts[2:-1:3]):
        h = 26 + (i % 3) * 10
        cand += f'<rect class="{p}-cd" x="{x-7:.0f}" y="{y-h/2:.0f}" width="14" height="{h}" rx="3" fill="{"#2DD4BF" if i % 4 else "#FF6363"}" opacity=".85"/>'
    rk_h = rk_w * 2
    html_ = f"""<svg class="{p}-ln" style="position:absolute;left:0;top:0;overflow:visible" width="1920" height="1080" data-layout-ignore>
 <defs><linearGradient id="{p}-g" x1="0" x2="1"><stop offset="0" stop-color="#2DD4BF"/><stop offset="1" stop-color="#F5B841"/></linearGradient></defs>
 <path class="{p}-path" d="{d}" fill="none" stroke="url(#{p}-g)" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" style="stroke-dasharray:{L:.0f};stroke-dashoffset:{L:.0f};filter:drop-shadow(0 0 14px rgba(245,184,65,.75))"/>
 {cand}
</svg>
<div class="{p}-trail" style="position:absolute;left:{x1-4:.0f}px;top:{top_exit:.0f}px;width:8px;height:{y1-top_exit:.0f}px;border-radius:4px;background:linear-gradient(0deg,rgba(255,138,61,.9),rgba(245,184,65,.4),transparent);transform-origin:50% 100%" data-layout-ignore></div>
<div class="{p}-rk" style="position:absolute;left:{x1-rk_w/2:.0f}px;top:{y1-rk_h*0.55:.0f}px;width:{rk_w}px;height:{rk_h}px" data-layout-ignore>{ROCKET_SVG}</div>"""
    def js(t_draw, d_draw, t_launch, d_launch):
        rise_y = top_exit - (y1 - rk_h * 0.55)
        return (f'tl.fromTo(S(".{p}-path"), {{strokeDashoffset:{L:.0f}}}, {{strokeDashoffset:0, duration:{d_draw}, ease:"power2.inOut"}}, {t_draw});\n'
                f'tl.fromTo(S(".{p}-cd"), {{opacity:0, scaleY:0, transformOrigin:"50% 50%"}}, {{opacity:.85, scaleY:1, duration:.25, stagger:{d_draw/10:.2f}, ease:"back.out(2)"}}, {t_draw+0.2});\n'
                f'tl.fromTo(S(".{p}-rk"), {{opacity:0, scale:0}}, {{opacity:1, scale:1, duration:.35, ease:"back.out(2.4)"}}, {t_draw+d_draw-0.15});\n'
                f'tl.fromTo(S(".rk-fl"), {{scaleY:.6}}, {{scaleY:1.25, duration:.09, yoyo:true, repeat:{int((d_launch+0.6)/0.09)//2*2+1}, ease:"none"}}, {t_launch-0.3});\n'
                f'tl.fromTo(S(".{p}-rk"), {{y:0, scale:1}}, {{y:{rise_y:.0f}, scale:.55, duration:{d_launch}, ease:"power3.in"}}, {t_launch});\n'
                f'tl.fromTo(S(".{p}-trail"), {{scaleY:0, opacity:1}}, {{scaleY:1, duration:{d_launch}, ease:"power3.in"}}, {t_launch});\n'
                f'tl.to(S(".{p}-trail"), {{opacity:0, duration:.8}}, {t_launch+d_launch+0.1});\n'
                f'tl.to(S(".{p}-rk"), {{opacity:0, duration:.15}}, {t_launch+d_launch-0.1});\n')
    return html_, js

def s_hook(sid, dur, words):
    cards = ""
    for i, s in enumerate(D["stocks"]):
        cards += f"""<div class="hk-card panel hk-c{i}">
<div class="mono muted" style="font-size:28px;letter-spacing:.12em">NSE · {E(s['ticker'])}</div>
<div class="disp" style="font-size:46px;margin-top:8px">{E(s['name'])}</div>
<div class="disp green" style="font-size:96px;line-height:1.05;margin-top:12px">+{s['r3m']:.1f}%</div>
<div class="muted" style="font-size:28px">3-month return</div></div>"""
    lb_html, lb_js = launch_block("hkl", 1060, 560, 1700, 230, 11, -260)
    body = f"""<div class="hk-space" style="position:absolute;inset:0;background:radial-gradient(ellipse at 70% 30%,rgba(11,26,54,.0),rgba(2,6,18,.85) 75%)" data-layout-ignore></div>
{stars_html(3, 70, 'hk-st')}
{lb_html}
<div class="tag hk-tag" style="position:absolute;left:120px;top:140px">{E(D['hook']['tag'])}</div>
<div class="disp hk-l1" style="position:absolute;left:112px;top:180px;font-size:240px;line-height:1;text-shadow:0 0 40px rgba(245,184,65,.25)">{E(D['hook']['line1'])}</div>
<div class="disp hk-l2 amber" style="position:absolute;left:120px;top:420px;font-size:110px;line-height:1">{E(D['hook']['line2'])}</div>
<div class="hk-sweep" style="position:absolute;left:0;top:170px;width:220px;height:400px;background:linear-gradient(90deg,transparent,rgba(255,255,255,.22),transparent)" data-layout-ignore></div>
<div style="position:absolute;left:120px;right:120px;top:590px;display:flex;gap:36px">{cards}</div>"""
    css = ".hk-card{flex:1;padding:30px 38px}"
    js = rise(".hk-tag", 0.2, 20) + rise(".hk-l2", 0.5, 50)
    js += f'tl.fromTo(S(".hk-st0, .hk-st2"), {{opacity:.25}}, {{opacity:1, duration:.9, yoyo:true, repeat:{int(dur/0.9)//2*2+1}, ease:"sine.inOut"}}, 0);\n'
    js += f'tl.fromTo(S(".hk-st1, .hk-st3"), {{opacity:1}}, {{opacity:.2, duration:1.3, yoyo:true, repeat:{int(dur/1.3)//2*2+1}, ease:"sine.inOut"}}, 0);\n'
    js += f'tl.fromTo(S(".hk-space"), {{opacity:1}}, {{opacity:.35, duration:3, ease:"power1.out"}}, 0);\n'
    js += lb_js(0.15, 1.6, 2.0, 1.0)
    js += 'tl.fromTo(S(".hk-sweep"), {x:-260}, {x:1100, duration:1.2, ease:"power2.inOut"}, 2.9);\n'
    js += f'tl.to(S(".hkl-ln"), {{opacity:.35, duration:1.2}}, 3.6);\n'
    names = [("anand",), ("tech", "mahindra"), ("divi",)]
    for i in range(3):
        t = word_time(words, *names[i], default=1.4 + i * 0.9)
        js += rise(f".hk-c{i}", max(PAD_IN + t - 0.15, 3.0 + i * 0.3), 70, 0.6)
    js += f'tl.fromTo(S(".hk-l1"), {{scale:1}}, {{scale:1.04, duration:{dur-1.5:.2f}, ease:"none", transformOrigin:"left center"}}, 1.1);\n'
    return scene(sid, dur, body, css, js, fade_in=False)

BRAND_VO_DELAY = 3.4  # cinematic launch plays first, voice starts when the logo lands

def s_brand(sid, dur, words):
    ch = D["channel"]
    letters = "".join(f'<span class="br-l" style="display:inline-block">{E(c)}</span>' for c in ch["name"].upper())
    lb_html, lb_js = launch_block("brl", 180, 930, 960, 640, 5, 330, rk_w=80)
    body = f"""<div class="br-dark" style="position:absolute;inset:0;background:#020612" data-layout-ignore></div>
{stars_html(9, 110, 'br-st')}
<div class="br-glow" style="position:absolute;left:560px;top:-80px;width:800px;height:800px;border-radius:50%;background:radial-gradient(circle,rgba(245,184,65,.30),rgba(45,212,191,.10) 45%,transparent 70%)" data-layout-ignore></div>
{lb_html}
<div class="br-flash" style="position:absolute;left:660px;top:20px;width:600px;height:600px;border-radius:50%;background:radial-gradient(circle,rgba(255,255,255,.95),rgba(245,184,65,.5) 35%,transparent 70%)" data-layout-ignore></div>
<div class="br-logo" style="position:absolute;left:840px;top:200px;width:240px;height:240px">{LOGO_SVG}</div>
<div class="disp br-name" style="position:absolute;left:0;right:0;top:470px;text-align:center;font-size:170px;letter-spacing:.06em;line-height:1;text-shadow:0 0 50px rgba(245,184,65,.35)">{letters}</div>
<div class="br-sweep" style="position:absolute;left:0;top:470px;width:260px;height:180px;background:linear-gradient(90deg,transparent,rgba(255,255,255,.4),transparent)" data-layout-ignore></div>
<div class="br-tag" style="position:absolute;left:0;right:0;top:680px;text-align:center"><span class="mono amber" style="font-size:36px;letter-spacing:.22em">{E(ch['tagline'].upper())}</span></div>
<div class="br-line" style="position:absolute;left:660px;width:600px;top:760px;height:4px;background:linear-gradient(90deg,transparent,#F5B841,transparent);transform-origin:center"></div>"""
    L0 = 3.0  # logo lands
    js = (f'tl.fromTo(S(".br-dark"), {{opacity:1}}, {{opacity:.55, duration:2.2, ease:"power1.inOut"}}, 0);\n'
          f'tl.fromTo(S(".br-st0, .br-st2"), {{opacity:0}}, {{opacity:1, duration:1.1, yoyo:true, repeat:{int(dur/1.1)//2*2+1}, ease:"sine.inOut"}}, 0);\n'
          f'tl.fromTo(S(".br-st1, .br-st3"), {{opacity:0}}, {{opacity:.8, duration:1.6, yoyo:true, repeat:{int(dur/1.6)//2*2+1}, ease:"sine.inOut"}}, .3);\n'
          f'tl.fromTo(S(".br-st0, .br-st1, .br-st2, .br-st3"), {{y:0}}, {{y:40, duration:{dur:.2f}, ease:"none"}}, 0);\n'
          + lb_js(0.3, 1.7, 2.0, 1.0)
          + f'tl.to(S(".brl-ln"), {{opacity:.07, duration:1}}, {L0});\n'
          + f'tl.fromTo(S(".br-flash"), {{opacity:0, scale:.3}}, {{opacity:1, scale:1.2, duration:.25, ease:"power2.out"}}, {L0-0.1});\n'
          + f'tl.to(S(".br-flash"), {{opacity:0, scale:1.6, duration:.7, ease:"power2.in"}}, {L0+0.15});\n'
          + f'tl.fromTo(S(".br-glow"), {{opacity:0, scale:.6}}, {{opacity:1, scale:1, duration:1.2, ease:"power2.out"}}, {L0-0.1});\n'
          + f'tl.fromTo(S(".br-logo"), {{opacity:0, scale:.3, rotation:-15}}, {{opacity:1, scale:1, rotation:0, duration:.7, ease:"back.out(1.8)"}}, {L0});\n'
          + f'tl.fromTo(S(".lg-c"), {{scaleY:0, transformOrigin:"50% 100%"}}, {{scaleY:1, duration:.35, stagger:.1, ease:"power3.out"}}, {L0+0.3});\n'
          + f'tl.fromTo(S(".br-l"), {{opacity:0, y:60, filter:"blur(10px)"}}, {{opacity:1, y:0, filter:"blur(0px)", duration:.5, stagger:.05, ease:"power3.out"}}, {L0+0.4});\n'
          + f'tl.fromTo(S(".br-sweep"), {{x:-300, opacity:0}}, {{x:1920, opacity:1, duration:1.1, ease:"power2.inOut"}}, {L0+1.1});\n'
          + f'tl.fromTo(S(".br-line"), {{scaleX:0}}, {{scaleX:1, duration:.7, ease:"power3.out"}}, {L0+1.2});\n'
          + rise(".br-tag", L0 + 1.4, 20)
          + f'tl.fromTo(S(".br-glow"), {{rotation:0}}, {{rotation:40, duration:{dur:.2f}, ease:"none"}}, 0);\n'
          + f'tl.to(S(".br-logo"), {{y:-14, scale:1.06, duration:{max(dur-L0-1,1):.2f}, ease:"sine.inOut"}}, {L0+0.8});\n'
          + f'tl.fromTo(S(".br-name"), {{scale:1}}, {{scale:1.05, duration:{max(dur-L0-1,1):.2f}, ease:"none"}}, {L0+0.8});\n'
          + f'tl.fromTo(S(".br-sweep"), {{x:-300}}, {{x:1920, duration:1.1, ease:"power2.inOut", immediateRender:false}}, {max(dur-2.2, L0+2.6):.2f});\n')
    return scene(sid, dur, body, "", js)

def s_disclaimer(sid, dur, words):
    body = f"""<div class="panel dc-box" style="position:absolute;left:260px;right:260px;top:230px;padding:70px 80px;border-color:rgba(255,99,99,.55)">
<div class="disp red" style="font-size:40px;letter-spacing:.2em">⚠ Disclaimer</div>
<div style="font-size:44px;line-height:1.45;margin-top:28px;font-weight:600">{E(D['disclaimer']['text'])}</div></div>"""
    return scene(sid, dur, body, "", rise(".dc-box", 0.2, 50, 0.7))

def chart_box(img, top, max_h, max_w=1720):
    from PIL import Image
    w, h = Image.open(os.path.join(ENG, img)).size
    bw, bh = max_w, max_w * h / w
    if bh > max_h:
        bh, bw = max_h, max_h * w / h
    return (1920 - bw) / 2, top + (max_h - bh) / 2, bw, bh

def s_index(sid, dur, words, ix):
    tfs = ["monthly", "weekly", "daily"]
    t_w = word_time(words, "weekly", default=(dur - 1.2) / 3)
    t_d = word_time(words, "daily", default=2 * (dur - 1.2) / 3)
    win = [(0, PAD_IN + t_w - 0.2), (PAD_IN + t_w - 0.2, PAD_IN + t_d - 0.2), (PAD_IN + t_d - 0.2, dur)]
    body, js = "", ""
    for k, tf in enumerate(tfs):
        img = f"assets/charts/{ix['ticker'].lower()}_{tf}.jpg"
        c = ix["charts"][tf]
        left, top, bw, bh = chart_box(img, 165, 620)
        fx, fy = c["focus"]
        a, b = win[k]
        body += f"""<div class="ix-f ix-f{k}" style="position:absolute;inset:0;opacity:0">
<div style="position:absolute;left:{left:.0f}px;top:{top:.0f}px;width:{bw:.0f}px;height:{bh:.0f}px;border-radius:18px;overflow:hidden;box-shadow:0 30px 90px rgba(0,0,0,.6);border:1px solid rgba(255,255,255,.14)" data-layout-allow-overflow>
 <img class="ix-img{k}" src="{img}" style="width:100%;height:100%;display:block;transform-origin:{fx*100:.1f}% {fy*100:.1f}%"/></div>
<div class="ix-mk{k}" style="position:absolute;left:{left+fx*bw-30:.0f}px;top:{top+fy*bh-30:.0f}px;width:60px;height:60px;border-radius:50%;border:4px solid #F5B841;box-shadow:0 0 30px rgba(245,184,65,.8)"></div>
<div style="position:absolute;left:100px;top:96px;display:flex;align-items:center;gap:22px">
 <span class="disp" style="font-size:46px">{E(ix['name'])}</span>
 <span class="disp" style="font-size:30px;background:#F5B841;color:#0B1A36;padding:6px 20px;border-radius:10px;letter-spacing:.12em">{tf.upper()}</span>
 <span class="mono teal" style="font-size:36px;font-weight:700">{fmt_pts(ix['value'])}</span></div>
<div class="panel" style="position:absolute;left:100px;right:100px;top:805px;padding:20px 34px"><div style="font-size:34px;font-weight:700">{E(c['caption'])}</div></div>
</div>"""
        js += f'tl.fromTo(S(".ix-f{k}"), {{opacity:0}}, {{opacity:1, duration:.4, ease:"power2.out"}}, {a:.2f});\n'
        if k < 2:
            js += f'tl.to(S(".ix-f{k}"), {{opacity:0, duration:.4, ease:"power2.in"}}, {b - 0.05:.2f});\n'
        js += f'tl.fromTo(S(".ix-img{k}"), {{scale:1}}, {{scale:1.6, duration:{max(b - a - 0.6, 1):.2f}, ease:"power1.inOut"}}, {a + 0.4:.2f});\n'
        js += f'tl.fromTo(S(".ix-mk{k}"), {{opacity:0, scale:2.2}}, {{opacity:1, scale:1, duration:.5, ease:"power3.out"}}, {a + 0.6:.2f});\n'
    return scene(sid, dur, body, "", js)

def s_mood(sid, dur, words):
    m = D["market"]
    cards = "".join(f"""<div class="panel md-c md-c{i}" style="flex:1;padding:34px 38px">
<div class="disp" style="font-size:40px">{E(x['name'])}</div>
<div class="mono teal md-v{i}" style="font-size:64px;font-weight:700;margin-top:8px">{fmt_pts(x['value'])}</div>
<div style="font-size:30px;margin-top:18px"><span class="muted">Support</span> <b class="green mono">{E(x['support'])}</b></div>
<div style="font-size:30px;margin-top:8px"><span class="muted">Resistance</span> <b class="red mono">{E(x['resist'])}</b></div></div>""" for i, x in enumerate(m["indices"]))
    col = {"g": "#2EDB7A", "a": "#F5B841", "r": "#FF6363"}
    moods = "".join(f'<div class="md-m md-m{i}" style="flex:1;padding:24px 30px;border-radius:18px;border:2px solid {col[t]};background:rgba(8,16,36,.55)"><div class="disp" style="font-size:30px;letter-spacing:.12em;color:{col[t]}">{E(a)}</div><div style="font-size:34px;font-weight:700;margin-top:6px">{E(b)}</div></div>' for i, (a, b, t) in enumerate(m["mood"]))
    body = f"""<div class="h2 md-t" style="position:absolute;left:120px;top:140px">{E(m['title'])}</div>
<div style="position:absolute;left:120px;right:120px;top:260px;display:flex;gap:32px">{cards}</div>
<div style="position:absolute;left:120px;right:120px;top:640px;display:flex;gap:32px">{moods}</div>"""
    js = rise(".md-t", .2)
    for i, x in enumerate(m["indices"]):
        js += rise(f".md-c{i}", .5 + i * .25, 50) + count_up(f".md-v{i}", x["value"], .6 + i * .25, 1.3, 0)
    keys = [("bounce", "support"), ("overbought", "rsi"), ("supply",)]
    for i in range(3):
        t = word_time(words, *keys[i], default=dur * (0.25 + 0.2 * i))
        js += rise(f".md-m{i}", PAD_IN + t - 0.2, 30)
    return scene(sid, dur, body, "", js)

ICONS = {
 "high": '<svg viewBox="0 0 64 64"><polyline points="6,50 22,34 32,42 56,14" fill="none" stroke="#F5B841" stroke-width="5"/><line x1="6" y1="12" x2="58" y2="12" stroke="#2EDB7A" stroke-width="3" stroke-dasharray="6 5"/></svg>',
 "range": '<svg viewBox="0 0 64 64"><rect x="8" y="22" width="48" height="20" rx="4" fill="rgba(245,184,65,.15)" stroke="#F5B841" stroke-width="3"/><g stroke="#EEF3FA" stroke-width="4"><line x1="18" y1="26" x2="18" y2="38"/><line x1="28" y1="28" x2="28" y2="37"/><line x1="38" y1="26" x2="38" y2="36"/><line x1="48" y1="27" x2="48" y2="38"/></g></svg>',
 "atr": '<svg viewBox="0 0 64 64"><path d="M4 32 Q10 4 16 32 T28 32 T36 32 T44 32 T52 32 T60 32" fill="none" stroke="#F5B841" stroke-width="4"/></svg>',
 "vol": '<svg viewBox="0 0 64 64"><g fill="#F5B841"><rect x="6" y="14" width="9" height="44"/><rect x="20" y="24" width="9" height="34"/><rect x="34" y="36" width="9" height="22"/><rect x="48" y="46" width="9" height="12"/></g></svg>',
}

def s_method(sid, dur, words):
    m = D["method"]
    cards = "".join(f"""<div class="panel me-c me-c{i}"><div class="me-ic">{ICONS[c['icon']]}</div>
<div class="mono amber" style="font-size:28px">0{i+1}</div>
<div class="disp" style="font-size:44px;line-height:1.1;margin-top:6px">{E(c['name'])}</div>
<div style="font-size:30px;margin-top:18px;line-height:1.35">{E(c['desc'])}</div>
<div class="mono green" style="font-size:28px;margin-top:22px">{E(c['rule'])}</div></div>""" for i, c in enumerate(m["cards"]))
    body = f"""<div class="h2 me-t" style="position:absolute;left:120px;top:140px">{E(m['title'])}</div>
<div style="position:absolute;left:120px;right:120px;top:290px;display:flex;gap:32px">{cards}</div>
<div class="me-sc muted" style="position:absolute;left:120px;top:800px;font-size:32px">→ In sab ko milakar har stock ko ek <b class="amber">Scan Score</b> milta hai</div>"""
    css = ".me-c{flex:1;padding:40px 36px;height:470px}.me-ic{width:90px;height:90px;margin-bottom:22px}.me-ic svg{width:100%;height:100%}"
    js = rise(".me-t", 0.2)
    keys = [("पहली",), ("दूसरी",), ("तीसरी",), ("चौथी",)]
    for i in range(4):
        t = word_time(words, *keys[i], default=dur * (0.13 + 0.18 * i))
        js += rise(f".me-c{i}", PAD_IN + t - 0.1, 60, 0.6)
    js += rise(".me-sc", PAD_IN + word_time(words, "score", default=dur * .8) - 0.6, 20)
    return scene(sid, dur, body, css, js)

def s_intro(sid, dur, words, s, n):
    stats = [("CMP", s["cmp"], 2, "₹", "", ""), ("3M Return", s["r3m"], 1, "+", "%", "green"),
             ("1M Return", s["r1m"], 1, "+", "%", "green"), ("From 52W High", s["from_high"], 1, "", "%", "amber")]
    st = "".join(f'<div class="in-st in-st{i}"><div class="muted" style="font-size:28px;letter-spacing:.1em;text-transform:uppercase">{a}</div><div class="mono {c} in-v{i}" style="font-size:54px;font-weight:700;margin-top:6px">{p}{v:,.{dec}f}{suf}</div></div>' for i, (a, v, dec, p, suf, c) in enumerate(stats))
    body = f"""<div class="disp in-num" style="position:absolute;left:90px;top:160px;font-size:520px;line-height:1;color:transparent;-webkit-text-stroke:4px #F5B841">{n}</div>
<div style="position:absolute;left:560px;top:220px;right:120px">
 <div class="tag in-tk">STOCK #{n} · NSE: {E(s['ticker'])}</div>
 <div class="disp in-nm" style="font-size:128px;line-height:1.05;margin-top:14px">{E(s['name'])}</div>
 <div class="in-ch" style="margin-top:26px"><span class="chip">{E(s['sector'])}</span><span class="chip">{E(s['industry'])}</span></div>
 <div class="in-sc" style="margin-top:46px;display:flex;align-items:center;gap:26px">
  <div class="muted" style="font-size:28px;letter-spacing:.1em">SCAN SCORE</div>
  <div style="width:560px;height:22px;border-radius:11px;background:rgba(255,255,255,.10);overflow:hidden"><div class="in-bar" style="width:{s['score']}%;height:100%;background:linear-gradient(90deg,#F5B841,#2EDB7A);border-radius:11px;transform-origin:left center"></div></div>
  <div class="mono" style="font-size:54px;font-weight:700"><span class="in-score">{s['score']}</span><span class="muted" style="font-size:30px">/100</span></div>
 </div>
 <div style="display:flex;gap:70px;margin-top:56px">{st}</div>
</div>
<div class="in-wipe" style="position:absolute;left:0;top:0;width:1920px;height:1080px;background:linear-gradient(100deg,#F5B841,#F7C960);display:flex;align-items:center;justify-content:center" data-layout-ignore>
 <span class="disp" style="font-size:200px;color:#0B1A36">STOCK #{n}</span></div>"""
    js = ('tl.fromTo(S(".in-wipe"), {x:0}, {x:1920, duration:.55, ease:"power3.inOut"}, .45);\n'
          f'tl.fromTo(S(".in-num"), {{opacity:0, scale:.7}}, {{opacity:1, scale:1, duration:.8, ease:"back.out(1.6)"}}, .7);\n'
          + rise(".in-tk", .8, 20) + rise(".in-nm", .9, 50, .7) + rise(".in-ch", 1.2, 20) + rise(".in-sc", 1.4, 20)
          + 'tl.fromTo(S(".in-bar"), {scaleX:0}, {scaleX:1, duration:1.2, ease:"power2.out"}, 1.6);\n'
          + count_up(".in-score", s["score"], 1.6, 1.2))
    for i, (a, v, dec, p, suf, c) in enumerate(stats):
        js += rise(f".in-st{i}", 2.0 + i * 0.25, 30)
        if i == 0:
            js += count_up(f".in-v{i}", v, 2.0, 1.3, dec, p, suf)
    return scene(sid, dur, body, "", js, fade_in=False)

def s_business(sid, dur, words, s):
    bl = "".join(f'<li class="bz-b bz-b{i}">{E(b)}</li>' for i, b in enumerate(s["about"]))
    n = len(s["about"])
    frame_head = f"""<div style="height:52px;background:#16223d;display:flex;align-items:center;padding:0 22px;gap:10px">
  <span style="width:14px;height:14px;border-radius:7px;background:#FF6363"></span><span style="width:14px;height:14px;border-radius:7px;background:#F5B841"></span><span style="width:14px;height:14px;border-radius:7px;background:#2EDB7A"></span>
  <span class="mono muted" style="margin-left:24px;font-size:28px;background:#0B1A36;padding:4px 24px;border-radius:8px">https://{E(s['website'])}</span></div>"""
    VW, VH = 1180, 590
    scroll_js = ""
    if s.get("site_video"):
        view = f'<video id="{sid}-vid" class="clip" src="{s["site_video"]}" data-start="0" data-duration="{dur:.2f}" data-media-start="0" muted playsinline style="position:absolute;left:0;top:0;width:{VW}px;height:{VH}px;object-fit:cover"></video>'
    else:
        from PIL import Image
        if not os.path.exists(os.path.join(ENG, s.get("site_scroll", "-"))):
            raise SystemExit(f"No website b-roll for {s['ticker']}: run python tools/prepare_assets.py, "
                             f"or add '{s['ticker']} WEBSITE VIDEO.mp4' to the main folder")
        iw, ih = Image.open(os.path.join(ENG, s["site_scroll"])).size
        sh = VW * ih / iw
        travel = max(sh - VH, 0)
        view = f'<img class="bz-page" src="{s["site_scroll"]}" style="position:absolute;left:0;top:0;width:{VW}px;height:{sh:.0f}px"/>'
        # scroll in steps with small holds, like a person reading the page
        steps, t0, t1 = 5, 1.0, dur - 0.9
        seg = (t1 - t0) / steps
        for k in range(steps):
            scroll_js += f'tl.fromTo(S(".bz-page"), {{y:{-travel * k / steps:.0f}}}, {{y:{-travel * (k + 1) / steps:.0f}, duration:{seg * 0.7:.2f}, ease:"power2.inOut", immediateRender:false}}, {t0 + seg * k:.2f});\n'
    body = f"""<div class="h2 bz-t" style="position:absolute;left:110px;top:130px;font-size:64px">Company kya karti hai?</div>
<div class="panel bz-fr" style="position:absolute;left:110px;top:230px;width:{VW}px;padding:0;overflow:hidden" data-layout-allow-overflow>
 {frame_head}
 <div style="width:{VW}px;height:{VH}px;position:relative;background:#fff;overflow:hidden">{view}</div></div>
<ul class="bz-list" style="position:absolute;left:1340px;right:90px;top:250px">{bl}</ul>"""
    css = ".bz-list{list-style:none;padding:0;margin:0}.bz-b{font-size:34px;line-height:1.35;font-weight:600;margin-bottom:30px;padding:18px 0 18px 30px;border-left:5px solid #F5B841}"
    js = rise(".bz-t", .2) + 'tl.fromTo(S(".bz-fr"), {opacity:0, y:60, rotationY:-8}, {opacity:1, y:0, rotationY:0, duration:.8, ease:"power3.out"}, .45);\n' + scroll_js
    for i in range(n):
        js += rise(f".bz-b{i}", 0.9 + (dur * 0.72 / n) * i, 30, .6)
    return scene(sid, dur, body, css, js)

def s_fund(sid, dur, words, s):
    col = {"g": "#2EDB7A", "b": "#FF6363", "n": "#EEF3FA"}
    cards = "".join(f'<div class="panel fd-c fd-c{i}"><div class="muted" style="font-size:30px;letter-spacing:.02em;text-transform:uppercase">{E(a)}</div><div class="mono" style="font-size:42px;font-weight:700;margin-top:10px;color:{col[t]}">{E(b)}</div></div>' for i, (a, b, t) in enumerate(s["metrics"]))
    body = f"""<div class="tag fd-tk" style="position:absolute;left:120px;top:120px">{E(s['ticker'])} · FUNDAMENTALS</div>
<div class="h2 fd-t" style="position:absolute;left:120px;top:160px;font-size:72px">Fundamental Snapshot</div>
<div style="position:absolute;left:120px;right:120px;top:270px;display:grid;grid-template-columns:repeat(5,1fr);gap:22px">{cards}</div>
<div style="position:absolute;left:120px;right:120px;top:680px;display:flex;gap:30px">
 <div class="panel fd-g" style="flex:1;padding:26px 40px;border-color:rgba(46,219,122,.55)"><div class="disp green" style="font-size:32px;letter-spacing:.1em">✓ Achhi baat</div><div style="font-size:34px;font-weight:600;margin-top:8px">{E(s['good'])}</div></div>
 <div class="panel fd-b" style="flex:1;padding:26px 40px;border-color:rgba(255,99,99,.55)"><div class="disp red" style="font-size:32px;letter-spacing:.1em">! Chinta ki baat</div><div style="font-size:34px;font-weight:600;margin-top:8px">{E(s['concern'])}</div></div>
</div>
<div class="muted" style="position:absolute;left:120px;top:870px;font-size:28px">Source: scanner data (Yahoo Finance) · verify on Screener.in / NSE</div>"""
    css = ".fd-c{padding:24px 24px;height:176px}"
    js = rise(".fd-tk", .15, 15) + rise(".fd-t", .25)
    for i in range(len(s["metrics"])):
        js += f'tl.fromTo(S(".fd-c{i}"), {{opacity:0, y:30, rotationX:-50}}, {{opacity:1, y:0, rotationX:0, duration:.55, ease:"power3.out"}}, {.6 + i * .12:.2f});\n'
    tg = word_time(words, "अच्छी", "strong", default=dur * .22)
    tb = word_time(words, "चिंता", default=dur * .55)
    js += rise(".fd-g", PAD_IN + tg - 0.2, 40) + rise(".fd-b", PAD_IN + tb - 0.2, 40)
    return scene(sid, dur, body, css, js)

def s_chart(sid, dur, words, s, tf):
    c = s["charts"][tf]
    img = f"assets/charts/{s['ticker'].lower()}_{tf}.jpg"
    left, top, bw, bh = chart_box(img, 165, 620)
    fx, fy = c["focus"]
    mx, my = left + fx * bw, top + fy * bh
    chips = "".join(f'<span class="chip ch-chip ch-chip{i}">{E(x)}</span>' for i, x in enumerate(c["chips"]))
    body = f"""<div style="position:absolute;left:100px;top:96px;display:flex;align-items:center;gap:22px" class="ch-hd">
 <span class="disp" style="font-size:46px">{E(s['name'])}</span>
 <span class="disp" style="font-size:30px;background:#F5B841;color:#0B1A36;padding:6px 20px;border-radius:10px;letter-spacing:.12em">{tf.upper()} CHART</span></div>
<div class="ch-box" style="position:absolute;left:{left:.0f}px;top:{top:.0f}px;width:{bw:.0f}px;height:{bh:.0f}px;border-radius:18px;overflow:hidden;box-shadow:0 30px 90px rgba(0,0,0,.6);border:1px solid rgba(255,255,255,.14)" data-layout-allow-overflow>
 <img class="ch-img" src="{img}" style="width:100%;height:100%;display:block;transform-origin:{fx*100:.1f}% {fy*100:.1f}%"/>
 <div class="ch-shine" style="position:absolute;top:0;left:0;width:300px;height:100%;background:linear-gradient(90deg,transparent,rgba(255,255,255,.35),transparent)" data-layout-ignore></div>
</div>
<div class="ch-mk" style="position:absolute;left:{mx-34:.0f}px;top:{my-34:.0f}px;width:68px;height:68px;border-radius:50%;border:4px solid #F5B841;box-shadow:0 0 30px rgba(245,184,65,.8)"></div>
<div class="panel ch-cap" style="position:absolute;left:100px;right:100px;top:805px;padding:18px 34px;display:flex;align-items:center;justify-content:space-between;gap:24px">
 <div style="font-size:32px;font-weight:700">{E(c['caption'])}</div><div style="white-space:nowrap">{chips}</div></div>"""
    zoom_end = dur - 0.5
    js = (rise(".ch-hd", .1, 15) + 'tl.fromTo(S(".ch-box"), {opacity:0, scale:.94, y:30}, {opacity:1, scale:1, y:0, duration:.7, ease:"power3.out"}, .15);\n'
          + f'tl.fromTo(S(".ch-shine"), {{x:-320}}, {{x:{bw+40:.0f}, duration:1.0, ease:"power2.inOut"}}, .7);\n'
          + f'tl.fromTo(S(".ch-img"), {{scale:1}}, {{scale:1.75, duration:{max(zoom_end-1.6,1):.2f}, ease:"power1.inOut"}}, 1.4);\n'
          + 'tl.fromTo(S(".ch-mk"), {opacity:0, scale:2.2}, {opacity:1, scale:1, duration:.6, ease:"power3.out"}, 1.1);\n'
          + f'tl.to(S(".ch-mk"), {{scale:1.25, duration:.7, ease:"sine.inOut", yoyo:true, repeat:{int((dur-2)/0.7)//2*2+1}}}, 1.7);\n'
          + rise(".ch-cap", .7, 30))
    for i in range(len(c["chips"])):
        js += f'tl.fromTo(S(".ch-chip{i}"), {{opacity:0, scale:.6}}, {{opacity:1, scale:1, duration:.35, ease:"back.out(2)"}}, {dur * (0.3 + 0.18 * i):.2f});\n'
    return scene(sid, dur, body, "", js)

def s_levels(sid, dur, words, s):
    lo, hi = s["invalid"] * 0.985, s["watch"] * 1.012
    Y = lambda v: 860 - (v - lo) / (hi - lo) * 560
    yw, yc, yi = Y(s["watch"]), Y(s["cmp"]), Y(s["invalid"])
    lw = min(yw, yc - 74)
    up = (s["watch"] / s["cmp"] - 1) * 100
    line = lambda cls, y, color, dash: f'<div class="{cls}" style="position:absolute;left:120px;width:620px;top:{y-2:.0f}px;height:0;border-top:4px {dash} {color};transform-origin:left center"></div>'
    lab = lambda cls, y, color, t, v: f'<div class="{cls}" style="position:absolute;left:760px;top:{y-32:.0f}px;white-space:nowrap"><span class="disp" style="font-size:30px;color:{color};letter-spacing:.08em">{t}</span> <span class="mono" style="font-size:38px;font-weight:700;margin-left:10px">{v}</span></div>'
    checks = [("5-Day Range", f"{s['range5d']}%", s["range5d"] < 6), ("ATR Contraction", f"{s['atr']:.2f}", s["atr"] < 1),
              ("Volume Dry-Up", f"{s['voldry']:.2f}x", s["voldry"] < 1), ("From 52W High", f"{s['from_high']:+.1f}%", s["from_high"] > -3)]
    ck = "".join(f'<div class="lv-k lv-k{i}" style="display:flex;justify-content:space-between;align-items:center;padding:20px 0;border-bottom:1px solid rgba(255,255,255,.10)"><span style="font-size:30px">{a}</span><span class="mono" style="font-size:36px;font-weight:700;color:{"#2EDB7A" if ok else "#F5B841"}">{b} {"✓" if ok else "!"}</span></div>' for i, (a, b, ok) in enumerate(checks))
    body = f"""<div class="tag lv-tk" style="position:absolute;left:120px;top:120px">{E(s['ticker'])} · LEVELS (SCAN SE)</div>
<div class="h2 lv-t" style="position:absolute;left:120px;top:160px;font-size:72px">Levels to Watch</div>
<div class="lv-zr" style="position:absolute;left:120px;width:620px;top:{yc:.0f}px;height:{yi-yc:.0f}px;background:linear-gradient(180deg,rgba(255,99,99,.10),rgba(255,99,99,.32));transform-origin:center top"></div>
<div class="lv-zrt disp red" style="position:absolute;left:150px;top:{(yc+yi)/2-26:.0f}px;font-size:40px">Risk zone · {s['risk']}%</div>
{line("lv-lw", yw, "#F5B841", "dashed")}{line("lv-lc", yc, "#EEF3FA", "solid")}{line("lv-li", yi, "#FF6363", "solid")}
<div class="lv-dot" style="position:absolute;left:{120-14}px;top:{yc-14:.0f}px;width:28px;height:28px;border-radius:50%;background:#EEF3FA;box-shadow:0 0 24px rgba(255,255,255,.8)"></div>
{lab("lv-aw", lw, "#F5B841", "LEVEL TO WATCH", fmt_money(s['watch']) + f' <span class="amber" style="font-size:28px">({up:+.1f}%)</span>')}
{lab("lv-ac", yc, "#EEF3FA", "CMP", fmt_money(s['cmp']))}
{lab("lv-ai", yi, "#FF6363", "INVALIDATION", fmt_money(s['invalid']) + f' <span class="red" style="font-size:28px">(−{s["risk"]}%)</span>')}
<div class="panel lv-p" style="position:absolute;left:1480px;right:90px;top:280px;padding:30px 36px">
 <div class="disp amber" style="font-size:30px;letter-spacing:.1em;margin-bottom:6px">Setup Quality</div>{ck}</div>"""
    tw = PAD_IN + word_time(words, "watch", default=dur * 0.18)
    ti = PAD_IN + word_time(words, "invalid", default=dur * 0.55)
    js = rise(".lv-tk", .15, 15) + rise(".lv-t", .25)
    for (l, a), t in zip((("lv-lc", "lv-ac"), ("lv-lw", "lv-aw"), ("lv-li", "lv-ai")), (0.7, tw - 0.2, ti - 0.2)):
        js += f'tl.fromTo(S(".{l}"), {{scaleX:0}}, {{scaleX:1, duration:.8, ease:"power3.out"}}, {t:.2f});\n' + rise(f".{a}", t + .3, 20)
    js += 'tl.fromTo(S(".lv-dot"), {opacity:0, x:0}, {opacity:1, x:600, duration:1.4, ease:"power2.inOut"}, .8);\n'
    js += f'tl.fromTo(S(".lv-zr"), {{opacity:0, scaleY:0}}, {{opacity:1, scaleY:1, duration:.8, ease:"power2.out"}}, {ti + 0.2:.2f});\n' + rise(".lv-zrt", ti + .7, 15)
    js += rise(".lv-p", 1.0, 40)
    for i in range(4):
        js += rise(f".lv-k{i}", 1.3 + i * .2, 15, .4)
    return scene(sid, dur, body, "", js)

def s_compare(sid, dur, words):
    cols = ["Stock", "CMP", "Score", "3M", "5D Range", "ATR", "Vol Dry-Up", "Watch", "Invalid", "Risk"]
    head = "".join(f"<th>{c}</th>" for c in cols)
    rows = ""
    for i, s in enumerate(D["stocks"]):
        g = lambda ok: "green" if ok else "amber"
        rows += f"""<tr class="cp-r cp-r{i}"><td class="disp" style="font-size:34px;text-align:left">{E(s['ticker'])}</td><td>{fmt_money(s['cmp'])}</td><td>{s['score']}</td>
<td class="green">+{s['r3m']}%</td><td class="{g(s['range5d']<6)}">{s['range5d']}%</td><td class="{g(s['atr']<1)}">{s['atr']:.2f}</td><td class="{g(s['voldry']<1)}">{s['voldry']:.2f}x</td>
<td class="amber">{fmt_money(s['watch'])}</td><td class="red">{fmt_money(s['invalid'])}</td><td class="red" style="font-weight:800">{s['risk']}%</td></tr>"""
    body = f"""<div class="h2 cp-t" style="position:absolute;left:100px;top:130px">Teeno Stocks · Ek Nazar Me</div>
<div class="panel cp-p" style="position:absolute;left:100px;right:100px;top:260px;padding:16px 30px">
<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>
<div class="muted cp-n" style="position:absolute;left:100px;top:845px;font-size:28px"><span class="green">Green</span> = scan criteria pass · <span class="amber">Amber</span> = abhi pass nahi · Levels scanner se hain, recommendation nahi</div>"""
    css = "table{width:100%;border-collapse:collapse}th{font-size:28px;color:#A3B3CC;letter-spacing:0;text-transform:uppercase;padding:16px 6px;text-align:center;border-bottom:1px solid rgba(255,255,255,.14)}td{font-family:'JetBrains Mono',monospace;font-size:30px;font-weight:700;text-align:center;padding:54px 10px;border-bottom:1px solid rgba(255,255,255,.07)}"
    js = rise(".cp-t", .2) + rise(".cp-p", .4, 40)
    keys = [("anand",), ("tech",), ("divi",)]
    for i in range(3):
        t = PAD_IN + word_time(words, *keys[i], default=dur * (0.16 + 0.27 * i)) - 0.2
        js += f'tl.fromTo(S(".cp-r{i}"), {{opacity:0, x:-40}}, {{opacity:1, x:0, duration:.6, ease:"power3.out"}}, {t:.2f});\n'
    js += rise(".cp-n", dur * .62, 15)
    return scene(sid, dur, body, css, js)

def s_outro(sid, dur, words):
    o = D["outro"]
    rules = "".join(f'<div class="panel ou-r ou-r{i}" style="flex:1;padding:34px 36px"><div class="mono amber" style="font-size:30px">0{i+1}</div><div style="font-size:38px;font-weight:700;margin-top:10px;line-height:1.25">{E(r)}</div></div>' for i, r in enumerate(o["rules"]))
    body = f"""<div class="disp ou-h" style="position:absolute;left:120px;top:140px;font-size:150px;line-height:1">{E(o['headline'])}</div>
<div style="position:absolute;left:120px;right:120px;top:350px;display:flex;gap:30px">{rules}</div>
<div class="ou-sub" style="position:absolute;left:120px;top:600px;display:flex;gap:24px;align-items:center">
 <div style="width:96px;height:96px">{LOGO_SVG}</div>
 <div class="ou-like disp" style="font-size:40px;padding:22px 44px;border-radius:16px;border:2px solid rgba(255,255,255,.35)">LIKE</div>
 <div class="ou-btn disp" style="font-size:44px;padding:22px 54px;border-radius:16px;background:#E62117;color:#fff">SUBSCRIBE · {E(D['channel']['name'].upper())}</div>
 <div class="ou-cm disp" style="font-size:40px;padding:22px 44px;border-radius:16px;border:2px solid rgba(255,255,255,.35)">Next stock? Comment karo</div></div>
<div class="muted ou-dc" style="position:absolute;left:120px;right:120px;top:770px;font-size:28px;line-height:1.5">{E(D['disclaimer']['text'])}</div>"""
    js = rise(".ou-h", .2, 60, .8)
    for i in range(3):
        js += rise(f".ou-r{i}", dur * (0.08 + 0.1 * i), 40)
    t = PAD_IN + word_time(words, "like", default=dur * 0.55) - 0.3
    js += rise(".ou-sub", t, 40) + f'tl.fromTo(S(".ou-btn"), {{scale:1}}, {{scale:1.1, duration:.35, yoyo:true, repeat:3, ease:"sine.inOut"}}, {t+0.9:.2f});\n'
    js += rise(".ou-dc", dur * .38, 15)
    return scene(sid, dur, body, "", js)

def s_chrome(sid, dur, hide=None):
    body = f"""<div style="position:absolute;left:48px;top:24px;display:flex;align-items:center;gap:14px;padding:6px 20px 6px 8px;border-radius:14px;background:rgba(6,12,30,.72)">
 <div style="width:44px;height:44px">{LOGO_SVG}</div>
 <span class="disp" style="font-size:30px;letter-spacing:.14em">{E(D['channel']['name'].upper())}</span></div>
<div class="mono" style="position:absolute;right:48px;top:30px;font-size:28px;letter-spacing:.06em;color:#C9D6EA;padding:8px 18px;border-radius:12px;background:rgba(6,12,30,.72)">{E(D['week_date'])} · EDUCATIONAL ONLY</div>
<div style="position:absolute;left:0;right:0;bottom:0;height:6px;background:rgba(255,255,255,.08)"><div class="cr-bar" style="width:100%;height:100%;background:linear-gradient(90deg,#2DD4BF,#F5B841);transform-origin:left center"></div></div>"""
    js = f'tl.fromTo(S(".cr-bar"), {{scaleX:0}}, {{scaleX:1, duration:{dur-0.1:.2f}, ease:"none"}}, 0);\n'
    if hide:  # keep the channel intro clean
        a, b = hide
        js += f'tl.fromTo("#{sid}-wrap", {{opacity:1}}, {{opacity:0, duration:.3, immediateRender:false}}, {max(a-0.3,0):.2f});\n'
        js += f'tl.to("#{sid}-wrap", {{opacity:1, duration:.3}}, {b:.2f});\n'
    out = scene(sid, dur, body, "", js, fade_in=False)
    return out.replace(f'tl.to("#{sid}-wrap", {{ opacity: 0, y: -16, duration: 0.35, ease: "power2.in" }}, {dur-0.45:.2f});\n', "")

def s_bgfx(sid, dur):
    """Animated navy 'aurora' background: soft colour fields drifting slowly for the whole video."""
    blobs = [("#14B8A6", .30, 1100, -200, -250), ("#6366F1", .30, 1200, 1100, 300), ("#F5B841", .13, 900, 300, 650), ("#0EA5E9", .20, 1000, 1300, -350)]
    body = f'<div style="position:absolute;inset:0;background:linear-gradient(160deg,#0B1A36 0%,#112B55 48%,#0A2240 100%)"></div>'
    js = ""
    for i, (c, a, size, x, y) in enumerate(blobs):
        body += f'<div class="bg-b bg-b{i}" style="position:absolute;left:{x}px;top:{y}px;width:{size}px;height:{size}px;border-radius:50%;background:radial-gradient(circle,{c} 0%,transparent 68%);opacity:{a}" data-layout-ignore></div>'
        period = 17 + i * 5
        reps = int(dur / period)
        dx, dy = [(260, 160), (-300, -120), (220, -200), (-200, 220)][i]
        js += f'tl.fromTo(S(".bg-b{i}"), {{x:0, y:0, scale:1}}, {{x:{dx}, y:{dy}, scale:1.18, duration:{period}, ease:"sine.inOut", yoyo:true, repeat:{max(reps - 1, 0)}}}, 0);\n'
    body += ('<div style="position:absolute;inset:0;background:linear-gradient(rgba(255,255,255,.035) 1px,transparent 1px) 0 0/80px 80px,'
             'linear-gradient(90deg,rgba(255,255,255,.035) 1px,transparent 1px) 0 0/80px 80px" data-layout-ignore></div>'
             '<div style="position:absolute;inset:0;background:radial-gradient(ellipse at center,transparent 55%,rgba(3,8,22,.55) 100%)" data-layout-ignore></div>')
    out = scene(sid, dur, body, "", js, fade_in=False)
    return out.replace(f'tl.to("#{sid}-wrap", {{ opacity: 0, y: -16, duration: 0.35, ease: "power2.in" }}, {dur-0.45:.2f});\n', "")

def s_captions(sid, dur, groups):
    """Karaoke captions: one group (3-5 words) at a time, the spoken word lights up amber."""
    html_g, data = [], []
    for gi, g in enumerate(groups):
        ws = "".join(f'<span class="cw" id="cw{gi}-{wi}">{E(w["t"])}</span> ' for wi, w in enumerate(g["w"]))
        html_g.append(f'<div class="cg" id="cg{gi}"><span class="cp">{ws.strip()}</span></div>')
        data.append([round(g["s"], 3), round(g["e"], 3), [[round(w["s"], 3), round(w["e"], 3)] for w in g["w"]]])
    return f"""<template>
<style>
@font-face{{font-family:'Noto Sans Devanagari';src:url('assets/fonts/NotoSansDevanagari-Bold.ttf');font-weight:700}}
#root{{position:absolute;inset:0}}
.cg{{position:absolute;left:0;right:0;bottom:78px;text-align:center;opacity:0;overflow:visible}}
.cp{{display:inline-block;padding:10px 30px 14px;border-radius:18px;background:rgba(6,12,30,.78);border:1px solid rgba(255,255,255,.10);font-family:'Noto Sans Devanagari',Inter,sans-serif;font-weight:700;font-size:50px;line-height:1.35;color:#FFFFFF}}
.cw{{display:inline-block;transform-origin:50% 70%;margin:0 .14em}}
</style>
<div id="root" data-composition-id="{sid}" data-width="1920" data-height="1080" data-layout-allow-caption-zone>
{chr(10).join(html_g)}
</div>
<script>
(function(){{
const tl = gsap.timeline({{ paused: true }});
const G = {json.dumps(data)};
G.forEach((g, gi) => {{
  const el = document.getElementById("cg" + gi);
  tl.fromTo(el, {{opacity:0, y:14}}, {{opacity:1, y:0, duration:0.14, ease:"power2.out"}}, g[0]);
  g[2].forEach((w, wi) => {{
    const we = document.getElementById("cw" + gi + "-" + wi);
    tl.fromTo(we, {{color:"#FFFFFF", scale:1}}, {{color:"#F5B841", scale:1.08, duration:0.08, immediateRender:false}}, w[0]);
    tl.to(we, {{color:"#FFFFFF", scale:1, duration:0.1}}, Math.max(w[1], w[0] + 0.1));
  }});
  tl.to(el, {{opacity:0, duration:0.12, ease:"power2.in"}}, g[1] - 0.12);
  tl.set(el, {{opacity:0, visibility:"hidden"}}, g[1]);
}});
window.__timelines["{sid}"] = tl;
}})();
</script>
</template>
"""

def make_groups(words, offset, max_words=5, gap=0.22):
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["s"] - cur[-1]["e"] > gap):
            groups.append(cur); cur = []
        cur.append({"t": w["t"], "s": w["s"] + offset, "e": w["e"] + offset})
    if cur:
        groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        s = max(g[0]["s"] - 0.08, 0.15)
        e = g[-1]["e"] + 0.25
        if i + 1 < len(groups):
            e = min(e, groups[i + 1][0]["s"] - 0.1)
        out.append({"s": s, "e": max(e, s + 0.4), "w": g})
    return out

# ---------------------------------------------------------------- assemble
def main():
    plan = [("hook", D["hook"]["vo"], s_hook, ()), ("brand", D["channel"]["vo"], s_brand, ()),
            ("disclaimer", D["disclaimer"]["vo"], s_disclaimer, ())]
    for ix in D["market"]["indices"]:
        plan.append((f"mkt-{ix['id']}", ix["vo"], s_index, (ix,)))
    plan += [("mkt-mood", D["market"]["mood_vo"], s_mood, ()), ("method", D["method"]["vo"], s_method, ())]
    chapters = [("hook", "Is hafte ka scan"), ("brand", f"{D['channel']['name']} intro"), ("disclaimer", "Disclaimer"),
                (f"mkt-{D['market']['indices'][0]['id']}", "Market ka mood (Nifty, Bank Nifty, Sensex)"), ("method", "Scanner kya dekhta hai")]
    for n, s in enumerate(D["stocks"], 1):
        p = s["id"]
        plan += [(f"{p}-intro", s["vo"]["intro"], s_intro, (s, n)), (f"{p}-business", s["vo"]["business"], s_business, (s,)),
                 (f"{p}-fund", s["vo"]["fund"], s_fund, (s,))]
        plan += [(f"{p}-{tf}", s["vo"][tf], s_chart, (s, tf)) for tf in ("monthly", "weekly", "daily")]
        plan += [(f"{p}-levels", s["vo"]["levels"], s_levels, (s,))]
        chapters.append((f"{p}-intro", f"#{n} {s['name']} ({s['ticker']})"))
    plan += [("compare", D["compare"]["vo"], s_compare, ()), ("outro", D["outro"]["vo"], s_outro, ())]
    chapters += [("compare", "Teeno stocks ka comparison"), ("outro", "Process + disclaimer")]

    for f in os.listdir(COMP):
        if f.endswith(".html"):
            os.remove(os.path.join(COMP, f))
    t, hosts, audios, starts, cap_groups = 0.0, [], [], {}, []
    for sid, vo, fn, args in plan:
        src, vd, words = voice_for(sid, vo)
        lead = BRAND_VO_DELAY if sid == "brand" else PAD_IN
        dur = round(lead + vd + PAD_OUT, 2)
        if any(k in sid for k in ("-monthly", "-weekly", "-daily")):
            dur = max(dur, 9.0)
        open(os.path.join(COMP, sid + ".html"), "w", encoding="utf-8").write(fn(sid, dur, words, *args))
        hosts.append(f'<div id="{sid}" class="clip" data-composition-id="{sid}" data-composition-src="compositions/{sid}.html" data-start="{t:.2f}" data-duration="{dur:.2f}" data-track-index="1" data-track-kind="graphics" data-width="1920" data-height="1080" style="z-index:2"></div>')
        audios.append(f'<audio id="vo-{sid}" class="clip" src="{src}" data-start="{t+lead:.2f}" data-duration="{vd:.2f}" data-track-index="3" data-volume="1"></audio>')
        if sid != "brand":
            cap_groups += make_groups(words, t + PAD_IN)
        starts[sid] = (t, dur)
        t += dur
    total = round(t, 2)
    open(os.path.join(COMP, "chrome.html"), "w", encoding="utf-8").write(s_chrome("chrome", total, (starts["brand"][0], starts["brand"][0] + starts["brand"][1])))
    open(os.path.join(COMP, "bgfx.html"), "w", encoding="utf-8").write(s_bgfx("bgfx", total))
    open(os.path.join(COMP, "captions.html"), "w", encoding="utf-8").write(s_captions("captions", total, cap_groups))

    music, mt, k = [], 0.0, 0
    tracks = sorted(f for f in os.listdir(MUSIC) if f.lower().endswith((".mp3", ".wav", ".m4a")))
    while tracks and mt < total:
        f = tracks[k % len(tracks)]
        md = min(probe(os.path.join(MUSIC, f)), total - mt)
        last = mt + md >= total - 0.01
        music.append(f'<audio id="music-{k}" class="clip" src="assets/music/{f}" data-start="{mt:.2f}" data-duration="{md:.2f}" data-track-index="4" data-volume="0.14" data-fade-in="{2 if k == 0 else 1.5}" data-fade-out="{3 if last else 1.5}"></audio>')
        mt += md
        k += 1

    host = lambda i, z, kind="graphics": f'<div id="{i}" class="clip" data-composition-id="{i}" data-composition-src="compositions/{i}.html" data-start="0" data-duration="{total:.2f}" data-track-index="{z}" data-track-kind="{kind}" data-width="1920" data-height="1080" style="z-index:{z}"></div>'
    index = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{margin:0;width:1920px;height:1080px;overflow:hidden;background:{NAVY}}}
</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total:.2f}" data-width="1920" data-height="1080">
{host("bgfx", 0)}
{chr(10).join(hosts)}
{host("chrome", 5)}
{host("captions", 6, "captions")}
{chr(10).join(audios)}
{chr(10).join(music)}
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
window.__timelines["main"] = tl;
</script>
</body>
</html>
"""
    open(os.path.join(ENG, "index.html"), "w", encoding="utf-8").write(index)

    ts = lambda x: f"{int(x)//60}:{int(x)%60:02d}"
    lines = [f"{ts(starts[sid][0])} {label}" for sid, label in chapters]
    open(os.path.join(OUT, "chapters.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    json.dump({k: v for k, v in starts.items()}, open(os.path.join(OUT, "scene_times.json"), "w"), indent=1)
    print(f"Built {len(plan)} scenes · {len(cap_groups)} caption groups · total {ts(total)} ({total:.1f}s) · music tracks: {len(tracks)}")
    print("\n".join(lines))

    if "--render" in sys.argv:
        q = "draft" if "--draft" in sys.argv else "delivery"
        out = os.path.join(OUT, f"Weekly_Stock_Scan_{D['week_date'].replace(' ', '_')}.mp4")
        subprocess.run(f'npx hyperframes render -q {q} -o "{out}"', cwd=ENG, shell=True, check=True)
        bs, bd = starts["brand"]
        intro = os.path.join(OUT, f"{D['channel']['name']}_Channel_Intro.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{bs:.2f}", "-i", out, "-t", f"{bd:.2f}", "-c:v", "libx264", "-crf", "16",
                        "-c:a", "aac", "-b:a", "192k", intro], check=True)
        print("Rendered:", out, "\nChannel intro:", intro)

if __name__ == "__main__":
    main()
