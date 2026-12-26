"""
Chartyaan — Trading Motivation video builder (single voice, cinematic).

  python tools/build_motivation.py ep001             # voice + captions + scenes + docs + thumbnail
  python tools/build_motivation.py ep001 --render    # ...then render the MP4 into motivation/ep001/

Episode content lives in motivation/<ep>/episode.json.
Your voice: record each scene in Tella, save as motivation/<ep>/voice_user/<scene-id>.mp3 (or .wav/.m4a).
Visuals: generate images from motivation/<ep>/02_VISUAL_PROMPTS.md, save as motivation/<ep>/images/<scene-id>.png (or .jpg).
Music: drop tracks in motivation-engine/assets/music/.
"""
import json, os, re, random, shutil, subprocess, sys, html
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_video as bv  # reuse voice, captions, background, brand intro, helpers

ROOT = bv.ROOT
ENG = os.path.join(ROOT, "motivation-engine")
COMP = os.path.join(ENG, "compositions")
E = html.escape
slug = next((a for a in sys.argv[1:] if not a.startswith("--")), "ep001")
EPDIR = os.environ.get("CHARTYAAN_EPDIR") or os.path.join(ROOT, "motivation", slug)   # daily videos live in daily/out/<date>
EP = json.load(open(os.path.join(EPDIR, "episode.json"), encoding="utf-8"))
slug = EP.get("slug", slug)

# point the shared helpers at the motivation project
bv.ENG, bv.COMP = ENG, COMP
bv.VOICE = os.path.join(ENG, "assets", "voice")
bv.VOICE_USER = os.path.join(ENG, "assets", "voice_user")
bv.MUSIC = os.path.join(ENG, "assets", "music")
for d in (COMP, bv.VOICE, bv.VOICE_USER, bv.MUSIC, os.path.join(ENG, "assets", "img", slug),
          os.path.join(EPDIR, "voice_user"), os.path.join(EPDIR, "images"), os.path.join(EPDIR, "facecam")):
    os.makedirs(d, exist_ok=True)
bv.D = {"voice": EP.get("voice", "hi-IN-MadhurNeural"), "voice_rate": EP.get("voice_rate", "+0%"),
        "channel": {"name": "Chartyaan", "tagline": EP.get("series", "Money · Mindset · Market")},
        "brand": "CHARTYAAN", "week_date": EP.get("header", f"EP {EP['ep']:02d}")}
scene, rise, count_up, PAD_IN, PAD_OUT = bv.scene, bv.rise, bv.count_up, bv.PAD_IN, bv.PAD_OUT

COL = {"white": "#F4F7FC", "amber": "#F5B841", "red": "#FF5A5A", "green": "#2EDB7A", "teal": "#2DD4BF", "muted": "#A3B3CC"}
SIZE = {"big": 150, "mid": 92, "small": 40}
MOOD_GLOW = {"cold": "#FF3B3B", "killer1": "#FF3B3B", "killer2": "#FF8A3D", "killer3": "#5AA9FF", "chart": "#2DD4BF",
             "turn": "#F5B841", "rules": "#2EDB7A", "close": "#F5B841"}

def find_after(words, key, after):
    """Start time of the first spoken word containing `key` at/after `after` seconds (voice clock)."""
    if not key:
        return None
    k = key.lower()
    for w in words:
        if w["s"] >= after - 0.01 and k in w["t"].lower():
            return w["s"]
    return None

def beat_times(words, keys, dur):
    out, last = [], 0.0
    n = len(keys)
    for i, k in enumerate(keys):
        t = find_after(words, k, last)
        if t is None:
            t = max(last + 0.8, (dur - 1.2) * (i + 0.3) / max(n, 1))
        out.append(PAD_IN + t)
        last = t + 0.05
    return out

def _norm(name):
    n = os.path.splitext(name)[0].lower()
    n = re.sub(r"^scene", "", n)
    return re.sub(r"[^a-z0-9]", "", n)

def image_for(sid):
    """Finds images/<sid>.png — also forgiving names like 'scene- rule.jpg' (-> rules).
    Crops the bottom-right corner a little so AI watermarks (Gemini sparkle) disappear."""
    d = os.path.join(EPDIR, "images")
    want = _norm(sid)
    files = [f for f in sorted(os.listdir(d)) if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
    ids = {_norm(x["id"]) for x in EP["scenes"]}
    exact = [f for f in files if _norm(f) == want]
    # loose match ('rule' -> rules, 'killer' -> killer1) only when this scene has no exact file
    loose = [f for f in files if _norm(f) not in ids and len(_norm(f)) >= 4
             and (want.startswith(_norm(f)) or _norm(f).startswith(want))]
    for f in (exact or loose)[:1]:
            from PIL import Image
            im = Image.open(os.path.join(d, f)).convert("RGB")
            w, h = im.size
            im = im.crop((int(w * .02), int(h * .02), int(w * .89), int(h * .89))).resize((1920, 1080), Image.LANCZOS)
            dst_rel = f"assets/img/{slug}/{sid}.jpg"
            im.save(os.path.join(ENG, dst_rel), quality=92)
            return dst_rel
    return None

def video_bg_for(sid, dur):
    """images/<scene>.mp4 (AI video) -> background clip exactly as long as the scene:
    watermark corner cropped, upscaled to 1080p, slowed a little, played forward+backward in a loop (no jump cut)."""
    d = os.path.join(EPDIR, "images")
    vids = [f for f in sorted(os.listdir(d)) if os.path.splitext(f)[1].lower() in (".mp4", ".mov", ".webm", ".m4v")]
    mapped = EP.get("image_map", {}).get(sid)   # episode.json: {"cold": "any_file_name.mp4"} for oddly named files
    if mapped and mapped in vids:
        vids = [mapped]
        want, ids = _norm(mapped), set()
    else:
        want, ids = _norm(sid), {_norm(x["id"]) for x in EP["scenes"]}
    exact = [f for f in vids if _norm(f) == want]
    loose = [f for f in vids if _norm(f) not in ids and len(_norm(f)) >= 4 and (want.startswith(_norm(f)) or _norm(f).startswith(want))]
    src = os.path.join(d, (exact or loose)[0]) if (exact or loose) else None
    if not src:
        return None
    rel = f"assets/img/{slug}/{sid}_bg.mp4"
    out = os.path.join(ENG, rel)
    stamp = out + ".src"
    key = f"{src}:{os.path.getmtime(src)}:{dur:.2f}"
    if not (os.path.exists(out) and os.path.exists(stamp) and open(stamp).read() == key):
        print("  b-roll video ->", sid)
        pp = out + ".pingpong.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-an", "-filter_complex",
                        "[0:v]crop=iw*0.88:ih*0.88:iw*0.02:ih*0.02,scale=1920:1080:flags=lanczos,setpts=1.35*PTS,fps=30,format=yuv420p,split[f][r];"
                        "[r]reverse[rv];[f][rv]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", pp], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", pp, "-t", f"{dur:.2f}", "-an",
                        "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p", out], check=True)
        os.remove(pp)
        open(stamp, "w").write(key)
    return rel

def backdrop(sid, dur):
    """Cinematic background: your AI image with a slow push-in, or a moody light + particles fallback."""
    img = None if sid in EP.get("skip_images", []) else image_for(sid)
    glow = MOOD_GLOW.get(sid, "#2DD4BF")
    stype = next((x["type"] for x in EP["scenes"] if x["id"] == sid), "statement")
    # busy info scenes (cards / chart / rules): soften the photo so the graphics stay readable
    filt = "" if stype == "statement" else "filter:blur(5px) brightness(.62) saturate(.85);"
    vid = None if sid in EP.get("skip_images", []) else video_bg_for(sid, dur)
    if vid:  # your AI video clip (Veo/Gemini etc.) looped smoothly as the background
        html_ = (f'<video id="bk-{sid}" class="clip bk-img" src="{vid}" data-start="0" data-duration="{dur:.2f}" muted playsinline style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover;transform-origin:55% 45%;{filt}" data-layout-ignore></video>'
                 '<div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(2,6,18,.55),rgba(2,6,18,.30) 40%,rgba(2,6,18,.80))" data-layout-ignore></div>')
        js = f'tl.fromTo(S(".bk-img"), {{scale:1.0}}, {{scale:1.08, duration:{dur:.2f}, ease:"none"}}, 0);\n'
    elif img:
        html_ = (f'<img class="bk-img" src="{img}" style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover;transform-origin:55% 45%;{filt}" data-layout-ignore/>'
                 '<div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(2,6,18,.55),rgba(2,6,18,.35) 40%,rgba(2,6,18,.80))" data-layout-ignore></div>')
        # a different camera move per scene so stills feel like footage: push-in / pull-out / pan right / pan left
        idx = next((i for i, x in enumerate(EP["scenes"]) if x["id"] == sid), 0)
        moves = [({"scale": 1.0, "x": 0, "y": 0}, {"scale": 1.16, "x": -20, "y": -10}),
                 ({"scale": 1.20, "x": 0, "y": -10}, {"scale": 1.04, "x": 0, "y": 0}),
                 ({"scale": 1.14, "x": -70, "y": 0}, {"scale": 1.18, "x": 70, "y": -8}),
                 ({"scale": 1.14, "x": 70, "y": -8}, {"scale": 1.18, "x": -70, "y": 0})]
        a_, b_ = moves[idx % 4]
        js = (f'tl.fromTo(S(".bk-img"), {{scale:{a_["scale"]}, x:{a_["x"]}, y:{a_["y"]}}}, '
              f'{{scale:{b_["scale"]}, x:{b_["x"]}, y:{b_["y"]}, duration:{dur:.2f}, ease:"sine.inOut"}}, 0);\n')
    else:
        html_ = (f'<div class="bk-glow" style="position:absolute;left:460px;top:40px;width:1000px;height:1000px;border-radius:50%;background:radial-gradient(circle,{glow}40,transparent 65%)" data-layout-ignore></div>'
                 f'<div class="bk-beam" style="position:absolute;left:-400px;top:-200px;width:500px;height:1600px;transform:rotate(18deg);background:linear-gradient(90deg,transparent,rgba(255,255,255,.06),transparent)" data-layout-ignore></div>'
                 + bv.stars_html(abs(hash(sid)) % 997, 60, "bk-st")
                 + '<div style="position:absolute;inset:0;background:radial-gradient(ellipse at center,transparent 45%,rgba(2,6,18,.85) 100%)" data-layout-ignore></div>')
        js = (f'tl.fromTo(S(".bk-glow"), {{scale:.85, opacity:.6}}, {{scale:1.15, opacity:1, duration:{dur:.2f}, ease:"sine.inOut"}}, 0);\n'
              f'tl.fromTo(S(".bk-beam"), {{x:0}}, {{x:2600, duration:{max(dur, 6):.2f}, ease:"none"}}, 0);\n'
              f'tl.fromTo(S(".bk-st0, .bk-st1, .bk-st2, .bk-st3"), {{y:0, opacity:.3}}, {{y:-60, opacity:.9, duration:{dur:.2f}, ease:"none"}}, 0);\n')
    return html_, js

def label_html(text):
    return f'<div class="tag lb" style="position:absolute;left:120px;top:110px;font-size:30px">{E(text)}</div>'

def tail_block(sc, words, dur, after, y=760):
    html_, js = "", ""
    keys = [k for k, _ in sc.get("tail", [])]
    ts = beat_times(words, keys, dur) if keys else []
    for i, ((k, txt), t) in enumerate(zip(sc.get("tail", []), ts)):
        t = max(t, after)
        html_ += f'<div class="tl{i}" style="position:absolute;left:0;right:0;top:{y}px;text-align:center"><span class="disp" style="font-size:56px;color:#F5B841;padding:10px 34px;border-radius:14px;background:rgba(2,6,18,.6)">{E(txt)}</span></div>'
        js += f'tl.fromTo(S(".tl{i}"), {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.5, ease:"power3.out"}}, {t - 0.1:.2f});\n'
        if i + 1 < len(ts):
            js += f'tl.to(S(".tl{i}"), {{opacity:0, duration:.3}}, {max(ts[i+1] - 0.35, t + 0.4):.2f});\n'
    return html_, js

# ---------------------------------------------------------------- scene types
def t_statement(sid, dur, words, sc):
    bg, bgjs = backdrop(sid, dur)
    keys = [b[0] for b in sc["beats"]]
    ts = beat_times(words, keys, dur)
    left = sc.get("layout") == "left"
    html_, js = bg, bgjs
    if sc.get("opener"):  # hook title on screen from frame 0 until the first beat (no empty opening)
        o_end = max(ts[0] - 0.35, 1.2)
        cam = sid in FACE and sid not in AVATAR   # real camera face full screen?
        osz = .62 if cam else 1
        html_ += (f'<div class="op" style="position:absolute;left:100px;right:100px;top:{540 if cam else 300}px;text-align:center">'
                  + "".join(f'<div class="op{j}" style="font-family:Oswald,sans-serif;font-weight:700;text-transform:uppercase;'
                            f'font-size:{int(SIZE[sz] * osz)}px;line-height:1.1;color:{COL[c]};text-shadow:0 8px 40px rgba(0,0,0,.7)">{E(tx)}</div>'
                            for j, (tx, c, sz) in enumerate(sc["opener"]))
                  + '</div>')
        js += 'tl.fromTo(S(".op"), {scale:1.12}, {scale:1, duration:.5, ease:"power3.out"}, 0);\n'
        js += f'tl.to(S(".op"), {{scale:1.05, duration:{max(o_end - 0.5, 0.3):.2f}, ease:"none"}}, .5);\n'
        for j in range(1, len(sc["opener"])):
            js += f'tl.fromTo(S(".op{j}"), {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.5, ease:"power3.out"}}, {0.6 + 0.9 * j:.2f});\n'
        js += f'tl.to(S(".op"), {{opacity:0, y:-30, duration:.3, ease:"power2.in"}}, {o_end:.2f});\n'
    for i, ((k, txt, col, size), t) in enumerate(zip(sc["beats"], ts)):
        fs = SIZE[size] if not left else int(SIZE[size] * 0.72)
        if sid in FACE and sid not in AVATAR:
            fs = max(int(SIZE[size] * .6), 32)
            pos = f"left:100px;right:100px;top:{760 - fs}px;text-align:center"
        else:
            pos = (f"left:120px;right:520px;top:{560 if size != 'big' else 500}px;text-align:left" if left
                   else f"left:100px;right:{440 if sid in AVATAR else 100}px;top:{430 - (fs - 92) // 2}px;text-align:center")
        fam = "Inter,sans-serif;font-weight:600" if size == "small" else "Oswald,sans-serif;font-weight:700;text-transform:uppercase"
        html_ += f'<div class="bt bt{i}" style="position:absolute;{pos};font-family:{fam};font-size:{fs}px;line-height:1.05;color:{COL[col]};text-shadow:0 8px 40px rgba(0,0,0,.6)">' + (
            f'<span style="background:rgba(2,6,18,.80);padding:10px 26px;border-radius:12px;color:#F4F7FC">{E(txt)}</span>' if size == "small" else E(txt)) + '</div>'
        js += f'tl.fromTo(S(".bt{i}"), {{opacity:0, y:50, scale:.94}}, {{opacity:1, y:0, scale:1, duration:.55, ease:"power3.out"}}, {t - 0.12:.2f});\n'
        end = ts[i + 1] - 0.3 if i + 1 < len(ts) else dur - 0.6
        if i + 1 < len(ts):
            js += f'tl.to(S(".bt{i}"), {{opacity:0, y:-30, duration:.3, ease:"power2.in"}}, {max(end, t + 0.5):.2f});\n'
        else:
            js += f'tl.to(S(".bt{i}"), {{scale:1.04, duration:{max(end - t, 0.5):.2f}, ease:"none"}}, {t + 0.45:.2f});\n'
    return scene(sid, dur, html_, "", js, fade_in=EP["scenes"][0]["id"] != sid)

def t_stat(sid, dur, words, sc):
    bg, js = backdrop(sid, dur)
    ts = beat_times(words, [s[0] for s in sc["stats"]], dur)
    cards = ""
    for i, ((k, v, pre, suf, lab, col), t) in enumerate(zip(sc["stats"], ts)):
        cards += f'<div class="panel st{i}" style="flex:1;padding:40px 30px;text-align:center"><div class="disp sv{i}" style="font-size:88px;line-height:1;white-space:nowrap;color:{COL[col]}">{pre}{v}{suf}</div><div style="font-size:32px;margin-top:16px;font-weight:600">{E(lab)}</div></div>'
        js += f'tl.fromTo(S(".st{i}"), {{opacity:0, y:60}}, {{opacity:1, y:0, duration:.6, ease:"power3.out"}}, {t - 0.15:.2f});\n'
        js += count_up(f".sv{i}", v, t - 0.1, 1.0, len(str(v).split(".")[1]) if isinstance(v, float) else 0, pre, suf)
    html_ = bg + f'<div class="h2 sh" style="position:absolute;left:0;right:0;top:170px;text-align:center;font-size:84px">{E(sc.get("heading", "SEBI KA DATA"))}</div>' \
        f'<div style="position:absolute;left:110px;right:110px;top:330px;display:flex;gap:28px">{cards}</div>' \
        f'<div class="muted src" style="position:absolute;left:0;right:0;top:720px;text-align:center;font-size:28px">{E(sc["source"])}</div>'
    js += rise(".sh", .3, 30) + rise(".src", ts[0] + 0.6, 10)
    return scene(sid, dur, html_, "", js)

