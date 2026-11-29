"""Synthesizes the full soundtrack from scratch: score + foley + creature voice + ambience.
python audio.py out.wav [meta.json]"""
import sys, os, json, math
import numpy as np
from scipy import signal
import wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline as T

SR = 48000
DUR = T.NF / T.FPS + 1.0
N = int(SR * DUR)
rng = np.random.default_rng(3)
BPM = 96
BEAT = 60 / BPM          # 0.625 s ; bar = 2.5 s = 60 frames


def tt(n):
    return np.arange(n) / SR


def env_adsr(n, a, d, s, r):
    e = np.ones(n) * s
    A, D, R = int(a * SR), int(d * SR), int(r * SR)
    A = max(A, 1)
    e[:A] = np.linspace(0, 1, A)
    if D > 0:
        e[A:A + D] = np.linspace(1, s, len(e[A:A + D]))
    if R > 0 and R < n:
        e[-R:] *= np.linspace(1, 0, R)
    return e


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


class Mix:
    def __init__(self):
        self.buf = np.zeros((N, 2))

    def add(self, x, t0, gain=1.0, pan=0.0):
        i = int(t0 * SR)
        if i >= N or len(x) == 0:
            return
        x = x[: N - i]
        l = math.cos((pan + 1) * math.pi / 4)
        r = math.sin((pan + 1) * math.pi / 4)
        self.buf[i:i + len(x), 0] += x * gain * l
        self.buf[i:i + len(x), 1] += x * gain * r


def lp(x, fc, order=2):
    b, a = signal.butter(order, min(fc / (SR / 2), 0.99), "low")
    return signal.lfilter(b, a, x)


def hp(x, fc, order=2):
    b, a = signal.butter(order, fc / (SR / 2), "high")
    return signal.lfilter(b, a, x)


def bp(x, f0, q):
    b, a = signal.iirpeak(f0 / (SR / 2), q)
    return signal.lfilter(b, a, x)


# ------------------------------------------------------------------ instruments
def celesta(m, dur=1.6, vel=1.0):
    f = midi(m)
    n = int(SR * dur)
    t = tt(n)
    idx = 2.2 * np.exp(-t * 6)
    x = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * 3.5 * t))
    x += 0.35 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t * 4)
    x += 0.12 * np.sin(2 * np.pi * f * 4.01 * t) * np.exp(-t * 9)
    e = np.exp(-t * 2.2) * np.minimum(1, t * 400)
    return x * e * vel * 0.25


def glock(m, dur=1.2, vel=1.0):
    f = midi(m)
    n = int(SR * dur)
    t = tt(n)
    x = np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * f * 2.76 * t) * np.exp(-t * 5) + 0.2 * np.sin(2 * np.pi * f * 5.4 * t) * np.exp(-t * 12)
    return x * np.exp(-t * 3.0) * np.minimum(1, t * 800) * vel * 0.18


def pluck(m, dur=0.6, vel=1.0, bright=0.5):
    f = midi(m)
    n = int(SR * dur)
    p = int(SR / f)
    buf = rng.uniform(-1, 1, p)
    buf = lp(buf, 1500 + 4000 * bright)
    out = np.zeros(n)
    for i in range(n):
        out[i] = buf[i % p]
        buf[i % p] = 0.5 * (buf[i % p] + buf[(i + 1) % p]) * 0.996
    out = hp(out, 80)
    return out * np.minimum(1, tt(n) * 600) * vel * 0.45


def pad(ms, dur, vel=1.0, bright=1200, att=0.8, rel=1.2):
    n = int(SR * dur)
    t = tt(n)
    x = np.zeros(n)
    for m in ms:
        f = midi(m)
        for det in (-0.08, 0.0, 0.07):
            ph = rng.uniform(0, 1)
            fd = f * 2 ** (det / 12)
            x += signal.sawtooth(2 * np.pi * (fd * t + ph)) * 0.33
    x = lp(x, bright, 2)
    lfo = 1 + 0.08 * np.sin(2 * np.pi * 0.3 * t)
    return x * env_adsr(n, att, 0.5, 0.85, rel) * lfo * vel * 0.06


def bass(m, dur, vel=1.0):
    f = midi(m)
    n = int(SR * dur)
    t = tt(n)
    x = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t) + 0.1 * signal.sawtooth(2 * np.pi * f * t)
    return lp(x, 700) * env_adsr(n, 0.01, 0.2, 0.7, 0.15) * vel * 0.32


