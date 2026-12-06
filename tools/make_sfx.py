"""
Chartyaan SFX — 100% khud banaye (synthesized) sound effects. Koi download / licence ki zaroorat nahi.

  python tools/make_sfx.py      -> motivation-engine/assets/sfx/*.wav

whoosh  : scene transition (filtered noise sweep)
impact  : cinematic boom (sub drop + thump)
riser   : tension build before the intro (rising noise + tone)
tick    : soft UI tick (counters / rules)
"""
import os, wave
import numpy as np

SR = 48000
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "motivation-engine", "assets", "sfx")
rng = np.random.default_rng(7)

def save(name, x, peak=0.89):
    x = np.asarray(x, dtype=np.float64)
    x = x / (np.max(np.abs(x)) + 1e-9) * peak
    st = np.stack([x, x], axis=1)
    os.makedirs(OUT, exist_ok=True)
    with wave.open(os.path.join(OUT, name + ".wav"), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((st * 32767).astype("<i2").tobytes())

def sweep_filter(noise, f0, f1, q=1.4):
    """Time-varying band-pass (state-variable filter) sweeping f0 -> f1 (log)."""
    n = len(noise)
    fc = np.exp(np.linspace(np.log(f0), np.log(f1), n))
    low = band = 0.0
    out = np.empty(n)
    damp = 1.0 / q
    for i in range(n):
        f = 2 * np.sin(np.pi * fc[i] / SR)
        high = noise[i] - low - damp * band
        band += f * high
        low += f * band
        out[i] = band
    return out

def env(n, a, r, curve=2.0):
    t = np.linspace(0, 1, n)
    e = np.minimum(t / a, 1.0) if a > 0 else np.ones(n)
    tail = np.clip((1 - t) / r, 0, 1) ** curve
    return e * tail

def whoosh(d=0.75):
    n = int(SR * d)
    x = sweep_filter(rng.standard_normal(n), 250, 3800, 1.2) * 0.7 + sweep_filter(rng.standard_normal(n), 120, 900, 0.9) * 0.5
    t = np.linspace(0, 1, n)
    e = np.exp(-((t - 0.55) / 0.22) ** 2)  # swell in the middle
    return x * e

def impact(d=2.2):
    n = int(SR * d)
    t = np.arange(n) / SR
    f = 30 + 70 * np.exp(-t * 9)                       # pitch drop
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.4)
    thump = rng.standard_normal(n) * np.exp(-t * 38)
    thump = np.convolve(thump, np.ones(24) / 24, mode="same")
    tail = sweep_filter(rng.standard_normal(n), 900, 140, 0.8) * np.exp(-t * 3.2) * 0.25
    return sub * 1.0 + thump * 0.9 + tail

def riser(d=2.6):
    n = int(SR * d)
    t = np.arange(n) / SR
    noise = sweep_filter(rng.standard_normal(n), 200, 6000, 1.6)
    f = 110 * 2 ** (t / d * 2)                          # two octaves up
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.35 + np.sin(2 * np.pi * np.cumsum(f * 1.5) / SR) * 0.15
    e = (t / d) ** 2.2
    e[-int(SR * 0.04):] *= np.linspace(1, 0, int(SR * 0.04))
    return (noise + tone) * e

def tick(d=0.12):
    n = int(SR * d)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * 2400 * t) * 0.6 + np.sin(2 * np.pi * 1200 * t) * 0.4) * np.exp(-t * 60)

if __name__ == "__main__":
    save("whoosh", whoosh())
    save("impact", impact())
    save("riser", riser())
    save("tick", tick(), 0.6)
    print("SFX ready in", OUT, os.listdir(OUT))