def t_spiral(sid, dur, words, sc):
    bg, js = backdrop(sid, dur)
    steps = sc["steps"] + ([sc["total"]] if sc.get("total") else [])
    ts = beat_times(words, [s[0] for s in steps], dur)
    mx = max(s[2] for s in steps)
    pre = sc.get("prefix", "−₹")
    bars = ""
    for i, (st, t) in enumerate(zip(steps, ts)):
        k, lab, v = st[:3]
        last = sc.get("total") and i == len(steps) - 1
        h = 70 + 430 * v / mx
        x = 330 + i * 330 + (165 if not sc.get("total") else 0)
        col = st[3] if len(st) > 3 else ("#FF2E2E" if last else "#FF6B6B")
        bars += (f'<div class="sb{i}" style="position:absolute;left:{x}px;top:{760 - h:.0f}px;width:200px;height:{h:.0f}px;border-radius:16px 16px 4px 4px;background:linear-gradient(180deg,{col},{col}59);transform-origin:50% 100%;box-shadow:0 0 40px {col}{"99" if last else "40"}"></div>'
                 f'<div class="sl{i}" style="position:absolute;left:{x - 40}px;width:280px;top:{700 - h:.0f}px;text-align:center"><span class="disp" style="font-size:{64 if last else 52}px;color:#fff">{E(pre)}{E(st[4]) if len(st) > 4 else k}</span></div>'
                 f'<div class="sn{i}" style="position:absolute;left:{x - 40}px;width:280px;top:780px;text-align:center;font-size:30px;font-weight:700;color:{col if len(st) > 3 else ("#FF5A5A" if last else "#A3B3CC")}">{E(lab)}</div>')
        js += (f'tl.fromTo(S(".sb{i}"), {{scaleY:0}}, {{scaleY:1, duration:.6, ease:"power3.out"}}, {t - 0.1:.2f});\n'
               + rise(f".sl{i}", t + 0.3, 20, .4) + rise(f".sn{i}", t, 10, .4))
    tl_html, tl_js = tail_block(sc, words, dur, ts[-1] + 1.0, y=430)
    html_ = bg + label_html(sc["label"]) + bars + tl_html
    js += rise(".lb", .2, 15) + f'tl.to(S("{", ".join(f".s{p}{i}" for i in range(len(steps)) for p in "bln")}"), {{opacity:.18, duration:.4}}, {(beat_times(words, [sc["tail"][0][0]], dur)[0] if sc.get("tail") else dur) - 0.4:.2f});\n' + tl_js
    return scene(sid, dur, html_, "", js)

def t_math(sid, dur, words, sc):
    bg, js = backdrop(sid, dur)
    ts = beat_times(words, [r[0] for r in sc["rows"]], dur)
    for i in range(1, len(ts)):  # unkeyed row follows the previous one
        if not sc["rows"][i][0]:
            ts[i] = ts[i - 1] + 1.6
    c1, c2 = sc.get("cols", ["ACCOUNT GIRA", "WAPAS AANE KE LIYE CHAHIYE"])
    lw = sc.get("left_w", 300)
    rows = f'<div class="mh" style="position:absolute;left:180px;right:180px;top:230px;display:flex;font-size:30px;font-weight:700;color:#A3B3CC"><div style="width:{lw}px">{E(c1)}</div><div>{E(c2)}</div></div>'
    for i, (row, t) in enumerate(zip(sc["rows"], ts)):
        y = 300 + i * 115
        if len(row) == 5:   # generic row: [key, left text, bar % (0-100), right text, colour]
            k, ltxt, pct, rtxt, col = row
            lhtml = f'<div class="disp" style="width:{lw}px;font-size:46px;color:#F4F7FC">{E(ltxt)}</div>'
            bar_w, grad, rcol = pct * 7.0, f"linear-gradient(90deg,{COL.get(col, col)},{COL.get(col, col)}80)", COL.get(col, col)
        else:               # EP01 style: loss % -> recovery %
            k, loss, rec = row
            lhtml = f'<div class="disp" style="width:{lw}px;font-size:64px;color:#FF5A5A">−{loss}%</div>'
            bar_w, grad, rcol, rtxt = rec * 3.6, "linear-gradient(90deg,#2EDB7A,#F5B841)", "#F5B841", f"+{rec}%"
        rows += (f'<div class="mr{i}" style="position:absolute;left:180px;right:180px;top:{y}px;height:90px;display:flex;align-items:center">'
                 + lhtml +
                 f'<div class="mb{i}" style="width:{bar_w:.0f}px;height:56px;border-radius:10px;background:{grad};transform-origin:0 50%"></div>'
                 f'<div class="disp" style="margin-left:24px;font-size:60px;color:{rcol}">{E(rtxt)}</div></div>')
        js += rise(f".mr{i}", t - 0.15, 20, .4) + f'tl.fromTo(S(".mb{i}"), {{scaleX:0}}, {{scaleX:1, duration:.8, ease:"power3.out"}}, {t + 0.1:.2f});\n'
    tl_html, tl_js = tail_block(sc, words, dur, ts[-1] + 1.0, y=800)
    html_ = bg + label_html(sc["label"]) + rows + tl_html
    js += rise(".lb", .2, 15) + rise(".mh", .5, 10) + tl_js
    return scene(sid, dur, html_, "", js)

def t_compare(sid, dur, words, sc):
    bg, js = backdrop(sid, dur)
    keys = [sc["big"][0], sc["left"][0], sc["right"][0]]
    tb, tlft, trt = beat_times(words, keys, dur)
    side = lambda cls, d, x: (f'<div class="panel {cls}" style="position:absolute;left:{x}px;top:420px;width:760px;height:330px;padding:44px;border-color:{d[3]};box-shadow:0 0 60px {d[3]}40">'
                              f'<div class="disp" style="font-size:96px;color:{d[3]}">{E(d[1])}</div><div style="font-size:40px;font-weight:700;margin-top:18px;line-height:1.3">{E(d[2])}</div></div>')
    tl_html, tl_js = tail_block(sc, words, dur, trt + 1.0, y=800)
    html_ = (bg + label_html(sc["label"])
             + f'<div class="cb" style="position:absolute;left:0;right:0;top:200px;text-align:center"><span class="disp" style="font-size:84px;color:#fff">{E(sc["big"][1])}</span></div>'
             + side("cl", sc["left"], 160) + side("cr", sc["right"], 1000)
             + '<div class="cvs disp" style="position:absolute;left:0;right:0;top:540px;text-align:center;font-size:60px;color:#A3B3CC">VS</div>' + tl_html)
    js += (rise(".lb", .2, 15) + f'tl.fromTo(S(".cb"), {{opacity:0, scale:1.3}}, {{opacity:1, scale:1, duration:.6, ease:"power3.out"}}, {tb - 0.1:.2f});\n'
           + f'tl.fromTo(S(".cl"), {{opacity:0, x:-80}}, {{opacity:1, x:0, duration:.6, ease:"power3.out"}}, {tlft - 0.1:.2f});\n'
           + f'tl.fromTo(S(".cr"), {{opacity:0, x:80}}, {{opacity:1, x:0, duration:.6, ease:"power3.out"}}, {trt - 0.1:.2f});\n'
           + rise(".cvs", trt + 0.2, 10) + tl_js)
    return scene(sid, dur, html_, "", js)

def t_chart(sid, dur, words, sc):
    bg, js = backdrop(sid, dur)
    k = sc["keys"]
    order = ["break", "telegram", "buy", "fall", "trap", "wait"]
    T = dict(zip(order, beat_times(words, [k[o] for o in order], dur)))
    # 5-min candles: drift under previous-day high, breakout, trap, flush, base
    seq = [(0, 6), (6, 4), (10, -3), (7, 5), (12, 3), (15, -4), (11, 6), (17, 2), (19, -2), (17, 4),
           (21, 34), (55, 6),                               # breakout candle + follow-through
           (61, -18), (43, -26), (17, -22), (-5, -14),      # trap + flush
           (-19, 4), (-15, -3), (-18, 5), (-13, 7)]         # base -> confirmation
    W0, X0, Ybase, scale, cw = 1500, 230, 640, 5.0, 64
    pdh = 22
    svg = f'<line class="pdh" x1="{X0-20}" x2="{X0+len(seq)*cw}" y1="{Ybase - pdh*scale:.0f}" y2="{Ybase - pdh*scale:.0f}" stroke="#F5B841" stroke-width="3" stroke-dasharray="12 10"/>'
    for i, (o, ch) in enumerate(seq):
        c = o + ch
        x = X0 + i * cw
        hi, lo = max(o, c) + 3, min(o, c) - 3
        col = "#2EDB7A" if ch >= 0 else "#FF5A5A"
        svg += (f'<g class="cd cd{i}"><line x1="{x+cw/2:.0f}" x2="{x+cw/2:.0f}" y1="{Ybase-hi*scale:.0f}" y2="{Ybase-lo*scale:.0f}" stroke="{col}" stroke-width="4"/>'
                f'<rect x="{x+10}" y="{Ybase-max(o,c)*scale:.0f}" width="{cw-20}" height="{max(abs(ch)*scale,4):.0f}" rx="4" fill="{col}"/></g>')
    stops = "".join(f'<text class="sx" x="{X0 + (12 + j) * cw + 20}" y="{Ybase - (pdh - 6) * scale + j * 18:.0f}" fill="#FF5A5A" font-size="40" font-weight="800">✕</text>' for j in range(3))
    html_ = (bg + label_html("NIFTY · 5-MIN · REAL MARKET MOMENT")
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{svg}{stops}</svg>'
             + f'<div class="pdl mono amber" style="position:absolute;left:{X0}px;top:{Ybase - pdh*scale - 56:.0f}px;font-size:30px">PREVIOUS DAY HIGH</div>'
             + f'<div class="tg" style="position:absolute;left:1230px;top:180px;width:520px;padding:22px 28px;border-radius:20px;background:#17212B;border:1px solid #2AABEE;box-shadow:0 20px 60px rgba(0,0,0,.5)"><div style="font-size:28px;color:#2AABEE;font-weight:700">Telegram · Tips Group</div><div class="disp" style="font-size:54px;color:#fff;margin-top:6px">BREAKOUT! BUY NOW!</div></div>'
             + f'<div class="rb disp" style="position:absolute;left:{X0 + 11*cw - 60}px;top:200px;font-size:44px;color:#2EDB7A">RETAIL BUYS ↑↑↑</div>'
             + '<div class="trap disp" style="position:absolute;left:560px;top:330px;font-size:120px;color:#FF2E2E;border:8px solid #FF2E2E;padding:6px 40px;border-radius:18px;transform:rotate(-8deg)">LIQUIDITY TRAP</div>'
             + '<div class="wt" style="position:absolute;left:0;right:0;top:800px;text-align:center"><span class="disp" style="font-size:58px;color:#2EDB7A;padding:10px 34px;border-radius:14px;background:rgba(2,6,18,.65)">✓ JO RUKA, WOH BACHA — CONFIRMATION KA WAIT</span></div>')
    js += rise(".lb", .2, 15) + 'tl.fromTo(S(".pdh"), {opacity:0}, {opacity:1, duration:.6}, .4);\n' + rise(".pdl", .6, 10)
    pre_end = T["break"] - 0.2
    for i in range(10):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0}}, {{opacity:1, duration:.2}}, {0.6 + (pre_end - 0.6) * i / 10:.2f});\n'
    js += f'tl.fromTo(S(".cd10"), {{opacity:0, scaleY:0, transformOrigin:"50% 100%"}}, {{opacity:1, scaleY:1, duration:.5, ease:"power3.out"}}, {T["break"]:.2f});\n'
    js += f'tl.fromTo(S(".cd11"), {{opacity:0}}, {{opacity:1, duration:.3}}, {T["break"] + 0.8:.2f});\n'
    js += f'tl.fromTo(S(".tg"), {{opacity:0, y:-40, scale:.9}}, {{opacity:1, y:0, scale:1, duration:.5, ease:"back.out(2)"}}, {T["telegram"] - 0.1:.2f});\n'
    js += rise(".rb", T["buy"] - 0.1, 30)
    for j, i in enumerate(range(12, 16)):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0, y:-30}}, {{opacity:1, y:0, duration:.35, ease:"power2.out"}}, {T["fall"] + j * 0.45:.2f});\n'
    js += f'tl.fromTo(S(".sx"), {{opacity:0, scale:2}}, {{opacity:1, scale:1, duration:.3, stagger:.15}}, {T["fall"] + 1.4:.2f});\n'
    js += f'tl.to(S(".tg, .rb"), {{opacity:.25, duration:.4}}, {T["fall"] + 0.6:.2f});\n'
    js += f'tl.fromTo(S(".trap"), {{opacity:0, scale:2.4}}, {{opacity:1, scale:1, duration:.35, ease:"power4.out"}}, {T["trap"] - 0.1:.2f});\n'
    js += f'tl.to(S(".trap"), {{opacity:.15, duration:.5}}, {T["wait"] - 1.0:.2f});\n'
    for j, i in enumerate(range(16, 20)):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0}}, {{opacity:1, duration:.3}}, {T["trap"] + 1.6 + j * 0.5:.2f});\n'
    js += rise(".wt", T["wait"] - 0.2, 30)
    return scene(sid, dur, html_, "", js)

def t_fearchart(sid, dur, words, sc):
    """Real market moment for FEAR: support entry -> scary dip (SL not hit) -> panic exit by the big-size trader
    -> rally to target; the small-size trader who followed the plan wins."""
    bg, js = backdrop(sid, dur)
    k = sc["keys"]
    order = ["entry", "dip", "panic", "rally", "target", "plan"]
    T = dict(zip(order, beat_times(words, [k[o] for o in order], dur)))
    seq = [(-10, 4), (-6, 5), (-1, 3), (2, -4), (-2, -5), (-7, 3), (-4, -3), (-7, 2), (-5, 4), (-1, 1),
           (0, 6),                                         # entry candle (support bounce)
           (6, -5), (1, -8), (-7, -2),                     # scary dip
           (-9, 10), (1, 9), (10, 8), (18, 9), (27, 6), (33, 7)]   # rally to target
    X0, Ybase, scale, cw = 230, 640, 6.5, 58
    ENTRY, SL, TGT = 5, -13, 39
    Y = lambda p: Ybase - p * scale
    svg = ""
    for name, lvl, col, dash in (("ln-e", ENTRY, "#2DD4BF", "12 10"), ("ln-s", SL, "#FF5A5A", "6 8"), ("ln-t", TGT, "#2EDB7A", "12 10")):
        svg += f'<line class="{name}" x1="{X0 - 20}" x2="{X0 + len(seq) * cw + 10}" y1="{Y(lvl):.0f}" y2="{Y(lvl):.0f}" stroke="{col}" stroke-width="3" stroke-dasharray="{dash}"/>'
    for i, (o, ch) in enumerate(seq):
        c = o + ch
        x = X0 + i * cw
        hi, lo = max(o, c) + 2, (min(o, c) - 2 if i != 13 else -11)
        col = "#2EDB7A" if ch >= 0 else "#FF5A5A"
        svg += (f'<g class="cd cd{i}"><line x1="{x + cw / 2:.0f}" x2="{x + cw / 2:.0f}" y1="{Y(hi):.0f}" y2="{Y(lo):.0f}" stroke="{col}" stroke-width="4"/>'
                f'<rect x="{x + 9}" y="{Y(max(o, c)):.0f}" width="{cw - 18}" height="{max(abs(ch) * scale, 4):.0f}" rx="4" fill="{col}"/></g>')
    ex_x, ex_y = X0 + 13 * cw + cw / 2, Y(-8)
    svg += (f'<g class="px"><circle cx="{ex_x:.0f}" cy="{ex_y:.0f}" r="26" fill="none" stroke="#FF2E2E" stroke-width="5"/>'
            f'<text x="{ex_x - 15:.0f}" y="{ex_y + 14:.0f}" fill="#FF2E2E" font-size="40" font-weight="900">✕</text></g>')
    tag = lambda cls, lvl, txt, col: (f'<div class="{cls} mono" style="position:absolute;left:{X0 + len(seq) * cw + 24}px;top:{Y(lvl) - 22:.0f}px;'
                                      f'font-size:30px;font-weight:700;color:{col}">{txt}</div>')
    html_ = (bg + label_html(sc.get("label", "NIFTY · 5-MIN · REAL MARKET MOMENT"))
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{svg}</svg>'
             + tag("tg-t", TGT, "TARGET (2R)", "#2EDB7A") + tag("tg-e", ENTRY, "ENTRY", "#2DD4BF") + tag("tg-s", SL, "STOP LOSS", "#FF5A5A")
             + f'<div class="by disp" style="position:absolute;left:{X0 + 10 * cw - 40}px;top:{Y(-6):.0f}px;font-size:40px;color:#2DD4BF">BUY ▲</div>'
             + '<div class="hr" style="position:absolute;left:1240px;top:150px;width:560px;padding:22px 28px;border-radius:20px;background:rgba(40,6,10,.88);border:2px solid #FF2E2E;box-shadow:0 20px 60px rgba(0,0,0,.5)">'
               '<div class="disp" style="font-size:52px;color:#FF5A5A">❤ 140 BPM</div>'
               '<div style="font-size:32px;font-weight:700;margin-top:8px">BADA SIZE: DAR SE EXIT → −0.6R</div></div>'
             + f'<div class="nh disp" style="position:absolute;left:{X0 + 15 * cw}px;top:{Y(SL) + 14:.0f}px;font-size:40px;color:#F5B841">SL HIT HI NAHI HUA!</div>'
             + '<div class="th disp" style="position:absolute;left:1020px;top:205px;font-size:84px;color:#2EDB7A;border:7px solid #2EDB7A;padding:2px 30px;border-radius:16px;transform:rotate(-6deg)">TARGET HIT</div>'
             + '<div class="pl" style="position:absolute;left:0;right:0;top:820px;text-align:center"><span class="disp" style="font-size:54px;color:#2EDB7A;padding:10px 34px;border-radius:14px;background:rgba(2,6,18,.7)">✓ CHHOTA SIZE, PLAN FOLLOW → +2R</span></div>')
    js += rise(".lb", .2, 15)
    for i in range(10):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0}}, {{opacity:1, duration:.2}}, {0.5 + (T["entry"] - 0.8) * i / 10:.2f});\n'
    js += f'tl.fromTo(S(".cd10"), {{opacity:0, scaleY:0, transformOrigin:"50% 100%"}}, {{opacity:1, scaleY:1, duration:.4}}, {T["entry"] - 0.2:.2f});\n'
    for cls in (".ln-e", ".ln-s", ".ln-t", ".tg-e", ".tg-s", ".tg-t"):
        js += f'tl.fromTo(S("{cls}"), {{opacity:0}}, {{opacity:1, duration:.5}}, {T["entry"] + 0.2:.2f});\n'
    js += rise(".by", T["entry"], 20, .4)
    for j, i in enumerate((11, 12, 13)):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0, y:-30}}, {{opacity:1, y:0, duration:.35, ease:"power2.out"}}, {T["dip"] + j * 0.5:.2f});\n'
    js += f'tl.fromTo(S(".hr"), {{opacity:0, scale:.85}}, {{opacity:1, scale:1, duration:.4, ease:"back.out(2)"}}, {T["panic"] - 0.2:.2f});\n'
    js += f'tl.to(S(".hr"), {{scale:1.04, duration:.25, yoyo:true, repeat:5, ease:"sine.inOut"}}, {T["panic"] + 0.3:.2f});\n'
    js += f'tl.fromTo(S(".px"), {{opacity:0, scale:2, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.3}}, {T["panic"]:.2f});\n'
    for j, i in enumerate(range(14, 20)):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.3, ease:"power2.out"}}, {T["rally"] + j * 0.4:.2f});\n'
    js += rise(".nh", T["rally"] + 0.8, 15)
    js += f'tl.to(S(".hr"), {{opacity:0, duration:.4}}, {T["rally"] + 0.5:.2f});\n'
    js += f'tl.fromTo(S(".th"), {{opacity:0, scale:2.2}}, {{opacity:1, scale:1, duration:.35, ease:"power4.out"}}, {T["target"] - 0.1:.2f});\n'
    js += rise(".pl", T["plan"] - 0.2, 30)
    return scene(sid, dur, html_, "", js)