def kick_soft(vel=1.0):
    n = int(SR * 0.35)
    t = tt(n)
    f = 110 * np.exp(-t * 18) + 48
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9) * vel * 0.4


def shaker(vel=1.0):
    n = int(SR * 0.09)
    x = hp(rng.normal(0, 1, n), 6000) * np.exp(-tt(n) * 45)
    return x * vel * 0.06


# ------------------------------------------------------------------ score
CH = {  # chord tones (midi) per symbol
    "F": [53, 57, 60], "Dm": [50, 53, 57], "Bb": [46, 50, 53], "C": [48, 52, 55], "Gm": [43, 50, 55],
    "C7": [48, 52, 58], "Am": [45, 52, 57], "Csus": [48, 53, 55], "F/A": [45, 53, 60],
}
ROOT = {"F": 41, "Dm": 38, "Bb": 34, "C": 36, "Gm": 31, "C7": 36, "Am": 33, "Csus": 36, "F/A": 33}
BARS = ["F", "Dm", "Bb", "C", "F",          # 0-4 lullaby
        "Bb", "Csus",                       # 5-6 wake
        "F", "C", "Dm", "Bb", "F", "Gm", "C7",  # 7-13 chase
        "Dm", "Bb",                         # 14-15 sad
        "Gm", "Bb", "Csus",                 # 16-18 return
        "F", "Am", "Bb", "C",               # 19-22 glow (22 overlaps finale)
        "F"]                                # 23 final
BAR = 4 * BEAT


