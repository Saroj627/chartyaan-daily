"""
Ek hi lambi recording (poori script, intro chhod ke) -> har scene ki alag clip.

  python tools/split_recording.py ep001                 # motivation/ep001/facecam/full.mp4 (ya FULL*.mp4/.mov) dhoondhta hai
  python tools/split_recording.py ep001 path\\to\\video.mp4

Kaise kaatta hai: har scene ke baad aap ~3 second chup rehte ho. Script me jitne scenes hain (brand/intro chhod ke),
utne hisse banane ke liye recording ke sabse lambe pauses chune jaate hain, aur har pause ke beech me cut lagta hai.
Har cut ka time aur har hissa script ki expected length se kitna match karta hai, ye bhi print hota hai.
Output: motivation/<ep>/facecam/<scene-id>.mp4  (builder inhe apne aap use karta hai).
Sirf awaaz (mp3/m4a/wav) di to output voice_user/<scene-id>.m4a me jaata hai.
"""
import json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".3gp")
AUD = (".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus")

def probe(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).decode().strip())

def quiet_db(path):
    """Silence threshold adapted to the room: noise floor (10th percentile of 100 ms loudness) + 6 dB."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    n = len(x) // 1600
    db = 20 * np.log10(np.sqrt((x[: n * 1600].reshape(n, 1600) ** 2).mean(1)) + 1e-9)
    return float(min(max(np.percentile(db, 10) + 6, -50), -24))

def quiet_runs(path, min_d, thr=None, win=0.05):
    """Pauses from the loudness envelope (RMS per 50 ms) — robust to fan/AC hiss, unlike per-sample silencedetect."""
    import numpy as np
    thr = quiet_db(path) if thr is None else thr
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    w = int(16000 * win)
    n = len(x) // w
    db = 20 * np.log10(np.sqrt((x[: n * w].reshape(n, w) ** 2).mean(1)) + 1e-9)
    q = db < thr
    runs, i = [], 0
    while i < n:
        if q[i]:
            j = i
            while j < n and q[j]:
                j += 1
            if (j - i) * win >= min_d:
                runs.append((i * win, j * win))
            i = j
        else:
            i += 1
    return runs

def silences(path, min_d=1.2):
    thr = quiet_db(path)
    print(f"Silence threshold: {thr:.1f} dB (room noise ke hisaab se)")
    sil = quiet_runs(path, min_d, thr)
    merged = []  # a click/breath < 0.35 s inside one long pause -> still one pause
    for a, b in sil:
        if merged and a - merged[-1][1] < 0.35:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged

def choose_cuts(cands, n, start, end, edited, exp_len, bonus=0.5):
    """Pick n-1 pauses (in order) so every scene's length matches the script best (relative error),
    with a bonus for longer pauses (scene breaks are usually the longer ones). Dynamic programming."""
    mids = [(a + b) / 2 for a, b in cands]
    em = [edited(x) for x in mids]
    plen = [min(b - a, 4.0) for a, b in cands]
    m, INF = len(mids), float("inf")
    seg = lambda a, b, k: abs((b - a) - exp_len[k]) / exp_len[k]
    dp = [[INF] * m for _ in range(n - 1)]
    back = [[-1] * m for _ in range(n - 1)]
    for j in range(m):
        dp[0][j] = seg(start, em[j], 0) - bonus * plen[j]
    for k in range(1, n - 1):
        for j in range(k, m):
            for i in range(k - 1, j):
                c = dp[k - 1][i] + seg(em[i], em[j], k) - bonus * plen[j]
                if c < dp[k][j]:
                    dp[k][j], back[k][j] = c, i
    best_j = min(range(n - 2, m), key=lambda j: dp[n - 2][j] + seg(em[j], end, n - 1))
    cuts, j = [], best_j
    for k in range(n - 2, -1, -1):
        cuts.append(mids[j]); j = back[k][j]
    return cuts[::-1]

def keep_ranges(a, b, cuts):
    """[a, b] minus the cut ranges (mistakes / retakes)."""
    out = [(a, b)]
    for c0, c1 in cuts:
        nxt = []
        for x0, x1 in out:
            if c1 <= x0 or c0 >= x1:
                nxt.append((x0, x1))
            else:
                if c0 > x0: nxt.append((x0, c0))
                if c1 < x1: nxt.append((c1, x1))
        out = nxt
    return [r for r in out if r[1] - r[0] > 0.05]

def find_full(epdir):
    for sub in ("facecam", "voice_user", ""):
        d = os.path.join(epdir, sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.lower().startswith("full") and f.lower().endswith(VID + AUD):
                return os.path.join(d, f)
    return None

def main():
    slug = next((a for a in sys.argv[1:] if not a.startswith("--")), "ep001")
    epdir = os.path.join(ROOT, "motivation", slug)
    ep = json.load(open(os.path.join(epdir, "episode.json"), encoding="utf-8"))
    pos = [a for a in sys.argv[1:] if not a.startswith("--")]
    src = pos[1] if len(pos) > 1 else find_full(epdir)
    if not src or not os.path.exists(src):
        raise SystemExit("Full recording nahi mili. Use motivation/%s/facecam/full.mp4 naam se rakho." % slug)
    scenes = [s for s in ep["scenes"] if s["type"] != "brand"]
    n = len(scenes)
    total = probe(src)
    rcuts = [tuple(c) for c in ep.get("recording_cuts", [])]  # galat takes: [[start_s, end_s], ...] full recording ke time me
    # 0.7 s minimum: some scene breaks are short breaths; the script-length match below picks the right ones
    sil = [s for s in silences(src, min_d=0.7) if not any(s[0] < c1 and s[1] > c0 for c0, c1 in rcuts)]
    lead = sil[0][1] if sil and sil[0][0] < 0.1 else 0.0
    tail = sil[-1][0] if sil and sil[-1][1] >= total - 0.1 else total
    inner = [s for s in sil if s[0] > lead + 0.5 and s[1] < tail - 0.5]
    if len(inner) < n - 1:
        raise SystemExit(f"Sirf {len(inner)} pause mile, {n - 1} chahiye. Har scene ke baad ~3 sec chup rehna zaroori hai.")
    # expected scene lengths from the script (chars ~ time) to pick the right pauses when there are extra ones
    chars = [len(s["vo"]) for s in scenes]
    edited = lambda t: t - sum(max(0.0, min(t, c1) - c0) for c0, c1 in rcuts)  # time with the mistakes removed
    speech = edited(tail) - edited(lead)
    exp_len = [speech * c / sum(chars) for c in chars]
    cands = sorted(inner, key=lambda s: s[0])
    if ep.get("recording_splits"):   # manual override: exact split times (seconds in the full recording)
        cuts = [float(x) for x in ep["recording_splits"]]
        if len(cuts) != n - 1:
            raise SystemExit(f"recording_splits me {n - 1} times chahiye, {len(cuts)} mile.")
    else:
        cuts = choose_cuts(cands, n, edited(lead), edited(tail), edited, exp_len)
    bounds = [max(lead - 0.3, 0)] + cuts + [min(tail + 0.4, total)]
    if "--dry" in sys.argv:   # just show where it would cut
        for i, sc in enumerate(scenes):
            print(f"  {sc['id']:<8} {bounds[i]:7.1f}s - {bounds[i + 1]:7.1f}s  ({bounds[i + 1] - bounds[i]:5.1f}s, script ~{exp_len[i]:4.1f}s)")
        return
    is_video = src.lower().endswith(VID)
    out_dir = os.path.join(epdir, "facecam" if is_video else "voice_user")
    os.makedirs(out_dir, exist_ok=True)
    print(f"Recording: {os.path.basename(src)} · {total:.1f}s · {n} scenes")
    for i, sc in enumerate(scenes):
        a, b = bounds[i], bounds[i + 1]
        parts = keep_ranges(a, b, rcuts)
        length = sum(y - x for x, y in parts)
        exp = exp_len[i]
        flag = "" if 0.6 < length / exp < 1.6 else "   <-- check karo (length script se bahut alag)"
        ext = ".mp4" if is_video else ".m4a"
        out = os.path.join(out_dir, sc["id"] + ext)
        if len(parts) == 1:
            if is_video:
                cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", src,
                       "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out]
            else:
                cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", src, "-vn", "-c:a", "aac", "-b:a", "192k", out]
        else:  # stitch the kept pieces (mistake removed), short audio crossfade-free join at a pause
            fc, labels = "", ""
            for k, (x0, y0) in enumerate(parts):
                if is_video:
                    fc += f"[0:v]trim={x0:.3f}:{y0:.3f},setpts=PTS-STARTPTS[v{k}];"
                    labels += f"[v{k}]"
                fc += f"[0:a]atrim={x0:.3f}:{y0:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.04,afade=t=out:st={max(y0 - x0 - 0.04, 0):.3f}:d=0.04[a{k}];"
                labels += f"[a{k}]"
            fc += labels + f"concat=n={len(parts)}:v={1 if is_video else 0}:a=1" + ("[v][a]" if is_video else "[a]")
            cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex", fc] + \
                  (["-map", "[v]", "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p"] if is_video else ["-vn"]) + \
                  ["-map", "[a]", "-c:a", "aac", "-b:a", "192k", out]
        subprocess.run(cmd, check=True)
        cut_note = f"  [galat take hataya: {', '.join(f'{c0:.1f}-{c1:.1f}s' for c0, c1 in rcuts if a < c1 and b > c0)}]" if len(parts) > 1 else ""
        print(f"  {sc['id']:<8} {a:7.1f}s - {b:7.1f}s  ({length:5.1f}s, script ~{exp:4.1f}s){flag}{cut_note}")
    print("Done ->", out_dir)

if __name__ == "__main__":
    main()