def t_overtrade(sid, dur, words, sc):
    """Real market moment for OVERTRADING: choppy lunch range, 14 B/S trades pile up with a trade counter and a
    falling P&L, loss limit hit, then the real trend move comes when the overtrader is already out."""
    bg, js = backdrop(sid, dur)
    k = sc["keys"]
    order = ["range", "trades", "pnl", "trend", "missed", "wait"]
    T = dict(zip(order, beat_times(words, [k[o] for o in order], dur)))
    rnd = random.Random(7)
    seq, o = [], 0.0
    for i in range(20):                                  # chop inside a tight band
        c = max(-9.0, min(9.0, o + rnd.choice([-1, 1]) * rnd.uniform(3, 8)))
        seq.append((o, c - o)); o = c
    for i in range(10):                                  # the real trend after 2:30
        seq.append((o, rnd.uniform(2, 4))); o += seq[-1][1]
    X0, Ybase, scale, cw = 210, 660, 12.0, 40
    Y = lambda p: Ybase - p * scale
    n_chop = 20
    svg = (f'<rect class="rg" x="{X0 - 10}" y="{Y(11):.0f}" width="{n_chop * cw + 20}" height="{22 * scale:.0f}" rx="10" '
           'fill="rgba(245,184,65,.10)" stroke="#F5B841" stroke-width="2" stroke-dasharray="10 8"/>')
    for i, (o_, ch) in enumerate(seq):
        c = o_ + ch
        x = X0 + i * cw
        hi, lo = max(o_, c) + 1.5, min(o_, c) - 1.5
        col = "#2EDB7A" if ch >= 0 else "#FF5A5A"
        svg += (f'<g class="cd cd{i}"><line x1="{x + cw / 2:.0f}" x2="{x + cw / 2:.0f}" y1="{Y(hi):.0f}" y2="{Y(lo):.0f}" stroke="{col}" stroke-width="3"/>'
                f'<rect x="{x + 7}" y="{Y(max(o_, c)):.0f}" width="{cw - 14}" height="{max(abs(ch) * scale, 3):.0f}" rx="3" fill="{col}"/></g>')
    marks = ""
    tr = list(range(2, 16))                               # 14 trades on the chop
    for j, i in enumerate(tr):
        o_, ch = seq[i]
        buy = j % 2 == 0
        y = Y(max(o_, o_ + ch)) - 34 if buy else Y(min(o_, o_ + ch)) + 34
        marks += (f'<g class="mk mk{j}"><circle cx="{X0 + i * cw + cw / 2:.0f}" cy="{y:.0f}" r="15" fill="{"#2DD4BF" if buy else "#FF7A45"}"/>'
                  f'<text x="{X0 + i * cw + cw / 2 - 8:.0f}" y="{y + 7:.0f}" fill="#06121C" font-size="22" font-weight="900">{"B" if buy else "S"}</text></g>')
    html_ = (bg + label_html(sc.get("label", "NIFTY · 5-MIN · RANGE DAY"))
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{svg}{marks}</svg>'
             + f'<div class="rgl mono amber" style="position:absolute;left:{X0}px;top:{Y(11) - 48:.0f}px;font-size:30px">11:00 – 2:00 · SIDEWAYS RANGE</div>'
             + '<div class="ctr" style="position:absolute;left:240px;top:160px;width:520px;padding:22px 28px;border-radius:20px;background:rgba(8,14,30,.9);border:2px solid #FF7A45;box-shadow:0 20px 60px rgba(0,0,0,.5)">'
               '<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:30px;font-weight:700;color:#A3B3CC">TRADES</span>'
               '<span class="disp tcnt" style="font-size:64px;color:#FF7A45">0</span></div>'
               '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-top:6px"><span style="font-size:30px;font-weight:700;color:#A3B3CC">P&amp;L</span>'
               '<span class="disp pnl" style="font-size:58px;color:#FF5A5A">₹0</span></div></div>'
             + '<div class="lim disp" style="position:absolute;left:820px;top:200px;font-size:46px;color:#FF2E2E;border:6px solid #FF2E2E;padding:4px 24px;border-radius:14px;transform:rotate(-5deg)">LOSS LIMIT KHATAM</div>'
             + f'<div class="am disp" style="position:absolute;left:{X0 + 17 * cw}px;top:{Y(26):.0f}px;font-size:44px;color:#2EDB7A">ASLI MOVE ↑</div>'
             + '<div class="wt" style="position:absolute;left:0;right:0;top:830px;text-align:center"><span class="disp" style="font-size:52px;color:#2EDB7A;padding:10px 34px;border-radius:14px;background:rgba(2,6,18,.7)">✓ 2 TRADE + WAIT = ASLI MOVE</span></div>')
    js += rise(".lb", .2, 15)
    for i in range(n_chop):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0}}, {{opacity:1, duration:.2}}, {0.5 + (T["range"] + 1.5) * i / n_chop:.2f});\n'
    js += f'tl.fromTo(S(".rg, .rgl"), {{opacity:0}}, {{opacity:1, duration:.5}}, {T["range"]:.2f});\n'
    span = max(T["pnl"] - T["trades"], 4.0)
    for j in range(len(tr)):
        js += f'tl.fromTo(S(".mk{j}"), {{opacity:0, scale:2, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.2}}, {T["trades"] + span * j / len(tr):.2f});\n'
    js += f'tl.fromTo(S(".ctr"), {{opacity:0, y:-30}}, {{opacity:1, y:0, duration:.4}}, {T["trades"] - 0.3:.2f});\n'
    js += count_up(".tcnt", len(tr), T["trades"], span, 0, "", "")
    js += count_up(".pnl", sc.get("loss", 4200), T["trades"] + 0.5, span + 1.0, 0, "−₹", "")
    js += f'tl.fromTo(S(".lim"), {{opacity:0, scale:2.2}}, {{opacity:1, scale:1, duration:.35, ease:"power4.out"}}, {T["missed"] - 0.1:.2f});\n'
    for j, i in enumerate(range(n_chop, len(seq))):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.3, ease:"power2.out"}}, {T["trend"] + j * 0.35:.2f});\n'
    js += rise(".am", T["trend"] + 2.0, 20)
    js += f'tl.to(S(".mk, .rg"), {{opacity:.25, duration:.5}}, {T["trend"]:.2f});\n'
    js += rise(".wt", T["wait"] - 0.2, 30)
    return scene(sid, dur, html_, "", js)

def t_equity(sid, dur, words, sc):
    """Real market moment for RECOVERY: equity curve drops −30% in one day, then two paths:
    revenge trader (red) digs deeper, protocol trader (green) pauses and climbs back with a size ladder."""
    bg, js = backdrop(sid, dur)
    k = sc["keys"]
    order = ["drop", "revenge", "pause", "ladder", "rise", "end"]
    T = dict(zip(order, beat_times(words, [k[o] for o in order], dur)))
    X0, X1, Y0, Y1, D = 220, 1460, 300, 750, 40           # plot box, days on x axis
    lo, hi = 30.0, 105.0
    X = lambda d_: X0 + (X1 - X0) * d_ / D
    Y = lambda v: Y0 + (hi - v) / (hi - lo) * (Y1 - Y0)
    path = lambda pts: "M" + " L".join(f"{X(d_):.0f},{Y(v):.0f}" for d_, v in pts)
    base = [(0, 100), (1, 101), (2, 99.5), (3, 101.5), (4, 100.5), (5, 70)]
    red = [(5, 70), (6, 78), (7, 66), (8, 72), (9, 58), (10, 61), (11, 49), (13, 52), (15, 41), (18, 44), (22, 36), (26, 38), (30, 33)]
    green = [(5, 70), (8, 70), (10, 70.5), (12, 70), (14, 71.5), (16, 71), (18, 72.5), (20, 72), (22, 73.5), (24, 74.5),
             (26, 74), (28, 76), (30, 77), (33, 79.5), (36, 82), (40, 85)]
    grid = "".join(f'<line x1="{X0}" x2="{X1}" y1="{Y(v):.0f}" y2="{Y(v):.0f}" stroke="rgba(255,255,255,.08)" stroke-width="2"/>'
                   f'<text x="{X0 - 16}" y="{Y(v) + 9:.0f}" fill="#7F8CA6" font-size="26" text-anchor="end">{v}</text>' for v in (40, 60, 80, 100))
    days = "".join(f'<text x="{X(d_):.0f}" y="{Y1 + 40}" fill="#7F8CA6" font-size="24" text-anchor="middle">D{d_}</text>' for d_ in (0, 10, 20, 30, 40))
    band = (f'<rect class="pz" x="{X(5):.0f}" y="{Y0}" width="{X(8) - X(5):.0f}" height="{Y1 - Y0}" fill="rgba(245,184,65,.14)"/>'
            f'<text class="pz" x="{X(6.5):.0f}" y="{Y0 + 34}" fill="#F5B841" font-size="26" font-weight="800" text-anchor="middle">PAUSE</text>')
    ladder = "".join(f'<g class="ld ld{i}"><circle cx="{X(d_):.0f}" cy="{Y(v):.0f}" r="9" fill="#2EDB7A"/>'
                     f'<text x="{X(d_):.0f}" y="{Y(v) - 22:.0f}" fill="#2EDB7A" font-size="28" font-weight="800" text-anchor="middle">{lab}</text></g>'
                     for i, (d_, v, lab) in enumerate([(10, 70.5, "25%"), (18, 72.5, "50%"), (26, 74, "75%"), (33, 79.5, "100%")]))
    svg = (grid + days + band
           + f'<path class="pb" d="{path(base)}" pathLength="1" stroke="#F4F7FC" stroke-width="6" fill="none" stroke-linejoin="round" style="stroke-dasharray:1;stroke-dashoffset:1"/>'
           + f'<path class="pr" d="{path(red)}" pathLength="1" stroke="#FF4D4D" stroke-width="6" fill="none" stroke-linejoin="round" style="stroke-dasharray:1;stroke-dashoffset:1"/>'
           + f'<path class="pg" d="{path(green)}" pathLength="1" stroke="#2EDB7A" stroke-width="7" fill="none" stroke-linejoin="round" style="stroke-dasharray:1;stroke-dashoffset:1"/>'
           + ladder)
    html_ = (bg + label_html(sc.get("label", "ACCOUNT EQUITY · 40 DIN"))
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{svg}</svg>'
             + f'<div class="dp disp" style="position:absolute;left:{X0 + 10}px;top:{Y(46):.0f}px;font-size:44px;color:#FF5A5A">−30% · EK DIN</div>'
             + '<div class="cr" style="position:absolute;left:1240px;top:140px;width:540px;padding:18px 26px;border-radius:18px;background:rgba(40,6,10,.9);border:2px solid #FF4D4D">'
               '<div class="disp" style="font-size:40px;color:#FF5A5A;white-space:nowrap">REVENGE: −67% · 30 DIN</div><div style="font-size:28px;font-weight:700;margin-top:4px">Double size, "aaj hi recover"</div></div>'
             + '<div class="cg" style="position:absolute;left:1240px;top:140px;width:540px;padding:18px 26px;border-radius:18px;background:rgba(4,30,18,.92);border:2px solid #2EDB7A">'
               '<div class="disp" style="font-size:40px;color:#2EDB7A;white-space:nowrap">PROTOCOL: +10% · 30 DIN</div><div style="font-size:28px;font-weight:700;margin-top:4px">Pause → chhota size → ladder</div></div>'
             + '<div class="ed" style="position:absolute;left:0;right:0;top:812px;text-align:center"><span class="disp" style="font-size:52px;color:#2EDB7A;padding:10px 34px;border-radius:14px;background:rgba(2,6,18,.7)">✓ DHEERE AAO — PAR WAPAS AAO</span></div>')
    js += rise(".lb", .2, 15)
    js += f'tl.fromTo(S(".pb"), {{strokeDashoffset:1}}, {{strokeDashoffset:0, duration:{max(T["drop"] - 0.6, 1.0):.2f}, ease:"none"}}, 0.5);\n'
    js += rise(".dp", T["drop"] + 0.2, 20)
    js += f'tl.fromTo(S(".pr"), {{strokeDashoffset:1}}, {{strokeDashoffset:0, duration:3.0, ease:"power1.in"}}, {T["revenge"]:.2f});\n'
    js += f'tl.fromTo(S(".cr"), {{opacity:0, y:-20}}, {{opacity:1, y:0, duration:.4}}, {T["revenge"] + 2.4:.2f});\n'
    js += f'tl.to(S(".cr"), {{opacity:0, duration:.3}}, {T["rise"] - 0.4:.2f});\n'
    js += f'tl.to(S(".pr"), {{opacity:.35, duration:.4}}, {T["pause"] - 0.3:.2f});\n'
    js += f'tl.fromTo(S(".pz"), {{opacity:0}}, {{opacity:1, duration:.5}}, {T["pause"]:.2f});\n'
    js += f'tl.fromTo(S(".pg"), {{strokeDashoffset:1}}, {{strokeDashoffset:0.62, duration:1.2, ease:"none"}}, {T["pause"] + 0.2:.2f});\n'
    for i in range(4):
        js += f'tl.fromTo(S(".ld{i}"), {{opacity:0, scale:.5, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.35}}, {T["ladder"] + i * 0.9:.2f});\n'
    js += f'tl.fromTo(S(".pg"), {{strokeDashoffset:0.62}}, {{strokeDashoffset:0, duration:3.0, ease:"none", immediateRender:false}}, {T["rise"]:.2f});\n'
    js += f'tl.fromTo(S(".cg"), {{opacity:0, y:-20}}, {{opacity:1, y:0, duration:.4}}, {T["rise"] + 1.0:.2f});\n'
    js += rise(".ed", T["end"] - 0.2, 30)
    return scene(sid, dur, html_, "", js)