def score(mx):
    # --- pads every bar, dynamics per section
    for i, ch in enumerate(BARS):
        t0 = i * BAR
        if 14 <= i <= 15:
            v, br = 0.8, 700
        elif 19 <= i:
            v, br = 1.15, 2200
        elif 16 <= i <= 18:
            v, br = 0.7 + 0.25 * (i - 16), 900 + 600 * (i - 16)
        elif 7 <= i <= 13:
            v, br = 0.75, 1300
        else:
            v, br = 0.85, 900
        dur = BAR + 1.2 if i < 23 else 5.0
        mx.add(pad([m + 12 for m in CH[ch]], dur, v, br), t0, 1.0, -0.2)
        mx.add(pad([m + 12 for m in CH[ch]], dur, v * 0.8, br), t0 + 0.01, 1.0, 0.25)

    # --- lullaby melody (celesta) bars 0-4 : beats offsets within bar
    lull = [
        (0, [(0, 72, 1), (1, 69, 1), (2, 72, 1.5), (3.5, 74, 0.5)]),
        (1, [(0, 72, 1), (1, 69, 1), (2, 65, 2)]),
        (2, [(0, 70, 1), (1, 74, 1), (2, 77, 1.5), (3.5, 76, 0.5)]),
        (3, [(0, 74, 1), (1, 72, 1), (2, 67, 2)]),
        (4, [(0, 69, 1), (1, 72, 1), (2, 77, 2)]),
        (5, [(0, 74, 0.5), (0.5, 77, 0.5), (1, 81, 1), (2.5, 79, 0.5), (3, 77, 1)]),
        (6, [(0, 79, 0.5), (0.5, 81, 0.5), (1, 84, 1.5), (3, 79, 0.5), (3.5, 77, 0.5)]),
    ]
    for bar, notes in lull:
        for b, m, d in notes:
            mx.add(celesta(m, 2.0, 0.9), bar * BAR + b * BEAT, 1.0, 0.15)
    # music-box arpeggio under the lullaby
    for i in range(0, 7):
        cs = CH[BARS[i]]
        for k in range(8):
            m = cs[[0, 1, 2, 1][k % 4]] + 24
            mx.add(celesta(m, 1.0, 0.35), i * BAR + k * BEAT / 2, 0.8, -0.35)

    # --- chase bars 7-13: bouncy pizz 8ths, bass, soft kick, melody
    chase_mel = [
        (7, [(0, 72, 0.5), (0.5, 74, 0.5), (1, 77, 0.5), (2, 76, 0.5), (2.5, 74, 0.5), (3, 72, 1)]),
        (8, [(0, 76, 0.5), (0.5, 79, 0.5), (1, 84, 1), (2.5, 79, 0.5), (3, 76, 1)]),
        (9, [(0, 77, 0.5), (0.5, 76, 0.5), (1, 74, 0.5), (1.5, 72, 0.5), (2, 69, 1), (3, 74, 1)]),
        (10, [(0, 74, 0.5), (0.5, 77, 0.5), (1, 82, 1), (2, 81, 0.5), (2.5, 79, 0.5), (3, 77, 1)]),
        (11, [(0, 72, 0.5), (0.5, 77, 0.5), (1, 81, 0.5), (2, 84, 1), (3, 81, 1)]),
        (12, [(0, 79, 0.5), (0.5, 82, 0.5), (1, 86, 1), (2, 84, 0.5), (2.5, 82, 0.5), (3, 79, 1)]),
        (13, [(0, 82, 0.5), (0.5, 84, 0.5), (1, 86, 0.5), (1.5, 88, 0.5), (2, 89, 2)]),
    ]
    for bar, notes in chase_mel:
        for b, m, d in notes:
            mx.add(glock(m, 1.0, 0.8), bar * BAR + b * BEAT, 1.0, 0.2)
            mx.add(celesta(m - 12, 1.4, 0.6), bar * BAR + b * BEAT, 1.0, -0.1)
    for i in range(7, 14):
        cs = CH[BARS[i]]
        for k in range(8):
            m = cs[[0, 2, 1, 2][k % 4]] + 12
            mx.add(pluck(m, 0.5, 0.9 if k % 2 == 0 else 0.6), i * BAR + k * BEAT / 2, 1.0, (-0.4 if k % 2 else 0.4))
        for k in range(4):
            mx.add(bass(ROOT[BARS[i]] + (12 if k == 2 else 0), BEAT * 0.9), i * BAR + k * BEAT, 1.0)
            mx.add(kick_soft(0.7 if k % 2 == 0 else 0.4), i * BAR + k * BEAT, 1.0)
            mx.add(shaker(1.0), i * BAR + k * BEAT + BEAT / 2, 1.0, 0.3)

    # --- sad bars 14-15: slow lonely notes, low
    for t_, m in ((0, 69), (1.5, 67), (2, 65), (4, 62), (5.5, 65), (6, 64), (7, 62)):
        mx.add(celesta(m - 5, 3.0, 0.8), 14 * BAR + t_ * BEAT, 1.0, 0.0)
    for k in range(2):
        mx.add(bass(ROOT[BARS[14 + k]], BAR), (14 + k) * BAR, 0.8)

    # --- return bars 16-18: rising shimmer arps
    for i in range(16, 19):
        cs = CH[BARS[i]]
        steps = 8 * (i - 15)
        for k in range(steps):
            m = cs[k % 3] + 24 + 12 * ((k // 3) % 2)
            mx.add(glock(m, 0.8, 0.25 + 0.35 * (k / steps) * ((i - 15) / 3)), i * BAR + k * BAR / steps, 1.0,
                   math.sin(k * 0.7) * 0.6)
        mx.add(bass(ROOT[BARS[i]], BAR), i * BAR, 0.6 + 0.2 * (i - 16))
    # cymbal-ish swell into the glow
    n = int(SR * BAR)
    sw = hp(rng.normal(0, 1, n), 5000) * np.linspace(0, 1, n) ** 3 * 0.05
    mx.add(sw, 18 * BAR, 1.0)

    # --- glow bars 19-22: full joyful reprise
    glow_mel = [
        (19, [(0, 72, 1), (1, 69, 1), (2, 72, 1.5), (3.5, 74, 0.5)]),
        (20, [(0, 76, 1), (1, 72, 1), (2, 69, 2)]),
        (21, [(0, 70, 1), (1, 74, 1), (2, 77, 1.5), (3.5, 79, 0.5)]),
        (22, [(0, 79, 1), (1, 77, 1), (2, 76, 1), (3, 79, 1)]),
        (23, [(0, 77, 4)]),
    ]
    for bar, notes in glow_mel:
        for b, m, d in notes:
            mx.add(celesta(m, 2.4, 1.0), bar * BAR + b * BEAT, 1.0, 0.0)
            mx.add(glock(m + 12, 1.4, 0.5), bar * BAR + b * BEAT, 1.0, 0.3)
    for i in range(19, 23):
        cs = CH[BARS[i]]
        for k in range(8):
            m = cs[[0, 1, 2, 1][k % 4]] + 12
            mx.add(pluck(m, 0.5, 0.7), i * BAR + k * BEAT / 2, 1.0, (-0.5 if k % 2 else 0.5))
        for k in range(4):
            mx.add(bass(ROOT[BARS[i]] + (7 if k == 3 else 0), BEAT * 0.9), i * BAR + k * BEAT, 1.0)
            if i < 22:
                mx.add(kick_soft(0.55 if k % 2 == 0 else 0.3), i * BAR + k * BEAT, 1.0)
    # final chord ring
    for m in (65, 69, 72, 77, 81):
        mx.add(celesta(m, 5.0, 0.7), 23 * BAR, 1.0, (m - 72) / 20)
    mx.add(bass(29, 4.5), 23 * BAR, 0.9)


# ------------------------------------------------------------------ creature voice (formant synth)
VOW = {"a": (850, 1610, 2900), "e": (610, 1900, 2600), "i": (300, 2300, 3000), "o": (450, 850, 2600),
       "u": (330, 800, 2400), "m": (280, 1100, 2400), "h": (600, 1500, 2700)}


def voice(segments, breath=0.12, vel=1.0):
    """segments: list of (dur, pitch_start, pitch_end, vowel_start, vowel_end, amp)."""
    outs = []
    for dur, p0, p1, v0, v1, amp in segments:
        n = int(SR * dur)
        t = tt(n)
        u = t / max(dur, 1e-3)
        pitch = p0 * (p1 / p0) ** u
        pitch *= 1 + 0.025 * np.sin(2 * np.pi * 6.0 * t) * np.minimum(1, t * 4)
        ph = np.cumsum(pitch) / SR
        src = signal.sawtooth(2 * np.pi * ph, 0.98) * 0.6 + rng.normal(0, breath, n)
        src = lp(src, 5000)
        y = np.zeros(n)
        fa, fb = np.array(VOW[v0]) * 1.35, np.array(VOW[v1]) * 1.35
        # process in blocks to interpolate formants
        blk = 1024
        zi = [None, None, None]
        for s in range(0, n, blk):
            uu = s / n
            fs = fa * (1 - uu) + fb * uu
            seg = src[s:s + blk]
            acc = np.zeros(len(seg))
            for k, (f, g) in enumerate(zip(fs, (1.0, 0.6, 0.3))):
                b, a = signal.iirpeak(min(f / (SR / 2), 0.95), 6 + 2 * k)
                if zi[k] is None:
                    zi[k] = signal.lfilter_zi(b, a) * 0
                o, zi[k] = signal.lfilter(b, a, seg, zi=zi[k])
                acc += o * g
            y[s:s + blk] = acc
        y *= env_adsr(n, 0.02, 0.05, 1.0, min(0.06, dur / 3)) * amp
        outs.append(y)
    return np.concatenate(outs) * vel * 0.9


VOICES = {
    "v_mm": [(0.12, 520, 600, "m", "m", 0.5), (0.18, 620, 560, "m", "m", 0.4)],
    "v_hm": [(0.08, 500, 520, "h", "m", 0.3), (0.25, 560, 760, "m", "m", 0.6)],
    "v_giggle": [(0.09, 900, 980, "i", "i", 0.8), (0.05, 600, 600, "h", "h", 0.1), (0.09, 950, 1020, "i", "e", 0.8),
                 (0.05, 600, 600, "h", "h", 0.1), (0.09, 1000, 1080, "i", "i", 0.8), (0.05, 600, 600, "h", "h", 0.1),
                 (0.16, 1050, 820, "e", "i", 0.7)],
    "v_ooh_q": [(0.35, 600, 820, "o", "u", 0.8)],
    "v_reach": [(0.25, 700, 760, "e", "i", 0.7), (0.15, 760, 640, "i", "i", 0.5)],
    "v_hup_small": [(0.14, 700, 900, "h", "u", 0.7)],
    "v_nngh": [(0.45, 560, 640, "m", "m", 0.7)],
    "v_hup": [(0.08, 700, 800, "h", "a", 0.5), (0.45, 900, 1150, "e", "i", 1.0)],
    "v_oof": [(0.05, 500, 500, "h", "h", 0.3), (0.22, 520, 380, "u", "o", 0.9)],
    "v_hm_q": [(0.3, 520, 700, "m", "m", 0.6)],
    "v_aww": [(0.7, 640, 430, "a", "o", 0.8)],
    "v_sigh": [(0.25, 520, 500, "h", "a", 0.25), (0.6, 480, 360, "a", "u", 0.35)],
    "v_sniff": [(0.06, 600, 600, "h", "h", 0.05), (0.05, 600, 600, "h", "h", 0.05)],
    "v_ooh": [(0.7, 560, 900, "o", "u", 0.9)],
    "v_wow": [(0.12, 500, 700, "u", "a", 0.7), (0.45, 800, 640, "a", "o", 1.0)],
    "v_gasp": [(0.18, 700, 900, "h", "a", 0.6)],
    "v_yay": [(0.1, 700, 900, "i", "e", 0.8), (0.5, 1000, 1250, "a", "i", 1.0)],
    "v_hum": [(0.4, 520, 560, "m", "m", 0.5), (0.4, 600, 660, "m", "m", 0.5), (0.6, 700, 620, "m", "m", 0.5)],
}


# ------------------------------------------------------------------ foley
def noise_burst(dur, fc_lo, fc_hi, decay):
    n = int(SR * dur)
    x = rng.normal(0, 1, n)
    x = hp(lp(x, fc_hi), fc_lo)
    return x * np.exp(-tt(n) * decay)


def sfx(name):
    if name == "boing" or name == "boing_hi":
        n = int(SR * 0.32)
        t = tt(n)
        base = 220 if name == "boing" else 300
        f = base * (1 + 1.6 * t / 0.32) * (1 + 0.08 * np.sin(2 * np.pi * 18 * t))
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9) * 0.35
        x += noise_burst(0.32, 200, 1500, 30) * 0.15
        return x
    if name == "plop":
        n = int(SR * 0.25)
        t = tt(n)
        f = 260 * np.exp(-t * 14) + 70
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 16) * 0.45
        return x + noise_burst(0.25, 300, 3000, 25) * 0.25
    if name == "thud":
        n = int(SR * 0.5)
        t = tt(n)
        f = 120 * np.exp(-t * 10) + 45
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 8) * 0.8 + noise_burst(0.5, 100, 2500, 12) * 0.35
    if name == "rustle":
        n = int(SR * 0.7)
        x = noise_burst(0.7, 1500, 8000, 3) * (0.5 + 0.5 * np.abs(np.sin(tt(n) * 40))) * 0.25
        return x
    if name in ("squeak", "squeak_small"):
        n = int(SR * (0.18 if name == "squeak" else 0.12))
        t = tt(n)
        f = 900 + 500 * np.sin(np.pi * t / t[-1])
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / t[-1]) * 0.12
    if name == "dizzy":
        out = np.zeros(int(SR * 1.6))
        for k in range(6):
            c = glock(88 + (k % 3) * 2, 0.4, 0.9)
            i = int(k * 0.24 * SR)
            out[i:i + len(c)] += c[: len(out) - i]
        return out
    if name == "whoosh_up":
        n = int(SR * 0.7)
        t = tt(n)
        x = rng.normal(0, 1, n)
        y = np.zeros(n)
        for s in range(0, n, 2048):
            fc = 600 + 5000 * (s / n)
            y[s:s + 2048] = bp(x[s:s + 2048], fc, 2)
        return y * np.sin(np.pi * t / t[-1]) * 0.25
    if name in ("ff_land", "ff_blink", "sparkle_soft", "shimmer", "ding", "final_chime"):
        notes = {"ff_land": [96, 100], "ff_blink": [98, 103, 107], "sparkle_soft": [93, 98, 100, 105],
                 "shimmer": [84, 88, 91, 96, 100, 103, 108], "ding": [96, 103], "final_chime": [89, 93, 96, 101]}[name]
        gap = {"shimmer": 0.09, "ding": 0.0, "final_chime": 0.12}.get(name, 0.06)
        out = np.zeros(int(SR * 3.0))
        for k, m in enumerate(notes):
            c = glock(m, 2.0, 1.0 if name == "ding" else 0.6)
            i = int(k * gap * SR)
            out[i:i + len(c)] += c[: len(out) - i]
        return out
    if name == "ignite":
        n = int(SR * 2.2)
        t = tt(n)
        x = np.zeros(n)
        for k in range(40):
            m = rng.choice([77, 79, 81, 84, 86, 89, 91, 93, 96]) + 12 * (k > 25)
            c = glock(m, 0.8, 0.35)
            i = int((k / 40) ** 1.4 * 1.4 * SR)
            x[i:i + len(c)] += c[: n - i]
        sw = rng.normal(0, 1, n)
        sw = hp(sw, 3000) * np.exp(-((t - 0.25) ** 2) / 0.05) * 0.08
        return x + sw
    if name in ("ff_buzz_in", "ff_takeoff"):
        dur = 2.5 if name == "ff_buzz_in" else 1.6
        n = int(SR * dur)
        t = tt(n)
        f = 210 + 15 * np.sin(2 * np.pi * 3 * t)
        x = signal.sawtooth(2 * np.pi * np.cumsum(f) / SR) * (0.6 + 0.4 * np.sin(2 * np.pi * 31 * t))
        x = bp(x, 420, 3) + 0.3 * bp(x, 1300, 4)
        e = np.sin(np.pi * t / dur) ** 1.5 if name == "ff_buzz_in" else np.exp(-t * 1.8) * np.minimum(1, t * 20)
        return x * e * 0.05
    if name in VOICES:
        return voice(VOICES[name])
    return np.zeros(10)