def t_checklist(sid, dur, words, sc):
    """Real market moment for DISCIPLINE: uptrend -> pullback to support. The motivated trader jumps in early
    (FOMO) and a wick takes his stop; the system trader ticks a 4-point checklist, waits for the confirmation
    candle, enters, and price runs to target."""
    bg, js = backdrop(sid, dur)
    k = sc["keys"]
    order = ["trend", "fomo", "wick", "check", "c1", "c2", "c3", "entry", "target", "system"]
    T = dict(zip(order, beat_times(words, [k[o] for o in order], dur)))
    seq = [(0, 5), (5, 4), (9, -3), (6, 7), (13, 5), (18, -2), (16, 8), (24, 6),      # uptrend
           (30, -5), (25, -3), (22, 2),                                              # pullback; FOMO buy on #10
           (24, -6), (18, -4), (14, 1),                                              # wick takes the FOMO stop
           (15, 8),                                                                  # confirmation candle (#14)
           (23, 6), (29, 5), (34, -2), (32, 7), (39, 6), (45, 2)]                    # run to target
    X0, Ybase, scale, cw = 200, 740, 9.0, 52
    Y = lambda p: Ybase - p * scale
    SUP_LO, SUP_HI, TGT, FOMO_SL = 11, 16, 46, 19
    svg = (f'<rect class="sz" x="{X0 - 10}" y="{Y(SUP_HI):.0f}" width="{len(seq) * cw + 20}" height="{(SUP_HI - SUP_LO) * scale:.0f}" '
           'rx="8" fill="rgba(45,212,191,.12)" stroke="#2DD4BF" stroke-width="2" stroke-dasharray="10 8"/>'
           f'<line class="ln-t" x1="{X0 - 10}" x2="{X0 + len(seq) * cw + 10}" y1="{Y(TGT):.0f}" y2="{Y(TGT):.0f}" stroke="#2EDB7A" stroke-width="3" stroke-dasharray="12 10"/>')
    for i, (o, ch) in enumerate(seq):
        c = o + ch
        x = X0 + i * cw
        hi, lo = max(o, c) + 2, (min(o, c) - 2 if i != 11 else 12)
        col = "#2EDB7A" if ch >= 0 else "#FF5A5A"
        svg += (f'<g class="cd cd{i}"><line x1="{x + cw / 2:.0f}" x2="{x + cw / 2:.0f}" y1="{Y(hi):.0f}" y2="{Y(lo):.0f}" stroke="{col}" stroke-width="4"/>'
                f'<rect x="{x + 8}" y="{Y(max(o, c)):.0f}" width="{cw - 16}" height="{max(abs(ch) * scale, 4):.0f}" rx="4" fill="{col}"/></g>')
    fx, fy = X0 + 10 * cw + cw / 2, Y(24)
    svg += (f'<g class="fb"><line x1="{X0 + 9 * cw}" x2="{X0 + 13 * cw}" y1="{Y(FOMO_SL):.0f}" y2="{Y(FOMO_SL):.0f}" stroke="#FF5A5A" stroke-width="3" stroke-dasharray="6 6"/>'
            f'<circle cx="{fx:.0f}" cy="{fy - 40:.0f}" r="18" fill="#FF7A45"/><text x="{fx - 9:.0f}" y="{fy - 32:.0f}" fill="#06121C" font-size="24" font-weight="900">B</text></g>'
            f'<g class="fx"><circle cx="{X0 + 11 * cw + cw / 2:.0f}" cy="{Y(FOMO_SL):.0f}" r="24" fill="none" stroke="#FF2E2E" stroke-width="5"/>'
            f'<text x="{X0 + 11 * cw + cw / 2 - 14:.0f}" y="{Y(FOMO_SL) + 13:.0f}" fill="#FF2E2E" font-size="38" font-weight="900">✕</text></g>')
    ex = X0 + 14 * cw + cw / 2
    svg += (f'<g class="sb"><line x1="{X0 + 14 * cw}" x2="{X0 + 21 * cw}" y1="{Y(SUP_LO - 1):.0f}" y2="{Y(SUP_LO - 1):.0f}" stroke="#FF5A5A" stroke-width="3" stroke-dasharray="6 6"/>'
            f'<circle cx="{ex:.0f}" cy="{Y(23) - 40:.0f}" r="18" fill="#2DD4BF"/><text x="{ex - 9:.0f}" y="{Y(23) - 32:.0f}" fill="#06121C" font-size="24" font-weight="900">B</text></g>')
    items = sc.get("items", ["Trend upar", "Price support pe", "Confirmation candle", "SL + size fix"])
    rows = "".join(f'<div style="display:flex;align-items:center;gap:16px;margin-top:16px">'
                   f'<div class="ck ck{i}" style="position:relative;width:46px;height:46px;border-radius:12px;border:3px solid #4A5878;flex:none">'
                   f'<div class="tk tk{i}" style="position:absolute;inset:-3px;border-radius:12px;background:#2EDB7A;color:#06210F;font-size:32px;font-weight:900;display:flex;align-items:center;justify-content:center">✓</div>'
                   + (f'<div class="wt3" style="position:absolute;inset:-3px;border-radius:12px;background:#F5B841;color:#2A1B00;font-size:28px;font-weight:900;display:flex;align-items:center;justify-content:center">…</div>' if i == 2 else "")
                   + f'</div><div style="font-size:34px;font-weight:700">{E(t)}</div></div>' for i, t in enumerate(items))
    html_ = (bg + label_html(sc.get("label", "NIFTY · 15-MIN · PULLBACK SETUP"))
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{svg}</svg>'
             + f'<div class="szl mono" style="position:absolute;left:{X0 + 16 * cw}px;top:{Y(SUP_LO) + 8:.0f}px;font-size:28px;font-weight:700;color:#2DD4BF">SUPPORT ZONE</div>'
             + f'<div class="tgl mono" style="position:absolute;left:{X0}px;top:{Y(TGT) - 44:.0f}px;font-size:28px;font-weight:700;color:#2EDB7A">TARGET</div>'
             + f'<div class="fl disp" style="position:absolute;left:{X0 + 7 * cw}px;top:{Y(24) - 120:.0f}px;font-size:36px;color:#FF7A45;white-space:nowrap">JOSH ME ENTRY!</div>'
             + f'<div class="fh disp" style="position:absolute;left:{X0 + 12 * cw + 20}px;top:{Y(FOMO_SL) - 70:.0f}px;font-size:36px;color:#FF2E2E;white-space:nowrap">SL HIT</div>'
             + f'<div class="el disp" style="position:absolute;left:{X0 + 15 * cw}px;top:{Y(23) - 10:.0f}px;font-size:36px;color:#2DD4BF;white-space:nowrap">SYSTEM ENTRY ▲</div>'
             + '<div class="pn" style="position:absolute;left:1360px;top:170px;width:470px;padding:24px 28px;border-radius:20px;background:rgba(8,14,30,.92);border:2px solid #2DD4BF;box-shadow:0 20px 60px rgba(0,0,0,.5)">'
               '<div class="mono" style="font-size:28px;font-weight:700;color:#2DD4BF">ENTRY CHECKLIST</div>' + rows
             + '<div class="sc4 disp" style="margin-top:20px;font-size:44px;color:#2EDB7A">4 / 4 ✓ TRADE</div></div>'
             + '<div class="th disp" style="position:absolute;left:860px;top:130px;font-size:72px;color:#2EDB7A;border:7px solid #2EDB7A;padding:2px 26px;border-radius:16px;transform:rotate(-6deg)">TARGET HIT</div>'
             + '<div class="sy" style="position:absolute;left:0;right:0;top:830px;text-align:center"><span class="disp" style="font-size:54px;color:#2EDB7A;padding:10px 34px;border-radius:14px;background:rgba(2,6,18,.75)">✓ MOOD SE NAHI — CHECKLIST SE TRADE</span></div>')
    js += rise(".lb", .2, 15)
    for i in range(8):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0}}, {{opacity:1, duration:.2}}, {0.5 + max(T["trend"] + 0.5, 1.5) * i / 8:.2f});\n'
    js += f'tl.fromTo(S(".sz, .szl"), {{opacity:0}}, {{opacity:1, duration:.5}}, {T["trend"] + 1.0:.2f});\n'
    for j, i in enumerate((8, 9, 10)):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0, y:-20}}, {{opacity:1, y:0, duration:.3}}, {T["trend"] + 1.6 + j * 0.6:.2f});\n'
    js += f'tl.fromTo(S(".fb"), {{opacity:0, scale:1.8, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.3}}, {T["fomo"]:.2f});\n'
    js += rise(".fl", T["fomo"] + 0.1, 20, .4)
    js += f'tl.fromTo(S(".cd11"), {{opacity:0, y:-30}}, {{opacity:1, y:0, duration:.35}}, {T["wick"] - 0.2:.2f});\n'
    js += f'tl.fromTo(S(".fx"), {{opacity:0, scale:2, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.3}}, {T["wick"] + 0.3:.2f});\n'
    js += rise(".fh", T["wick"] + 0.4, 15, .4)
    js += f'tl.to(S(".fb, .fl"), {{opacity:.3, duration:.4}}, {T["check"] - 0.4:.2f});\n'
    for j, i in enumerate((12, 13)):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0}}, {{opacity:1, duration:.3}}, {T["wick"] + 1.2 + j * 0.6:.2f});\n'
    js += f'tl.fromTo(S(".pn"), {{opacity:0, x:60}}, {{opacity:1, x:0, duration:.5, ease:"power3.out"}}, {T["check"] - 0.1:.2f});\n'
    js += 'tl.set(S(".tk0, .tk1, .tk2, .tk3, .wt3, .sc4"), {opacity:0}, 0);\n'
    for i, key in enumerate(("c1", "c2")):
        js += f'tl.fromTo(S(".tk{i}"), {{opacity:0, scale:0}}, {{opacity:1, scale:1, duration:.3, ease:"back.out(3)"}}, {T[key] + 0.2:.2f});\n'
    js += f'tl.fromTo(S(".wt3"), {{opacity:0}}, {{opacity:1, duration:.3}}, {T["c2"] + 1.4:.2f});\n'
    js += f'tl.fromTo(S(".cd14"), {{opacity:0, scaleY:0, transformOrigin:"50% 100%"}}, {{opacity:1, scaleY:1, duration:.45, ease:"power3.out"}}, {T["c3"] - 0.4:.2f});\n'
    js += f'tl.to(S(".wt3"), {{opacity:0, duration:.2}}, {T["c3"] + 0.1:.2f});\n'
    js += f'tl.fromTo(S(".tk2"), {{opacity:0, scale:0}}, {{opacity:1, scale:1, duration:.3, ease:"back.out(3)"}}, {T["c3"] + 0.2:.2f});\n'
    js += f'tl.fromTo(S(".tk3"), {{opacity:0, scale:0}}, {{opacity:1, scale:1, duration:.3, ease:"back.out(3)"}}, {T["c3"] + 1.0:.2f});\n'
    js += rise(".sc4", T["c3"] + 1.4, 15, .4)
    js += f'tl.fromTo(S(".sb"), {{opacity:0, scale:1.8, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.3}}, {T["entry"]:.2f});\n'
    js += rise(".el", T["entry"] + 0.1, 20, .4)
    js += f'tl.fromTo(S(".ln-t, .tgl"), {{opacity:0}}, {{opacity:1, duration:.4}}, {T["entry"] + 0.6:.2f});\n'
    n_run = len(seq) - 15
    run_span = max(T["target"] - T["entry"] - 1.2, 1.5)
    for j, i in enumerate(range(15, len(seq))):
        js += f'tl.fromTo(S(".cd{i}"), {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.3, ease:"power2.out"}}, {T["entry"] + 1.0 + run_span * j / n_run:.2f});\n'
    js += f'tl.to(S(".pn"), {{opacity:.25, duration:.4}}, {T["target"] - 0.6:.2f});\n'
    js += f'tl.fromTo(S(".th"), {{opacity:0, scale:2.2}}, {{opacity:1, scale:1, duration:.35, ease:"power4.out"}}, {T["target"] + 0.1:.2f});\n'
    js += rise(".sy", T["system"] - 0.2, 30)
    return scene(sid, dur, html_, "", js)

def t_strikes(sid, dur, words, sc):
    """Real market moment for REVENGE TRADING: one intraday P&L. First stop loss (strike 1) at 10 AM, then two paths:
    revenge trader (red) doubles, averages, buys naked options -> deep loss in 2 hours; 3-strike trader (green)
    takes a 20-min break, comes back at half size, 2nd small loss, break, one clean setup -> small red day, alive."""
    bg, js = backdrop(sid, dur)
    k = sc["keys"]
    order = ["strike1", "revenge", "double", "average", "option", "brk", "half", "s2", "win", "end"]
    T = dict(zip(order, beat_times(words, [k[o] for o in order], dur)))
    X0, X1, Y0, Y1 = 260, 1420, 270, 760
    M, lo, hi = 375.0, -20000.0, 4000.0
    X = lambda m: X0 + (X1 - X0) * m / M
    Y = lambda v: Y0 + (hi - v) / (hi - lo) * (Y1 - Y0)
    path = lambda pts: "M" + " L".join(f"{X(m):.0f},{Y(v):.0f}" for m, v in pts)
    base = [(0, 0), (12, 350), (25, -200), (38, 250), (50, -2000)]
    r1 = [(50, -2000), (55, -1700), (65, -4500)]
    r2 = [(65, -4500), (72, -4000), (85, -7200), (95, -9000)]
    r3 = [(95, -9000), (102, -7600), (115, -12500), (130, -15800), (145, -18000)]
    g1 = [(50, -2000), (70, -2000)]
    g2 = [(70, -2000), (78, -1700), (90, -2300), (100, -3000)]
    g3 = [(100, -3000), (120, -3000), (135, -2700), (155, -2000), (175, -1600), (195, -1200), (215, -1500), (375, -1500)]
    grid = "".join(f'<line x1="{X0}" x2="{X1}" y1="{Y(v):.0f}" y2="{Y(v):.0f}" stroke="rgba(255,255,255,{.22 if v == 0 else .08})" stroke-width="2"/>'
                   f'<text x="{X0 - 16}" y="{Y(v) + 9:.0f}" fill="#7F8CA6" font-size="24" text-anchor="end">{"0" if v == 0 else f"−{abs(v) // 1000}k"}</text>'
                   for v in (0, -5000, -10000, -15000, -20000))
    times = "".join(f'<text x="{X(m):.0f}" y="{Y1 + 40}" fill="#7F8CA6" font-size="24" text-anchor="middle">{t}</text>'
                    for m, t in ((0, "9:15"), (105, "11:00"), (225, "1:00"), (345, "3:00")))
    bands = "".join(f'<g class="bz bz{i}"><rect x="{X(a):.0f}" y="{Y0}" width="{X(b) - X(a):.0f}" height="{Y1 - Y0}" fill="rgba(245,184,65,.13)"/>'
                    f'<text x="{(X(a) + X(b)) / 2:.0f}" y="{Y(3000):.0f}" fill="#F5B841" font-size="22" font-weight="800" text-anchor="middle">20 MIN</text></g>'
                    for i, (a, b) in enumerate(((50, 70), (100, 120))))
    stroke = lambda cls, pts, col, w=6: (f'<path class="{cls}" d="{path(pts)}" pathLength="1" stroke="{col}" stroke-width="{w}" fill="none" '
                                         'stroke-linejoin="round" style="stroke-dasharray:1;stroke-dashoffset:1"/>')
    strike = lambda cls, m, v, n: (f'<g class="{cls}"><circle cx="{X(m):.0f}" cy="{Y(v):.0f}" r="22" fill="#F5B841"/>'
                                   f'<text x="{X(m):.0f}" y="{Y(v) + 10:.0f}" fill="#2A1B00" font-size="30" font-weight="900" text-anchor="middle">{n}</text></g>')
    svg = (grid + times + bands + stroke("pb", base, "#F4F7FC") + stroke("r1", r1, "#FF4D4D") + stroke("r2", r2, "#FF4D4D")
           + stroke("r3", r3, "#FF2E2E", 7) + stroke("g1", g1, "#2EDB7A", 7) + stroke("g2", g2, "#2EDB7A", 7) + stroke("g3", g3, "#2EDB7A", 7)
           + strike("k1", 50, -2000, 1) + strike("k2", 100, -3000, 2))
    tag = lambda cls, m, v, txt, col, dx=18, dy=-22: (f'<div class="{cls} disp" style="position:absolute;left:{X(m) + dx:.0f}px;top:{Y(v) + dy:.0f}px;'
                                             f'font-size:32px;color:{col};white-space:nowrap">{txt}</div>')
    html_ = (bg + label_html(sc.get("label", "EK DIN KA P&L · 9:15 – 3:30"))
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{svg}</svg>'
             + tag("t1", 50, -2000, "STRIKE 1 · −₹2,000", "#F5B841", -330, 34)
             + tag("t2", 65, -4500, "2× SIZE · −₹4,500", "#FF5A5A") + tag("t3", 95, -9000, "AVERAGE · −₹9,000", "#FF5A5A")
             + tag("t4", 145, -18000, "NAKED OPTION · −₹18,000", "#FF2E2E")
             + tag("t5", 100, -3000, "STRIKE 2 · ½ SIZE", "#F5B841", 30, -80)
             + '<div class="cr" style="position:absolute;left:1240px;top:140px;width:560px;padding:18px 26px;border-radius:18px;background:rgba(40,6,10,.9);border:2px solid #FF4D4D">'
               '<div class="disp" style="font-size:40px;color:#FF5A5A;white-space:nowrap">REVENGE: −₹18,000</div><div style="font-size:28px;font-weight:700;margin-top:4px">Sirf 2 ghante me · 1 loss → 4 loss</div></div>'
             + '<div class="cg" style="position:absolute;left:1240px;top:140px;width:560px;padding:18px 26px;border-radius:18px;background:rgba(4,30,18,.92);border:2px solid #2EDB7A">'
               '<div class="disp" style="font-size:40px;color:#2EDB7A;white-space:nowrap">3-STRIKE: −₹1,500</div><div style="font-size:28px;font-weight:700;margin-top:4px">Account zinda · kal fir trade</div></div>'
             + '<div class="ed" style="position:absolute;left:0;right:0;top:812px;text-align:center"><span class="disp" style="font-size:52px;color:#2EDB7A;padding:10px 34px;border-radius:14px;background:rgba(2,6,18,.72)">✓ PEHLA LOSS MARKET KA — BAAKI AAPKE HAATH</span></div>')
    draw = lambda cls, t, d, frm=1, to=0: f'tl.fromTo(S(".{cls}"), {{strokeDashoffset:{frm}}}, {{strokeDashoffset:{to}, duration:{d:.2f}, ease:"none"}}, {t:.2f});\n'
    js += rise(".lb", .2, 15)
    js += draw("pb", 0.5, max(T["strike1"] - 0.6, 1.0))
    js += f'tl.fromTo(S(".k1"), {{opacity:0, scale:2, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.3}}, {T["strike1"]:.2f});\n'
    js += rise(".t1", T["strike1"] + 0.2, 15, .4)
    js += draw("r1", T["double"] - 0.3, 1.0) + rise(".t2", T["double"] + 0.5, 15, .4)
    js += draw("r2", T["average"] - 0.3, 1.2) + rise(".t3", T["average"] + 0.7, 15, .4)
    js += draw("r3", T["option"] - 0.3, 1.6) + rise(".t4", T["option"] + 1.2, 15, .4)
    js += f'tl.fromTo(S(".cr"), {{opacity:0, y:-20}}, {{opacity:1, y:0, duration:.4}}, {T["option"] + 1.6:.2f});\n'
    js += f'tl.to(S(".cr"), {{opacity:0, duration:.3}}, {T["brk"] - 0.6:.2f});\n'
    js += f'tl.to(S(".r1, .r2, .r3, .t2, .t3, .t4"), {{opacity:.3, duration:.4}}, {T["brk"] - 0.5:.2f});\n'
    js += f'tl.fromTo(S(".bz0"), {{opacity:0}}, {{opacity:1, duration:.4}}, {T["brk"]:.2f});\n' + draw("g1", T["brk"] + 0.1, 0.8)
    js += draw("g2", T["half"], max(T["s2"] - T["half"], 0.8))
    js += f'tl.fromTo(S(".k2"), {{opacity:0, scale:2, transformOrigin:"50% 50%"}}, {{opacity:1, scale:1, duration:.3}}, {T["s2"] + 0.1:.2f});\n'
    js += rise(".t5", T["s2"] + 0.3, 15, .4)
    js += f'tl.fromTo(S(".bz1"), {{opacity:0}}, {{opacity:1, duration:.4}}, {T["s2"] + 1.0:.2f});\n'
    js += draw("g3", T["win"] - 0.4, 2.4)
    js += f'tl.fromTo(S(".cg"), {{opacity:0, y:-20}}, {{opacity:1, y:0, duration:.4}}, {T["win"] + 1.8:.2f});\n'
    js += rise(".ed", T["end"] - 0.2, 30)
    return scene(sid, dur, html_, "", js)