def ambience(mx):
    n = N
    t = tt(n)
    # wind
    w = lp(rng.normal(0, 1, n), 400) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.05 * t + 1))
    mx.add(w * 0.05, 0, 1.0, -0.3)
    mx.add(lp(rng.normal(0, 1, n), 380) * 0.045, 0, 1.0, 0.3)
    # crickets: several voices with chirp patterns
    for k in range(6):
        f = rng.uniform(3900, 5200)
        rate = rng.uniform(1.0, 2.2)
        ph = rng.uniform(0, 6)
        pulses = (np.sin(2 * np.pi * 28 * t) > 0.3).astype(float)
        gate = (np.sin(2 * np.pi * rate * t + ph) > 0.55).astype(float)
        gate = lp(gate, 40)
        c = np.sin(2 * np.pi * f * t) * pulses * gate
        c = lp(c, 7000)
        level = 0.010 * rng.uniform(0.5, 1.0)
        # crickets hush when the swarm arrives, return softly at the end
        dyn = np.interp(t, [0, 40, 44, 52, 60], [1, 1, 0.4, 0.4, 0.7])
        mx.add(c * level * dyn, 0, 1.0, rng.uniform(-0.8, 0.8))


def reverb(x, secs=2.2, wet=0.22):
    n = int(SR * secs)
    t = tt(n)
    out = np.zeros_like(x)
    for ch in range(2):
        ir = rng.normal(0, 1, n) * np.exp(-t * 3.2)
        ir = lp(ir, 5000)
        ir /= np.sqrt(np.sum(ir ** 2))
        out[:, ch] = signal.fftconvolve(x[:, ch], ir)[: len(x)]
    return x * (1 - wet) + out * wet * 1.2


def main(out, meta_path=None):
    music = Mix()
    score(music)
    fx = Mix()
    for f, name in T.CUES:
        x = sfx(name)
        pan = 0.0
        g = 1.0
        if name.startswith("v_"):
            g = 0.9
        if name in ("boing", "boing_hi", "plop"):
            g = 0.8
            pan = -0.2
        fx.add(x, f / T.FPS, g, pan)
    # snoring: inhale / exhale synced to breathing
    for f in T.SNORE_FRAMES:
        t0 = f / T.FPS
        inh = noise_burst(1.2, 300, 1800, 0.5) * np.sin(np.linspace(0, np.pi, int(SR * 1.2))) * 0.06
        snore = voice([(0.9, 120, 110, "u", "o", 0.35)], breath=0.5) * 0.5
        exh = noise_burst(1.3, 200, 1200, 1.5) * 0.05
        fx.add(inh, t0, 1.0)
        fx.add(snore, t0 + 1.1, 1.0)
        fx.add(exh, t0 + 1.9, 1.0)
    # swarm rising chimes
    if meta_path and os.path.exists(meta_path):
        rise = json.load(open(meta_path))["swarm_rise"]
        pent = [84, 86, 89, 91, 93, 96, 98, 101]
        for k, f in enumerate(rise):
            fx.add(glock(pent[k % len(pent)], 1.2, 0.35), f / T.FPS, 1.0, math.sin(k * 1.7) * 0.8)
    amb = Mix()
    ambience(amb)
    mixbuf = reverb(music.buf, 2.6, 0.3) * 0.8 + reverb(fx.buf, 1.2, 0.15) * 1.0 + amb.buf
    # fade out the last two seconds, master limiter-ish
    t = tt(N)
    end = T.NF / T.FPS
    mixbuf *= np.clip((end + 0.8 - t) / 2.2, 0, 1)[:, None]
    mixbuf = np.tanh(mixbuf / np.max(np.abs(mixbuf)) * 1.4) * 0.89
    mixbuf = mixbuf[: int(SR * end)]
    pcm = (mixbuf * 32767).astype(np.int16)
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print("wrote", out, pcm.shape[0] / SR, "s")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "glow.wav", sys.argv[2] if len(sys.argv) > 2 else None)