# ---------------------------------------------------------------- daily market video scene types
def _inr(v, nd=2):
    """Indian digit grouping: 1234567.8 -> 12,34,567.80"""
    neg = v < 0
    s = f"{abs(v):.{nd}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return ("−" if neg else "") + whole + (("." + frac) if frac else "")

def _candles(bars, box, cls="cd", ema=None, pad=0.06):
    """SVG candles for [[d,o,h,l,c,v],...] inside box (x0,y0,x1,y1). Returns svg, X(i), Y(price)."""
    x0, y0, x1, y1 = box
    lo = min(b[3] for b in bars); hi = max(b[2] for b in bars)
    for line in (ema or []):
        vals = [v for v in line if v is not None]
        if vals:
            lo, hi = min(lo, min(vals)), max(hi, max(vals))
    span = (hi - lo) or 1
    lo, hi = lo - span * pad, hi + span * pad
    n = len(bars)
    cw = (x1 - x0) / n
    X = lambda i: x0 + cw * (i + .5)
    Y = lambda p: y0 + (hi - p) / (hi - lo) * (y1 - y0)
    svg = ""
    for i, (d, o, h, l, c, v) in enumerate(bars):
        col = "#2EDB7A" if c >= o else "#FF5A5A"
        bw = max(cw * .62, 2)
        svg += (f'<g class="{cls} {cls}{i}"><line x1="{X(i):.1f}" x2="{X(i):.1f}" y1="{Y(h):.1f}" y2="{Y(l):.1f}" stroke="{col}" stroke-width="{max(cw * .12, 1.5):.1f}"/>'
                f'<rect x="{X(i) - bw / 2:.1f}" y="{Y(max(o, c)):.1f}" width="{bw:.1f}" height="{max(abs(c - o) / (hi - lo) * (y1 - y0), 1.5):.1f}" fill="{col}"/></g>')
    return svg, X, Y, (lo, hi)

def _ema_path(vals, X, Y, cls, col, w=3):
    pts = [(i, v) for i, v in enumerate(vals) if v is not None]
    if len(pts) < 2:
        return ""
    d = "M" + " L".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in pts)
    return f'<path class="{cls}" d="{d}" pathLength="1" stroke="{col}" stroke-width="{w}" fill="none" style="stroke-dasharray:1;stroke-dashoffset:1"/>'

def _reveal_candles(n, t0, span, cls="cd"):
    """Candles appear left to right in about `span` seconds (grouped so the timeline stays small)."""
    js, groups = "", min(n, 24)
    for g in range(groups):
        a, b = n * g // groups, n * (g + 1) // groups
        sel = ", ".join(f".{cls}{i}" for i in range(a, b))
        js += f'tl.fromTo(S("{sel}"), {{opacity:0}}, {{opacity:1, duration:.15}}, {t0 + span * g / groups:.2f});\n'
    return js

def t_indices(sid, dur, words, sc):
    """MARKET WRAP: Nifty / Bank Nifty / Sensex cards — close (count-up), change, 30-day sparkline."""
    bg, js = backdrop(sid, dur)
    ts = beat_times(words, [p["key"] for p in sc["panels"]], dur)
    cards = ""
    for i, (p, t) in enumerate(zip(sc["panels"], ts)):
        up = p["chg"] >= 0
        col = "#2EDB7A" if up else "#FF5A5A"
        sp = p["spark"]
        lo, hi = min(sp), max(sp)
        pts = " L".join(f"{20 + 460 * k / (len(sp) - 1):.1f},{150 - 130 * (v - lo) / ((hi - lo) or 1):.1f}" for k, v in enumerate(sp))
        x = 110 + i * 580
        cards += (f'<div class="panel ic{i}" style="position:absolute;left:{x}px;top:250px;width:540px;height:470px;padding:30px 30px">'
                  f'<div class="mono" style="font-size:30px;color:#A3B3CC;font-weight:700">{E(p["name"])}</div>'
                  f'<div class="disp iv{i}" style="font-size:84px;line-height:1.1;margin-top:10px;color:#F4F7FC">{_inr(p["close"])}</div>'
                  f'<div class="disp" style="font-size:44px;color:{col}">{"▲" if up else "▼"} {_inr(abs(p["chg"]))} ({"+" if up else "−"}{abs(p["pct"]):.2f}%)</div>'
                  f'<svg style="position:absolute;left:0;bottom:24px" width="540" height="170"><path class="isp{i}" d="M{pts}" pathLength="1" stroke="{col}" stroke-width="5" fill="none" stroke-linejoin="round" style="stroke-dasharray:1;stroke-dashoffset:1"/></svg>'
                  f'<div class="mono" style="position:absolute;right:30px;bottom:14px;font-size:22px;color:#7F8CA6">30 DIN</div></div>')
        js += f'tl.fromTo(S(".ic{i}"), {{opacity:0, y:60}}, {{opacity:1, y:0, duration:.55, ease:"power3.out"}}, {t - 0.2:.2f});\n'
        js += count_up(f".iv{i}", p["close"], t - 0.1, 1.0, 2, "", "")
        js += f'tl.fromTo(S(".isp{i}"), {{strokeDashoffset:1}}, {{strokeDashoffset:0, duration:1.2, ease:"none"}}, {t + 0.3:.2f});\n'
    html_ = bg + label_html(sc.get("label", "MARKET WRAP")) + cards
    js += rise(".lb", .2, 15)
    return scene(sid, dur, html_, "", js)

def t_indexchart(sid, dur, words, sc):
    """Index daily candles (~60 days) + 20/50 EMA + key levels with labels."""
    bg, js = backdrop(sid, dur)
    bars = sc["bars"]
    svg, X, Y, _ = _candles(bars, (170, 230, 1380, 770), ema=[sc.get("ema20"), sc.get("ema50")])
    svg += _ema_path(sc.get("ema20") or [], X, Y, "e20", "#F5B841") + _ema_path(sc.get("ema50") or [], X, Y, "e50", "#5AA9FF")
    keys = [lv["key"] for lv in sc["levels"]]
    ts = beat_times(words, [sc["keys"]["ema"]] + keys, dur)
    t_ema, t_lv = ts[0], ts[1:]
    lv_html = ""
    for i, lv in enumerate(sc["levels"]):
        y = Y(lv["price"])
        svg += f'<line class="lv{i}" x1="170" x2="1380" y1="{y:.1f}" y2="{y:.1f}" stroke="{lv["color"]}" stroke-width="3" stroke-dasharray="12 9"/>'
        lv_html += (f'<div class="lvt{i} mono" style="position:absolute;left:1392px;top:{y - 20:.0f}px;font-size:26px;font-weight:700;color:{lv["color"]};white-space:nowrap">'
                    f'{E(lv["label"])} {_inr(lv["price"], 0)}</div>')
        js += f'tl.fromTo(S(".lv{i}, .lvt{i}"), {{opacity:0}}, {{opacity:1, duration:.4}}, {t_lv[i] - 0.1:.2f});\n'
    last = bars[-1]
    legend = ('<div class="lg mono" style="position:absolute;left:180px;top:178px;font-size:24px;font-weight:700">'
              '<span style="color:#F5B841">━ 20 EMA</span>&nbsp;&nbsp;&nbsp;<span style="color:#5AA9FF">━ 50 EMA</span></div>')
    html_ = (bg + label_html(sc.get("label", "NIFTY 50 · DAILY"))
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{svg}</svg>' + legend + lv_html
             + f'<div class="cl disp" style="position:absolute;left:1392px;top:{Y(last[4]) - 26:.0f}px;font-size:34px;color:#F4F7FC">◀ {_inr(last[4], 0)}</div>')
    js += rise(".lb", .2, 15) + _reveal_candles(len(bars), 0.4, max(min(t_ema - 0.8, 3.0), 1.2))
    js += f'tl.fromTo(S(".cl"), {{opacity:0}}, {{opacity:1, duration:.4}}, {min(t_ema, 3.6):.2f});\n'
    js += f'tl.fromTo(S(".e20"), {{strokeDashoffset:1}}, {{strokeDashoffset:0, duration:1.0, ease:"none"}}, {t_ema - 0.1:.2f});\n'
    js += f'tl.fromTo(S(".e50"), {{strokeDashoffset:1}}, {{strokeDashoffset:0, duration:1.0, ease:"none"}}, {t_ema + 0.4:.2f});\n'
    js += rise(".lg", t_ema, 10, .4)
    return scene(sid, dur, html_, "", js)

def t_sectors(sid, dur, words, sc):
    """Sector heatmap: diverging bars (% change today), best on top."""
    bg, js = backdrop(sid, dur)
    rows = sc["rows"]
    mx = max(abs(r["pct"]) for r in rows) or 1
    ZX, W, y0, rh = 1130, 470, 200, min(54, 600 // max(len(rows), 1))
    ts = beat_times(words, [sc["keys"]["top"], sc["keys"]["bottom"]], dur)
    body = f'<div class="zl" style="position:absolute;left:{ZX}px;top:{y0 - 10}px;width:2px;height:{rh * len(rows) + 10}px;background:rgba(255,255,255,.25)"></div>'
    for i, r in enumerate(rows):
        up = r["pct"] >= 0
        col = "#2EDB7A" if up else "#FF5A5A"
        w = max(W * abs(r["pct"]) / mx, 4)
        y = y0 + i * rh
        body += (f'<div class="sr{i}" style="position:absolute;left:0;top:{y}px;width:1920px;height:{rh}px">'
                 f'<div style="position:absolute;left:{ZX - W - 430}px;top:{rh / 2 - 20:.0f}px;font-size:32px;font-weight:700;color:#E6EDF7;text-align:right;width:380px">{E(r["name"])}</div>'
                 f'<div class="sb{i}" style="position:absolute;left:{ZX if up else ZX - w:.0f}px;top:{rh * .18:.0f}px;width:{w:.0f}px;height:{rh * .64:.0f}px;border-radius:6px;'
                 f'background:linear-gradient({"90deg" if up else "270deg"},{col},{col}88);transform-origin:{"0" if up else "100%"} 50%"></div>'
                 f'<div class="disp" style="position:absolute;left:{ZX + w + 14 if up else ZX + 14:.0f}px;width:140px;top:{rh / 2 - 22:.0f}px;font-size:34px;color:{col};text-align:left">{"+" if up else "−"}{abs(r["pct"]):.2f}%</div></div>')
        js += f'tl.fromTo(S(".sr{i}"), {{opacity:0}}, {{opacity:1, duration:.3}}, {0.6 + i * 0.12:.2f});\n'
        js += f'tl.fromTo(S(".sb{i}"), {{scaleX:0}}, {{scaleX:1, duration:.6, ease:"power3.out"}}, {0.7 + i * 0.12:.2f});\n'
    n = len(rows)
    hl = lambda idxs, t, col: "".join(f'tl.to(S(".sr{i}"), {{backgroundColor:"{col}", duration:.3}}, {t:.2f});\n' for i in idxs)
    js += hl(range(min(2, n)), ts[0] - 0.1, "rgba(46,219,122,.12)") + hl(range(max(n - 2, 0), n), ts[1] - 0.1, "rgba(255,90,90,.12)")
    html_ = bg + label_html(sc.get("label", "SECTORS · AAJ KA CHANGE")) + body
    js += rise(".lb", .2, 15)
    return scene(sid, dur, html_, "", js)

def t_stock(sid, dur, words, sc):
    """One scanned stock: ~90 daily candles, 20/50 EMA, volume, LEVEL TO WATCH + INVALIDATION lines, info card."""
    bg, js = backdrop(sid, dur)
    bars = sc["bars"]
    svg, X, Y, _ = _candles(bars, (130, 240, 1300, 700), ema=[sc.get("ema20"), sc.get("ema50")] if sc.get("ema20") else None)
    if sc.get("ema20"):
        svg += _ema_path(sc["ema20"], X, Y, "e20", "#F5B841") + _ema_path(sc.get("ema50") or [], X, Y, "e50", "#5AA9FF")
    vmax = max(b[5] for b in bars) or 1
    cw = 1170 / len(bars)
    vol = "".join(f'<rect class="vb vb{i}" x="{X(i) - cw * .31:.1f}" y="{800 - 70 * b[5] / vmax:.1f}" width="{cw * .62:.1f}" height="{70 * b[5] / vmax:.1f}" '
                  f'fill="{"#2EDB7A" if b[4] >= b[1] else "#FF5A5A"}" opacity=".45"/>' for i, b in enumerate(bars))
    k = sc["keys"]
    ts = dict(zip(["level", "invalid", "info"], beat_times(words, [k["level"], k["invalid"], k.get("info", "")], dur)))
    lines, tags = "", ""
    for cls, price, col, lab, t in (("lw", sc["level"], "#F5B841", "LEVEL TO WATCH", ts["level"]), ("iv", sc["invalid"], "#FF5A5A", "INVALIDATION", ts["invalid"])):
        y = Y(price)
        lines += f'<line class="{cls}" x1="130" x2="1300" y1="{y:.1f}" y2="{y:.1f}" stroke="{col}" stroke-width="3" stroke-dasharray="12 9"/>'
        tags += (f'<div class="{cls}t" style="position:absolute;left:140px;top:{y - 44 if cls == "lw" else y + 8:.0f}px;font-size:26px;font-weight:800;color:{col};'
                 f'background:rgba(2,6,18,.7);padding:2px 12px;border-radius:8px">{lab} · ₹{_inr(price)}</div>')
        js += f'tl.fromTo(S(".{cls}, .{cls}t"), {{opacity:0}}, {{opacity:1, duration:.4}}, {t - 0.1:.2f});\n'
    info = "".join(f'<div style="display:flex;justify-content:space-between;margin-top:14px;font-size:30px"><span style="color:#A3B3CC;font-weight:600">{E(a)}</span>'
                   f'<span style="font-weight:800;color:#F4F7FC">{E(b)}</span></div>' for a, b in sc["info"])
    pill_col = {"VCP BREAKOUT": "#2EDB7A", "EMA PULLBACK": "#5AA9FF", "MOMENTUM": "#F5B841", "NEAR BREAKOUT": "#F5B841"}.get(sc["tag"], "#2DD4BF")
    card = (f'<div class="sc panel" style="position:absolute;left:1370px;top:200px;width:460px;padding:28px 30px">'
            f'<div style="display:inline-block;font-size:24px;font-weight:800;color:#06121C;background:{pill_col};padding:4px 14px;border-radius:8px">{E(sc["tag"])}</div>'
            f'<div class="disp" style="font-size:66px;line-height:1.05;margin-top:12px;color:#F4F7FC">{E(sc["sym"])}</div>'
            f'<div style="font-size:26px;color:#A3B3CC;font-weight:600;margin-top:2px">{E(sc.get("name", ""))}</div>'
            f'<div style="height:2px;background:rgba(255,255,255,.12);margin:16px 0 4px"></div>{info}</div>')
    legend = ('<div class="lg mono" style="position:absolute;left:140px;top:190px;font-size:22px;font-weight:700">'
              '<span style="color:#F5B841">━ 20 EMA</span>&nbsp;&nbsp;<span style="color:#5AA9FF">━ 50 EMA</span>&nbsp;&nbsp;<span style="color:#7F8CA6">▮ VOLUME</span></div>') if sc.get("ema20") else ""
    html_ = (bg + label_html(sc.get("label", f'{sc["sym"]} · DAILY'))
             + f'<svg style="position:absolute;left:0;top:0" width="1920" height="1080" data-layout-ignore>{vol}{svg}{lines}</svg>' + tags + legend + card)
    js += rise(".lb", .2, 15) + _reveal_candles(len(bars), 0.3, 1.8)
    js += _reveal_candles(len(bars), 0.3, 1.8, "vb")
    if sc.get("ema20"):
        js += f'tl.fromTo(S(".e20"), {{strokeDashoffset:1}}, {{strokeDashoffset:0, duration:1.0, ease:"none"}}, 2.0);\n'
        js += f'tl.fromTo(S(".e50"), {{strokeDashoffset:1}}, {{strokeDashoffset:0, duration:1.0, ease:"none"}}, 2.3);\n' + rise(".lg", 2.0, 10, .4)
    js += f'tl.fromTo(S(".sc"), {{opacity:0, x:60}}, {{opacity:1, x:0, duration:.5, ease:"power3.out"}}, 0.6);\n'
    return scene(sid, dur, html_, "", js)

def t_watch(sid, dur, words, sc):
    """Watchlist table: symbol, close, level to watch, distance, tags."""
    bg, js = backdrop(sid, dur)
    cols = [("#", 60), ("STOCK", 300), ("CLOSE", 230), ("LEVEL TO WATCH", 300), ("DOOR", 180), ("NOTE", 420)]
    x0 = 160
    head = '<div class="wh" style="position:absolute;left:%dpx;top:200px;display:flex;font-size:24px;font-weight:800;color:#7F8CA6;letter-spacing:.06em">' % x0
    head += "".join(f'<div style="width:{w}px">{E(c)}</div>' for c, w in cols) + "</div>"
    rows = ""
    rh = min(60, 560 // max(len(sc["rows"]), 1))
    for i, r in enumerate(sc["rows"]):
        vals = [str(i + 1), r["sym"], _inr(r["close"]), "₹" + _inr(r["level"]), (f'{r["dist"]:.2f}%' if r["dist"] < 0.1 else f'{r["dist"]:.1f}%'), r.get("note", "")]
        rows += (f'<div class="wr{i}" style="position:absolute;left:{x0 - 20}px;top:{245 + i * rh}px;width:{sum(w for _, w in cols) + 40}px;height:{rh - 8}px;display:flex;align-items:center;'
                 f'padding-left:20px;border-radius:12px;background:rgba(8,18,40,.78);border:1px solid rgba(255,255,255,.07);font-size:30px;font-weight:700">'
                 + "".join(f'<div style="width:{w}px;{"color:#F5B841" if j == 3 else ("color:#2EDB7A" if j == 4 else ("color:#A3B3CC;font-size:24px" if j == 5 else ""))}">{E(v)}</div>'
                           for j, ((_, w), v) in enumerate(zip(cols, vals))) + '</div>')
        js += f'tl.fromTo(S(".wr{i}"), {{opacity:0, x:-40}}, {{opacity:1, x:0, duration:.4, ease:"power3.out"}}, {0.8 + i * 0.35:.2f});\n'
    html_ = bg + label_html(sc.get("label", "BREAKOUT KE KAREEB")) + head + rows
    js += rise(".lb", .2, 15) + rise(".wh", .5, 10)
    return scene(sid, dur, html_, "", js)

def t_rules(sid, dur, words, sc):
    bg, js = backdrop(sid, dur)
    ts = beat_times(words, [r[0] for r in sc["items"]], dur)
    items = ""
    for i, ((k, txt), t) in enumerate(zip(sc["items"], ts)):
        y = 220 + i * 112
        items += (f'<div class="ri{i}" style="position:absolute;left:300px;right:300px;top:{y}px;height:92px;display:flex;align-items:center;gap:30px;padding:0 34px;border-radius:18px;background:rgba(8,18,40,.78);border:1px solid rgba(46,219,122,.35)">'
                  f'<div class="rc{i}" style="width:58px;height:58px;border-radius:50%;background:#2EDB7A;color:#06210F;font-size:40px;font-weight:900;display:flex;align-items:center;justify-content:center">✓</div>'
                  f'<div class="mono amber" style="font-size:34px">0{i+1}</div><div style="font-size:44px;font-weight:700">{E(txt)}</div></div>')
        js += (f'tl.fromTo(S(".ri{i}"), {{opacity:0, x:-60}}, {{opacity:1, x:0, duration:.5, ease:"power3.out"}}, {t - 0.15:.2f});\n'
               f'tl.fromTo(S(".rc{i}"), {{scale:0}}, {{scale:1, duration:.4, ease:"back.out(3)"}}, {t + 0.2:.2f});\n')
    tl_html, tl_js = tail_block(sc, words, dur, ts[-1] + 1.0, y=800)
    html_ = bg + f'<div class="h2 rh" style="position:absolute;left:0;right:0;top:120px;text-align:center;font-size:66px;color:#F5B841">{E(sc["label"])}</div>' + items + tl_html
    js += rise(".rh", .3, 20) + tl_js
    return scene(sid, dur, html_, "", js)

def t_chrome(sid, dur):
    body = f"""<div style="position:absolute;left:0;right:0;top:0;height:64px;background:#000"></div>
<div style="position:absolute;left:0;right:0;bottom:0;height:64px;background:#000"></div>
<div style="position:absolute;left:40px;top:12px;display:flex;align-items:center;gap:12px"><div style="width:40px;height:40px">{bv.LOGO_SVG}</div><span class="disp" style="font-size:30px;letter-spacing:.14em;color:#EEF3FA">CHARTYAAN</span></div>
<div class="mono" style="position:absolute;right:40px;top:16px;font-size:28px;color:#C9D6EA">{E(EP.get("header") or f"EP {EP['ep']:02d} · " + EP['series'].upper())}</div>
<div style="position:absolute;left:0;right:0;bottom:0;height:5px;background:rgba(255,255,255,.08)"><div class="cr-bar" style="width:100%;height:100%;background:linear-gradient(90deg,#2DD4BF,#F5B841);transform-origin:left center"></div></div>"""
    js = f'tl.fromTo(S(".cr-bar"), {{scaleX:0}}, {{scaleX:1, duration:{dur-0.1:.2f}, ease:"none"}}, 0);\n'
    out = scene(sid, dur, body, "", js, fade_in=False)
    return out.replace(f'tl.to("#{sid}-wrap", {{ opacity: 0, y: -16, duration: 0.35, ease: "power2.in" }}, {dur-0.45:.2f});\n', "")

TYPES = {"statement": t_statement, "stat": t_stat, "spiral": t_spiral, "math": t_math, "compare": t_compare,
         "chart": t_chart, "fearchart": t_fearchart, "overtrade": t_overtrade, "equity": t_equity, "checklist": t_checklist, "strikes": t_strikes, "indices": t_indices, "indexchart": t_indexchart, "sectors": t_sectors, "stock": t_stock, "watch": t_watch, "rules": t_rules, "brand": lambda sid, dur, words, sc: bv.s_brand(sid, dur, words)}

# ---------------------------------------------------------------- docs + thumbnail
def safe_prompt(p):
    """Describe the character instead of naming him: names like 'Rahul' make image models draw famous look-alikes."""
    name = EP.get("character", "").split(" ")[0]
    if not name:
        return p
    p = re.sub(rf"^{re.escape(name)}\s*[—-]\s*", "", p)          # 'Rahul — 28-year-old…' -> '28-year-old…'
    return re.sub(rf"\b{re.escape(name)}\b", "the young man", p)

def write_docs(times):
    ts = lambda x: f"{int(x)//60}:{int(x)%60:02d}"
    total = sum(d for _, d in times.values())
    # 1) teleprompter script for Tella
    s = [f"# EP {EP['ep']:02d} — {EP['title']}\n### {EP['subtitle']} · Chartyaan · approx {ts(total)}\n",
         "**Sabse aasaan (mobile, ek hi video):** phone landscape me, `brand` (intro) chhod ke `cold` se `close` tak poori script ek saath bolo. "
         "**Har scene ke baad 3 second bilkul chup raho** (neeche ⏸ wahi jagah hai). Galti ho to wahi scene shuru se dobara bolo aur mujhe bata do. "
         f"File: `motivation/{slug}/facecam/full.mp4`.\n\n"
         f"**Camera nahi? Sirf awaaz bhi chalegi:** phone ke voice recorder se yahi script bolo (scenes ke beech 3 sec chup) aur `motivation/{slug}/voice_user/full.m4a` me rakho. "
         "Aapki photo se bolta chehra (photo-avatar) apne aap banega aur gol bubble me lagega. (Isme ~3–4 ghante lagte hain, raat bhar chhod do.)\n\n"
         "*(Alag-alag clips bhi chalegi: `facecam/<scene-id>.mp4` ya sirf awaaz `voice_user/<scene-id>.mp3`.)*\n\n"
         "Bolne ka style: deep, calm, mentor jaisa. `...` pe 1 second ka pause. Aaraam se bolo, jaldi nahi.\n"]
    for sc in EP["scenes"]:
        a, d = times[sc["id"]]
        if sc["type"] == "brand":
            s.append(f"\n---\n## Scene `{sc['id']}` — ❌ RECORD MAT KARO (logo intro, apne aap lagega)\n")
            continue
        s.append(f"\n---\n## [{ts(a)}] Scene `{sc['id']}`\n*Mood: {sc.get('mood', '')}*\n\n{sc['vo']}\n\n**⏸ 3 second chup**\n")
    open(os.path.join(EPDIR, "01_SCRIPT_Teleprompter.md"), "w", encoding="utf-8").write("\n".join(s))
    # 2) visual prompts
    v = [f"# EP {EP['ep']:02d} — Visual Prompts\n",
         "**Kaise use karein:** har prompt ko Google Gemini (Imagen) / ChatGPT / Midjourney me paste karo, **16:9 landscape** image banao, aur "
         f"`motivation/{slug}/images/<scene-id>.png` naam se save karo. Phir builder dobara chalao. Image apne aap us scene ke background me slow cinematic zoom ke saath lag jaayegi. "
         "Jis scene ki image nahi hogi, wahan motion-graphics background chalega.\n",
         f"**Har prompt ke end me ye style line zaroor jodo (consistency ke liye):**\n> {EP['style']}\n",
         f"**Character (har jagah same dikhe):** {safe_prompt(EP['character'])}\n",
         "> ⚠️ Prompt me character ka **naam mat likho** (jaise 'Rahul'). Naam se AI kabhi-kabhi kisi mashhoor neta/actor jaisa chehra bana deta hai. Agar image kisi real insaan jaisi lage to dobara generate karo.\n",
         "**Motion prompt** = Claude/HyperFrames ke liye animation ka description (ye already video me bana hua hai; badalna ho to yahi line badal ke bolna).\n"]
    for sc in EP["scenes"]:
        if not sc.get("img"):
            continue
        a, d = times[sc["id"]]
        v.append(f"\n---\n### `{sc['id']}` · {ts(a)}–{ts(a + d)}\n**Image prompt:**\n```\n{safe_prompt(sc['img'])}. {EP['style']}. Absolutely no text, letters, words or numbers anywhere in the image. No logos, no watermark. A fictional ordinary person, not resembling any real celebrity or politician.\n```\n*Video (Veo) chahiye to upar wala hi prompt use karo + \"slow cinematic camera push-in, 8 seconds\". Neeche wali line Veo me MAT daalna (usme screen-text hai, jo video me chhap jaata hai):*\n\n**Motion (sirf Claude/HyperFrames ke liye, ye animation video me already hai):** {sc.get('motion', '')}\n")
    v.append("\n---\n### `thumbnail` (optional face/background for the thumbnail)\n```\nExtreme close-up of a stressed young Indian trader's face lit by red stock-chart light, sweat, eyes wide, dark background with falling red numbers, ultra dramatic cinematic lighting, high contrast, space on the left side for big text. "
             + EP["style"] + ". No text.\n```\nSave as `images/thumbnail.png`, phir `python tools/build_motivation.py " + slug + "` chalao — thumbnail me right side pe lag jaayega.\n")
    open(os.path.join(EPDIR, "02_VISUAL_PROMPTS.md"), "w", encoding="utf-8").write("\n".join(v))
    # 3) chapters
    ch = [f"{ts(times[sc['id']][0])} {sc.get('chapter', sc['id'])}" for sc in EP["scenes"] if sc.get("chapter")]
    open(os.path.join(EPDIR, "chapters.txt"), "w", encoding="utf-8").write("\n".join(ch) + "\n")

THUMB_THEMES = {  # background gradient (centre -> edge), colour of the big number
    "blue":   {"bg": ((38, 70, 190), (6, 12, 48)),   "num": (255, 70, 70)},
    "yellow": {"bg": ((255, 214, 64), (236, 150, 0)), "num": (226, 18, 18)},
    "red":    {"bg": ((196, 18, 30), (48, 0, 8)),     "num": (255, 255, 255)},
}

def find_photo():
    """Aapki photo. Pehle episode-specific images/me.*, phir sab episodes ke liye assets/me.* (video-engine/assets/me.jpg bhi)."""
    d = os.path.join(EPDIR, "images")
    for base in ("me", "my_photo", "myphoto", "photo", "face", "thumbnail"):
        for e in ("png", "webp", "jpg", "jpeg"):
            p = os.path.join(d, f"{base}.{e}")
            if os.path.exists(p):
                return p
    for base in (os.path.join(ROOT, "assets", "me"), os.path.join(ROOT, "me"), os.path.join(ROOT, "video-engine", "assets", "me")):
        for e in ("png", "webp", "jpg", "jpeg"):
            if os.path.exists(f"{base}.{e}"):
                return f"{base}.{e}"
    return None

def cutout(path):
    """Plain/white-background photo -> transparent PNG (cached as <name>_cutout.png next to it)."""
    from PIL import Image, ImageFilter
    from scipy import ndimage
    im = Image.open(path)
    if im.mode == "RGBA" and im.getchannel("A").getextrema()[0] < 250:
        return im
    cache = os.path.splitext(path)[0] + "_cutout.png"
    if os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(path):
        return Image.open(cache)
    im = im.convert("RGB")
    a = np.asarray(im).astype(int)
    edge_px = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    ref = np.median(edge_px, axis=0)                       # background colour taken from the border
    near = np.abs(a - ref).max(2) < 30
    lab, _ = ndimage.label(near)
    ids = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    bg = ndimage.binary_opening(np.isin(lab, list(ids)), iterations=1)
    if bg.mean() < 0.15:                                    # busy background -> can't cut, use as is
        return im.convert("RGBA")
    fg = ndimage.binary_fill_holes(~bg)
    alpha = Image.fromarray((fg * 255).astype(np.uint8), "L").filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.0))
    out = im.convert("RGBA"); out.putalpha(alpha)
    out.save(cache)
    return out

def chart_layer(W, H, box, seed=11, pattern="crash", label=None):
    """TradingView-style dark chart screen: grid, OHLC candles with wicks, volume, price scale, last-price tag.
    pattern: 'crash' (support toota, girta market) | 'shakeout' (dip pe panic exit, phir rally to target)."""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    x0, y0, x1, y1 = box
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0 + 8, y0 + 14, x1 + 8, y1 + 14), 18, fill=(0, 0, 0, 170))
    lay.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle(box, 18, fill=(12, 14, 22, 236), outline=(255, 255, 255, 40), width=2)
    mono = ImageFont.truetype(os.path.join(r"C:\Windows\Fonts", "consola.ttf"), 15)
    bold = ImageFont.truetype(os.path.join(r"C:\Windows\Fonts", "arialbd.ttf"), 17)
    GREEN, RED = (38, 166, 154, 255), (239, 83, 80, 255)
    # price series: grind up -> distribution top -> breakdown crash
    rnd = random.Random(seed)
    o, bars = 24600.0, []
    n = 40
    for i in range(n):
        if pattern == "chop":       # sideways range: mean-reverting noise
            drift = (24600.0 - o) * 0.35
        elif pattern == "recovery":   # flat -> crash -> slow staircase comeback
            drift = 3 if i < 9 else (-75 if i in (9, 10, 11) else (0 if i < 15 else 16))
        elif pattern == "shakeout":   # base -> sharp stop-hunt dip -> strong rally
            drift = 4 if i < 21 else (-60 if i in (22, 23, 24) else (40 if i > 25 else 0))
            if i == 25:
                drift = 140                                 # the reversal candle
        else:
            drift = 10 if i < 14 else (0 if i < 20 else -30)
            if i == 21:
                drift = -170                                # the breakdown candle
        c = o + drift + rnd.gauss(0, 22 if pattern == "shakeout" else 28)
        h = max(o, c) + abs(rnd.gauss(0, 18)); l = min(o, c) - abs(rnd.gauss(0, 18))
        if pattern == "shakeout" and i == 24:
            l -= 70                                         # long wick = stop hunt
        big = (24, 25) if pattern == "shakeout" else (21, 22)
        bars.append((o, h, l, c, abs(c - o) * (3 if i in big else 1) + rnd.uniform(8, 40)))
        o = c + rnd.gauss(0, 4)
    hi, lo = max(b[1] for b in bars), min(b[2] for b in bars)
    hi, lo = hi + (hi - lo) * .06, lo - (hi - lo) * .04
    scale_w, pad, top = 78, 16, y0 + 48
    vol_h = int((y1 - y0) * .16)
    cx0, cx1, cy1 = x0 + pad, x1 - scale_w, y1 - vol_h - 14
    Y = lambda p: top + (hi - p) / (hi - lo) * (cy1 - top)
    for k in range(7):                                      # grid + price scale
        gy = top + k * (cy1 - top) / 6
        d.line((cx0, gy, cx1, gy), fill=(255, 255, 255, 18), width=1)
        price = hi - k * (hi - lo) / 6
        d.text((cx1 + 10, gy - 8), f"{price:,.0f}", font=mono, fill=(170, 178, 196, 255))
    for k in range(9):
        gx = cx0 + k * (cx1 - cx0) / 8
        d.line((gx, top, gx, y1 - 10), fill=(255, 255, 255, 14), width=1)
    step = (cx1 - cx0) / n
    bw = max(int(step * .62), 3)
    vmax = max(b[4] for b in bars)
    for i, (o_, h_, l_, c_, v_) in enumerate(bars):
        cx = cx0 + step * (i + .5)
        col = GREEN if c_ >= o_ else RED
        d.line((cx, Y(h_), cx, Y(l_)), fill=col, width=2)
        t_, b_ = sorted((Y(o_), Y(c_)))
        d.rectangle((cx - bw / 2, t_, cx + bw / 2, max(b_, t_ + 2)), fill=col)
        vh = v_ / vmax * vol_h
        d.rectangle((cx - bw / 2, y1 - 12 - vh, cx + bw / 2, y1 - 12), fill=col[:3] + (110,))
    last = bars[-1][3]
    big_font = ImageFont.truetype(os.path.join(r"C:\Windows\Fonts", "impact.ttf"), 30)
    if pattern == "recovery":
        low_i = min(range(n), key=lambda i: bars[i][2])
        lx, ly = cx0 + step * (low_i + .5), Y(bars[low_i][2])
        d.text((lx - 40, ly + 14), "−30%", font=big_font, fill=(255, 90, 90, 255))
        pts = [(cx0 + step * (i + .5), Y(bars[i][3])) for i in range(low_i, n)]
        d.line(pts, fill=(46, 219, 122, 200), width=4)
        d.text((cx0 + step * 26, Y(bars[-1][3]) - 44), "COMEBACK", font=big_font, fill=(46, 219, 122, 255))
        tag = GREEN
    elif pattern == "chop":
        for j, i in enumerate(range(3, n - 2, 2)):          # a trade marker on every other candle
            o_, h_, l_, c_, _ = bars[i]
            buy = j % 2 == 0
            mx_, my_ = cx0 + step * (i + .5), (Y(h_) - 16 if buy else Y(l_) + 16)
            d.ellipse((mx_ - 9, my_ - 9, mx_ + 9, my_ + 9), fill=(45, 212, 191, 255) if buy else (255, 122, 69, 255))
            d.text((mx_ - 5, my_ - 9), "B" if buy else "S", font=bold, fill=(6, 18, 28, 255))
        cnt = len(range(3, n - 2, 2))
        lab = f"{cnt} TRADES · P&L −" if label is None else label
        tw = d.textlength(lab, font=big_font) if lab else 0
        if lab:
            d.rounded_rectangle((cx0 + 6, y1 - vol_h - 70, cx0 + tw + 30, y1 - vol_h - 26), 8, fill=(40, 6, 10, 235), outline=(255, 70, 70, 255), width=2)
            d.text((cx0 + 16, y1 - vol_h - 68), lab, font=big_font, fill=(255, 90, 90, 255))
        tag = RED
    elif pattern == "shakeout":
        low_i = min(range(n), key=lambda i: bars[i][2])
        lo_p = bars[low_i][2]
        lx, ly = cx0 + step * (low_i + .5), Y(lo_p)
        d.ellipse((lx - 16, ly - 16, lx + 16, ly + 16), outline=(255, 70, 70, 255), width=4)
        so_lab = "PANIC EXIT X" if label is None else label
        tw = d.textlength(so_lab, font=big_font)
        bx, by = lx - tw - 10, ly - 88
        d.rounded_rectangle((bx - 10, by - 4, bx + tw + 10, by + 40), 8, fill=(40, 6, 10, 235), outline=(255, 70, 70, 255), width=2)
        d.text((bx, by), so_lab, font=big_font, fill=(255, 90, 90, 255))
        d.line((bx + tw + 4, by + 40, lx - 10, ly - 14), fill=(255, 70, 70, 255), width=3)
        tgt = max(b[1] for b in bars)
        for xx in range(int(cx0 + step * 18), int(cx1), 14):
            d.line((xx, Y(tgt), xx + 7, Y(tgt)), fill=(46, 219, 122, 220), width=2)
        d.text((cx0 + step * 19, Y(tgt) + 6), "TARGET", font=big_font, fill=(46, 219, 122, 255))
        tag = GREEN
    else:   # broken support line
        sup = min(b[2] for b in bars[14:21])
        for xx in range(int(cx0), int(cx1), 14):
            d.line((xx, Y(sup), xx + 7, Y(sup)), fill=(245, 196, 60, 200), width=2)
        d.text((cx0 + step * 22, Y(sup) - 26), "SUPPORT TOOTA", font=bold, fill=(245, 196, 60, 255))
        tag = RED
    d.line((cx0, Y(last), cx1, Y(last)), fill=tag[:3] + (150,), width=1)
    d.rectangle((cx1 + 2, Y(last) - 13, x1 - 6, Y(last) + 13), fill=tag)
    d.text((cx1 + 8, Y(last) - 9), f"{last:,.0f}", font=mono, fill=(255, 255, 255, 255))
    # header like a real terminal
    d.ellipse((x0 + 18, y0 + 18, x0 + 30, y0 + 30), fill=tag)
    d.text((x0 + 40, y0 + 13), "NIFTY 50 · 5m", font=bold, fill=(230, 234, 242, 255))
    chg = (last - bars[0][0]) / bars[0][0] * 100
    d.text((x0 + 190, y0 + 13), f"{last:,.2f}  {chg:+.2f}%", font=bold, fill=tag)
    return lay

def make_thumbnail(theme=None, out_name="thumbnail.jpg"):
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    F = lambda n, s: ImageFont.truetype(os.path.join(r"C:\Windows\Fonts", n), s)
    W, H = 1280, 720
    theme = theme or EP.get("thumb_theme", "red")
    th = THUMB_THEMES[theme]
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.clip(np.sqrt(((xx - 900) / 900.0) ** 2 + ((yy - 330) / 620.0) ** 2), 0, 1)[..., None]
    c0, c1 = np.array(th["bg"][0], float), np.array(th["bg"][1], float)
    img = Image.fromarray((c0 * (1 - r) + c1 * r).astype("uint8"), "RGB").convert("RGBA")
    photo = find_photo() if EP.get("thumb_photo", True) else None   # faceless episode: chart fills the right side
    # real-looking chart screen, tilted slightly for depth
    TH = {"big": "93%", "line1": "TRADERS LOSS", "line2": "KYUN KARTE HAIN?", "badge": "SEBI DATA", "chart": "crash", **EP.get("thumb", {})}
    chart = chart_layer(W, H, (520, 30, 1060, 470) if photo else (720, 70, 1255, 610), pattern=TH["chart"], label=TH.get("chart_label"))
    chart = chart.rotate(-3, resample=Image.BICUBIC, center=(790, 250))
    img.alpha_composite(chart)
    if photo:
        im = cutout(photo)
        bx0, by0, bx1, by1 = im.getchannel("A").getbbox() or (0, 0, im.width, im.height)
        im = im.crop((bx0, by0, bx1, by0 + int((by1 - by0) * .58)))   # head-to-waist
        ph = int(H * .96)
        im = im.resize((int(ph * im.width / im.height), ph), Image.LANCZOS)
        padded = Image.new("RGBA", (im.width + 60, im.height + 30), (0, 0, 0, 0))
        padded.alpha_composite(im, (30, 30)); im = padded       # room for the outline/glow
        a = im.getchannel("A")
        outline = a.filter(ImageFilter.MaxFilter(15))
        glow = a.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(28))
        px_ = W - im.width + int(im.width * .10)
        g = Image.new("RGBA", im.size, (255, 210, 90, 0)); g.putalpha(glow)
        o = Image.new("RGBA", im.size, (255, 255, 255, 0)); o.putalpha(outline)
        for lay in (g, o, im):
            img.alpha_composite(lay, (max(px_, 700), H - im.height + 18))
    img = img.convert("RGB")
    d = ImageDraw.Draw(img)
    def T(xy, s, f, fill, st=8):
        d.text(xy, s, font=f, fill=fill, stroke_width=st, stroke_fill=(0, 0, 0))
    def fit(text, size, max_w):  # shrink a line until it fits the text column
        while size > 40 and d.textlength(text, font=F("impact.ttf", size)) > max_w:
            size -= 4
        return F("impact.ttf", size)
    fb = fit(TH["big"], 300, 680)
    T((40, 20), TH["big"], fb, th["num"], 10)
    y = max(d.textbbox((40, 20), TH["big"], font=fb, stroke_width=10)[3] + 18, 200)   # lines follow the big text
    f1 = fit(TH["line1"], 118, 690)
    T((48, y), TH["line1"], f1, (255, 255, 255))
    y = d.textbbox((48, y), TH["line1"], font=f1, stroke_width=8)[3] + 22
    f2 = fit(TH["line2"], 92, 690)
    T((48, min(y, 600 - f2.size)), TH["line2"], f2, (255, 255, 255) if theme == "yellow" else (255, 196, 60))
    badge = (12, 16, 34) if theme == "yellow" else (255, 196, 60)
    bw_ = d.textlength(TH["badge"], font=F("impact.ttf", 50)) + 36
    d.rounded_rectangle((48, 616, 48 + bw_, 680), 12, fill=badge)
    d.text((66, 622), TH["badge"], font=F("impact.ttf", 50), fill=(255, 214, 64) if theme == "yellow" else (10, 16, 30))
    if not photo:
        T((W - 250, 652), "CHARTYAAN", F("impact.ttf", 40), (255, 255, 255), 5)
    out = os.path.join(EPDIR, out_name)
    img.save(out, quality=93)
    return out

def make_thumbnails():
    main_t = make_thumbnail()
    for name in THUMB_THEMES:
        make_thumbnail(name, f"thumbnail_option_{name}.jpg")
    return main_t

# ---------------------------------------------------------------- your recordings (voice-only or face-cam)
FACE_EXT = (".mp4", ".mov", ".webm", ".mkv", ".m4v")

def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)

def quiet_db(path):
    """Room-noise aware silence threshold: noise floor (10th percentile of 100 ms loudness) + 6 dB."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    n = len(x) // 1600
    if n < 10:
        return -38.0
    db = 20 * np.log10(np.sqrt((x[: n * 1600].reshape(n, 1600) ** 2).mean(1)) + 1e-9)
    return float(min(max(np.percentile(db, 10) + 6, -50), -24))

def speech_span(path):
    """(first_speech, last_speech) seconds using ffmpeg silencedetect (threshold adapted to your room noise)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", f"silencedetect=noise={quiet_db(path):.1f}dB:d=0.35", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="ignore")
    total = bv.probe(path)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    first = ends[0] if starts and starts[0] < 0.05 and ends else 0.0
    last = starts[-1] if starts and (len(ends) < len(starts) or ends[-1] >= total - 0.05) else total
    return first, max(last, first + 0.5)

def speech_words(text, path, dur):
    """Caption timings for YOUR recording: script words spread only over the parts where you actually speak
    (pauses are skipped), so captions + big words stay in sync much better than an even spread."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", f"silencedetect=noise={quiet_db(path):.1f}dB:d=0.28", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="ignore")
    sil = list(zip([float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)],
                   [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)] + [dur]))
    voiced, t = [], 0.0
    for a, b in sil:
        if a - t > 0.05:
            voiced.append((t, a))
        t = b
    if dur - t > 0.05:
        voiced.append((t, dur))
    if not voiced:
        return bv.even_words(text, dur)
    ws = text.replace("—", " ").split()
    total_chars = sum(len(w) + 1 for w in ws) or 1
    total_voiced = sum(b - a for a, b in voiced)
    out, seg, pos = [], 0, voiced[0][0]
    for w in ws:
        need = total_voiced * (len(w) + 1) / total_chars
        start = pos
        while need > 1e-6 and seg < len(voiced):
            room = voiced[seg][1] - pos
            if need <= room:
                pos += need; need = 0
            else:
                need -= room; seg += 1
                if seg < len(voiced):
                    pos = voiced[seg][0]
                    if pos - start > 0.6:          # word belongs after the pause
                        start = pos
        out.append({"t": w.strip(".,!?"), "s": start, "e": max(pos - 0.02, start + 0.08)})
    return out

def facecam_for(sid):
    d = os.path.join(EPDIR, "facecam")
    if not os.path.isdir(d):
        return None
    for f in sorted(os.listdir(d)):
        if os.path.splitext(f)[1].lower() in FACE_EXT and _norm(f) == _norm(sid):
            return os.path.join(d, f)
    ids = {_norm(x["id"]) for x in EP["scenes"]}
    for f in sorted(os.listdir(d)):   # forgiving: 'scene- rule.mp4' -> rules (only if no other scene fits better)
        n = _norm(f)
        if (os.path.splitext(f)[1].lower() in FACE_EXT and n not in ids and len(n) >= 3
                and _norm(sid).startswith(n) and not n.startswith("full")):
            return os.path.join(d, f)
    return None

def prepare_facecam(sid, src):
    """Trim silence at both ends, fit to 1920x1080 (phone/vertical video gets a blurred fill), extract clean audio.
    Video and audio are cut from the same range, so lip-sync stays exact."""
    os.makedirs(os.path.join(ENG, "assets", "facecam"), exist_ok=True)
    v_rel = f"assets/facecam/{slug}-{sid}.mp4"
    a_rel = f"assets/voice/{slug}-{sid}-face.mp3"
    v_out, a_out = os.path.join(ENG, v_rel), os.path.join(ENG, a_rel)
    stamp = v_out + ".src"
    key = f"{src}:{os.path.getmtime(src)}"
    if not (os.path.exists(v_out) and os.path.exists(a_out) and os.path.exists(stamp) and open(stamp).read() == key):
        print("  face-cam ->", sid)
        a, b = speech_span(src)
        ss, to = max(a - 0.2, 0), b + 0.3
        _ff("-ss", f"{ss:.3f}", "-to", f"{to:.3f}", "-i", src,
            "-filter_complex", "[0:v]split[a][b];[a]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=40:2,eq=brightness=-0.12[bg];"
                               "[b]scale=1920:1080:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p[v]",
            "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", v_out)
        _ff("-ss", f"{ss:.3f}", "-to", f"{to:.3f}", "-i", src, "-vn", "-af", "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "48000", "-ac", "2", "-b:a", "192k", a_out)
        open(stamp, "w").write(key)
    dur = min(bv.probe(a_out), bv.probe(v_out))
    return v_rel, a_rel, dur

FACE = {}  # sid -> (video_rel, duration, words) for this build
AVATAR = set()  # scenes whose "face" is a generated talking photo (bubble only, never full screen)
SADTALKER = os.path.join(ROOT, "_ai", "SadTalker")

def avatar_enabled():
    """Photo-avatar for voice-only scenes: needs SadTalker installed (_ai/SadTalker) and a photo.
    Off with episode.json "avatar": false, or `--no-avatar` for quick preview builds."""
    return (EP.get("avatar", True) and "--no-avatar" not in sys.argv and find_photo() is not None
            and os.path.exists(os.path.join(SADTALKER, ".venv", "Scripts", "python.exe")))

def avatar_source():
    """Square head-and-shoulders crop of your photo (white background) for SadTalker."""
    from PIL import Image
    out = os.path.join(ENG, "assets", "avatar", "source.jpg")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    photo = find_photo()
    if os.path.exists(out) and os.path.getmtime(out) > os.path.getmtime(photo):
        return out
    im = cutout(photo)
    bx0, by0, bx1, by1 = im.getchannel("A").getbbox() or (0, 0, im.width, im.height)
    side = int((bx1 - bx0) * 0.86)
    cx = (bx0 + bx1) // 2
    top = max(by0 - int(side * 0.08), 0)
    flat = Image.new("RGB", im.size, (255, 255, 255))
    flat.paste(im.convert("RGB"), (0, 0), im.getchannel("A"))
    flat.crop((cx - side // 2, top, cx + side // 2, top + side)).resize((768, 768), Image.LANCZOS).save(out, quality=95)
    return out

def make_avatar(sid, audio_path):
    """Your photo talking with your recorded voice (SadTalker on the GPU, ~25x real time). Cached per audio file."""
    rel = f"assets/avatar/{slug}-{sid}.mp4"
    out = os.path.join(ENG, rel)
    stamp = out + ".src"
    import hashlib
    key = hashlib.md5(open(audio_path, "rb").read()).hexdigest() + f":{EP.get('avatar_expression', 1.8)}:v2"   # content, not file time
    if os.path.exists(out) and os.path.exists(stamp) and open(stamp).read() == key:
        return rel
    print(f"  photo-avatar -> {sid} (SadTalker, kuch minute lagenge)")
    tmp = os.path.join(ENG, "assets", "avatar", f"_tmp_{slug}_{sid}")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    wav = os.path.join(tmp, "voice.wav")
    _ff("-i", audio_path, "-ac", "1", "-ar", "16000", wav)
    r = subprocess.run([os.path.join(SADTALKER, ".venv", "Scripts", "python.exe"), "inference.py",
                        "--driven_audio", wav, "--source_image", avatar_source(), "--result_dir", tmp,
                        "--preprocess", "crop", "--expression_scale", str(EP.get("avatar_expression", 1.8)),
                        "--pose_style", "12", "--enhancer", "gfpgan", "--size", "256"],
                       cwd=SADTALKER, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    vids = [os.path.join(dp, f) for dp, _, fs in os.walk(tmp) for f in fs if f.endswith(".mp4")]
    if not vids:
        print("  photo-avatar FAILED for", sid, (r.stderr or "")[-1500:])
        return None
    _ff("-i", max(vids, key=os.path.getmtime), "-an", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", out)
    open(stamp, "w").write(key)
    shutil.rmtree(tmp, ignore_errors=True)
    return rel

def get_voice(sc):
    """Face-cam recording > voice-only recording > AI voice. Returns (src, dur, words)."""
    sid = sc["id"]
    cam = facecam_for(sid) if sc["type"] != "brand" else None
    if cam:
        v_rel, a_rel, dur = prepare_facecam(sid, cam)
        words = speech_words(sc["vo"], os.path.join(ENG, a_rel), dur)
        FACE[sid] = (v_rel, dur, words)
        return a_rel, dur, words
    src, dur, words = bv.voice_for(f"{slug}-{sid}", sc["vo"])
    stamp = os.path.join(bv.VOICE, f"{slug}-{sid}.mp3.src")
    if os.path.exists(stamp) and open(stamp).read().startswith("user:"):
        words = speech_words(sc["vo"], os.path.join(ENG, src), dur)
        if sc["type"] != "brand" and avatar_enabled():   # voice only -> talking photo in the bubble
            v_rel = make_avatar(sid, os.path.join(ENG, src))
            if v_rel:
                FACE[sid] = (v_rel, dur, words)
                AVATAR.add(sid)
    else:  # AI voice splits 'F&O' into 'F', 'O' -> join back for the captions
        merged = []
        for w in words:
            if merged and f'{merged[-1]["t"]}&{w["t"]}' in sc["vo"]:
                merged[-1] = {**merged[-1], "t": f'{merged[-1]["t"]}&{w["t"]}', "e": w["e"]}
            else:
                merged.append(dict(w))
        words = merged
    return src, dur, words

def has_broll(sid):
    if sid in EP.get("skip_images", []):
        return False
    d = os.path.join(EPDIR, "images")
    names = [_norm(f) for f in os.listdir(d)] if os.path.isdir(d) else []
    want = _norm(sid)
    ids = {_norm(x["id"]) for x in EP["scenes"]}
    return any(n == want or (n not in ids and len(n) >= 4 and (want.startswith(n) or n.startswith(want))) for n in names)

BUBBLE_POS = {"rules": "right:24px;top:84px;transform-origin:100% 0;zoom:.82", "compare": "right:60px;top:110px",
              "checklist": "right:60px;bottom:110px;transform-origin:100% 100%;zoom:.82",
              "stat": "right:40px;bottom:120px;transform-origin:100% 100%;zoom:.82"}

def _bubble(sid, v_rel, start, dur, media_start=0.0, cls="fc-pip", stype=""):
    square = sid in AVATAR   # talking-photo clip is a square face close-up
    pos = BUBBLE_POS.get(stype, "right:70px;bottom:190px")
    return (f'<div class="{cls}" style="position:absolute;{pos};width:330px;height:330px;border-radius:50%;overflow:hidden;'
            'border:6px solid #F5B841;box-shadow:0 18px 60px rgba(0,0,0,.6);opacity:0" data-layout-ignore>'
            f'<video id="fc-{sid}-{cls}" class="clip" src="{v_rel}" data-start="{start:.2f}" data-duration="{dur:.2f}" data-media-start="{media_start:.2f}" muted playsinline '
            + ('style="position:absolute;left:0;top:0;width:330px;height:330px;object-fit:cover;transform:scale(1.08)"></video></div>' if square else
               'style="position:absolute;left:-150px;top:0;width:630px;height:354px;object-fit:cover;transform:scale(1.05)"></video></div>'))

def facecam_layers(sid, sc):
    """Returns (under_html, top_html, js).
    Statement scene: your face full screen; if the scene also has an AI image/video, at a word break near the middle
    it cuts to that b-roll and you continue in the round bubble. Graphic scenes: bubble all the way."""
    if sid not in FACE:
        return "", "", ""
    v_rel, vd, words = FACE[sid]
    lead = PAD_IN
    if sc["type"] != "statement" or sid in AVATAR:   # graphics scenes and photo-avatar: bubble only
        js = f'tl.fromTo(S(".fc-pip"), {{scale:.6, opacity:0}}, {{scale:1, opacity:1, duration:.5, ease:"back.out(1.6)"}}, {lead - 0.2:.2f});\n'
        js += f'tl.to(S(".fc-pip"), {{opacity:0, scale:.8, duration:.3}}, {lead + vd - 0.05:.2f});\n'
        return "", _bubble(sid, v_rel, lead, vd, stype=sc["type"]), js
    split = vd
    if has_broll(sid) and vd > 8:
        starts = [w["s"] for w in words if 0.35 * vd < w["s"] < 0.65 * vd]
        split = min(starts, key=lambda s: abs(s - vd * 0.5)) if starts else vd * 0.5
    under = (f'<div class="fc-full" data-layout-ignore style="position:absolute;inset:0">'
             f'<video id="fc-{sid}" class="clip" src="{v_rel}" data-start="{lead:.2f}" data-duration="{split:.2f}" muted playsinline '
             'style="position:absolute;left:0;top:0;width:1920px;height:1080px;object-fit:cover"></video>'
             '<div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(2,6,18,.15),rgba(2,6,18,0) 35%,rgba(2,6,18,.25) 55%,rgba(2,6,18,.85))"></div></div>')
    js = f'tl.fromTo(S(".fc-full"), {{scale:1.04}}, {{scale:1, duration:{max(split, 0.5):.2f}, ease:"none"}}, {lead:.2f});\n'
    top = ""
    if split < vd:
        t = lead + split
        js += f'tl.to(S(".fc-full"), {{opacity:0, duration:.3, ease:"power1.in"}}, {t - 0.3:.2f});\n'
        top = _bubble(sid, v_rel, t, vd - split, split)
        js += f'tl.fromTo(S(".fc-pip"), {{scale:.6, opacity:0}}, {{scale:1, opacity:1, duration:.45, ease:"back.out(1.6)"}}, {t - 0.25:.2f});\n'
        js += f'tl.to(S(".fc-pip"), {{opacity:0, scale:.8, duration:.3}}, {lead + vd - 0.05:.2f});\n'
    return under, top, js

def inject_facecam(sid, sc, html_doc):
    """Full-screen face goes right above the backdrop (under the words); the bubble goes on top of everything."""
    under, top, js = facecam_layers(sid, sc)
    if not (under or top):
        return html_doc
    if under:
        anchor = f'<div id="{sid}-wrap" class="wrap">\n'
        i = html_doc.index(anchor) + len(anchor)
        cut = min(x for x in (html_doc.find('<div class="bt', i), html_doc.find('<div class="op"', i)) if x != -1)
        html_doc = html_doc[:cut] + under + html_doc[cut:]
    if top:
        end = html_doc.index("\n</div>\n</div>\n<script>")
        html_doc = html_doc[:end] + top + html_doc[end:]
    return html_doc.replace("window.__timelines[", js + "window.__timelines[", 1) if js else html_doc

# ---------------------------------------------------------------- assemble
def main():
    for f in os.listdir(COMP):
        if f.endswith(".html"):
            os.remove(os.path.join(COMP, f))
    # one long recording (facecam/full.mp4 or voice_user/full.m4a) -> split into scene clips first
    split_py = os.path.join(ROOT, "tools", "split_recording.py")
    for sub in ("facecam", "voice_user"):
        dd = os.path.join(EPDIR, sub)
        full = next((os.path.join(dd, f) for f in sorted(os.listdir(dd)) if f.lower().startswith("full")), None)
        if full:
            first = next(s["id"] for s in EP["scenes"] if s["type"] != "brand")
            done = [os.path.join(dd, f) for f in os.listdir(dd) if _norm(f) == _norm(first)]
            if not done or os.path.getmtime(done[0]) < os.path.getmtime(full):
                subprocess.run([sys.executable, split_py, slug, full], check=True)
    # user recordings: motivation/<ep>/voice_user/<scene>.ext -> engine voice_user/<ep>-<scene>.ext
    ids_by_norm = {_norm(s["id"]): s["id"] for s in EP["scenes"]}
    for f in os.listdir(os.path.join(EPDIR, "voice_user")):
        sid_ = ids_by_norm.get(_norm(f))  # 'scene- cold.mp3' -> cold ; 'full.m4a' is skipped
        if sid_:
            shutil.copyfile(os.path.join(EPDIR, "voice_user", f),
                            os.path.join(bv.VOICE_USER, f"{slug}-{sid_}{os.path.splitext(f)[1].lower()}"))
    t, hosts, audios, times, caps = 0.0, [], [], {}, []
    for sc in EP["scenes"]:
        sid = sc["id"]
        src, vd, words = get_voice(sc)
        lead = bv.BRAND_VO_DELAY if sc["type"] == "brand" else PAD_IN
        dur = round(lead + vd + (EP.get("tail_pad", PAD_OUT + 0.6) if sc["type"] != "brand" else PAD_OUT), 2)
        open(os.path.join(COMP, sid + ".html"), "w", encoding="utf-8").write(inject_facecam(sid, sc, TYPES[sc["type"]](sid, dur, words, sc)))
        hosts.append(f'<div id="{sid}" class="clip" data-composition-id="{sid}" data-composition-src="compositions/{sid}.html" data-start="{t:.2f}" data-duration="{dur:.2f}" data-track-index="1" data-track-kind="graphics" data-width="1920" data-height="1080" style="z-index:2"></div>')
        audios.append(f'<audio id="vo-{sid}" class="clip" src="{src}" data-start="{t+lead:.2f}" data-duration="{vd:.2f}" data-track-index="3" data-volume="1"></audio>')
        if sc["type"] != "brand":
            caps += bv.make_groups(words, t + lead)
        times[sid] = (t, dur)
        t += dur
    total = round(t, 2)
    # sound design (self-made SFX from tools/make_sfx.py): whoosh on every cut, boom on big moments, riser into the logo
    sfx_dir = os.path.join(ENG, "assets", "sfx")
    if not os.path.exists(os.path.join(sfx_dir, "whoosh.wav")):
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "make_sfx.py")], check=True)
    sfx = []
    def S_(name, at, dur, vol, track):
        sfx.append(f'<audio id="sfx-{name}-{len(sfx)}" class="clip" src="assets/sfx/{name}.wav" data-start="{max(at, 0):.2f}" data-duration="{dur:.2f}" data-track-index="{track}" data-volume="{vol}"></audio>')
    for i, sc in enumerate(EP["scenes"]):
        st, _ = times[sc["id"]]
        if sc["type"] == "brand":
            S_("riser", st + 2.9 - 2.6, 2.6, 0.30, 9)
            S_("impact", st + 2.9, 2.2, 0.55, 8)
            continue
        if i > 0:
            S_("whoosh", st - 0.4, 0.75, 0.22, 7)
        if sc["type"] in ("stat", "spiral", "math", "compare", "chart", "checklist", "strikes") or sc["id"] in ("cold", "turn"):
            S_("impact", st + 0.05, 2.2, 0.38, 8)
    open(os.path.join(COMP, "bgfx.html"), "w", encoding="utf-8").write(bv.s_bgfx("bgfx", total))
    open(os.path.join(COMP, "chrome.html"), "w", encoding="utf-8").write(t_chrome("chrome", total))
    cap_html = bv.s_captions("captions", total, caps).replace("bottom:78px", "bottom:84px")
    open(os.path.join(COMP, "captions.html"), "w", encoding="utf-8").write(cap_html)
    music, mt, k = [], 0.0, 0
    tracks = sorted(f for f in os.listdir(bv.MUSIC) if f.lower().endswith((".mp3", ".wav", ".m4a")))
    def music_gain(path, target=EP.get("music_lufs", -29.0)):
        """Volume that puts this track at `target` LUFS (voice sits at -16), whatever loudness it was mastered at."""
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="ignore")
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
        return round(min(1.0, 10 ** ((target - float(m[-1])) / 20)), 3) if m else 0.16
    gains = {f: music_gain(os.path.join(bv.MUSIC, f)) for f in tracks}
    while tracks and mt < total:
        f = tracks[k % len(tracks)]
        md = min(bv.probe(os.path.join(bv.MUSIC, f)), total - mt)
        music.append(f'<audio id="music-{k}" class="clip" src="assets/music/{f}" data-start="{mt:.2f}" data-duration="{md:.2f}" data-track-index="4" data-volume="{gains[f]}" data-fade-in="2" data-fade-out="{3 if mt + md >= total - 0.01 else 1.5}"></audio>')
        mt += md; k += 1
    host = lambda i, z, kind="graphics": f'<div id="{i}" class="clip" data-composition-id="{i}" data-composition-src="compositions/{i}.html" data-start="0" data-duration="{total:.2f}" data-track-index="{z}" data-track-kind="{kind}" data-width="1920" data-height="1080" style="z-index:{z}"></div>'
    index = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>*{{margin:0;padding:0;box-sizing:border-box}}html,body{{margin:0;width:1920px;height:1080px;overflow:hidden;background:#050B18}}</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total:.2f}" data-width="1920" data-height="1080">
{host("bgfx", 0)}
{chr(10).join(hosts)}
{host("chrome", 5)}
{host("captions", 6, "captions")}
{chr(10).join(audios)}
{chr(10).join(music)}
{chr(10).join(sfx)}
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
window.__timelines["main"] = tl;
</script>
</body>
</html>
"""
    open(os.path.join(ENG, "index.html"), "w", encoding="utf-8").write(index)
    json.dump(times, open(os.path.join(EPDIR, "scene_times.json"), "w"), indent=1)
    if not EP.get("daily"):
        write_docs(times)
    thumb = make_thumbnails() if not EP.get("daily") else "(daily: build_daily.py)"
    print(f"EP {EP['ep']:02d}: {len(EP['scenes'])} scenes · {len(caps)} caption groups · {int(total)//60}:{int(total)%60:02d} · music tracks: {len(tracks)} · thumbnail: {thumb}")
    if "--render" in sys.argv:
        out = os.path.join(EPDIR, EP.get("out_name", f"Chartyaan_EP{EP['ep']:02d}.mp4"))
        subprocess.run(f'npx hyperframes render -q delivery -o "{out}"', cwd=ENG, shell=True, check=True)
        print("Rendered:", out)

if __name__ == "__main__":
    main()
