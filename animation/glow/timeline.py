"""Shared timing for picture and sound (24 fps, frames 0..1439 = 60 s)."""
FPS = 24
NF = 1440

SHOTS = [  # name, start, end(excl)
    ("S1_establish", 0, 180),
    ("S2_sleep", 180, 300),
    ("S3_wake", 300, 420),
    ("S4_takeoff", 420, 600),
    ("S5_chase", 600, 840),
    ("S6_sad", 840, 960),
    ("S7_return", 960, 1140),
    ("S8_glow", 1140, 1320),
    ("S9_finale", 1320, 1440),
]

P0 = (0.06, 0.10)       # sleeping spot (next to the hero mushroom)
PHI0 = 0.25
# hops: (takeoff frame, land frame, from xy, to xy, height)
HOPS = [
    (512, 532, (0.06, 0.10), (-0.28, 0.00), 0.13),
    (548, 568, (-0.28, 0.00), (-0.60, -0.08), 0.15),
    (604, 624, (-0.60, -0.08), (-0.93, -0.12), 0.16),
    (634, 654, (-0.93, -0.12), (-1.26, -0.12), 0.16),
    (712, 748, (-1.26, -0.12), (-1.52, -0.10), 0.55),   # the big leap
]
P5 = (-1.52, -0.10)
PHI_CHASE = -0.95
PHI_SAD = -0.42
JOY_HOPS = [(1212, 1228, 0.12, 0.0), (1236, 1258, 0.22, 6.2832), (1266, 1282, 0.12, 0.0)]

BREATH_PERIOD = 79  # frames, sleeping

# sound cues (frame, name)
CUES = [
    (150, "ff_buzz_in"), (290, "ff_land"), (306, "v_mm"), (350, "v_hm"), (362, "sparkle_soft"),
    (376, "v_giggle"), (396, "ff_blink"), (425, "ff_takeoff"), (432, "v_ooh_q"), (446, "v_reach"),
    (476, "rustle"), (492, "v_hup_small"),
    (700, "v_nngh"), (712, "v_hup"), (716, "whoosh_up"), (748, "thud"), (749, "v_oof"), (750, "rustle"),
    (757, "squeak"), (771, "squeak_small"), (790, "dizzy"),
    (846, "v_hm_q"), (878, "v_aww"), (895, "v_sigh"), (946, "v_sniff"),
    (968, "shimmer"), (996, "v_ooh"), (1094, "v_wow"),
    (1168, "ding"), (1170, "ignite"), (1173, "v_gasp"), (1192, "v_yay"),
    (1290, "v_giggle"), (1335, "v_hum"), (1418, "final_chime"),
]
for f0, f1, *_ in HOPS:
    CUES.append((f0, "boing"))
    CUES.append((f1, "plop"))
for f0, f1, *_ in JOY_HOPS:
    CUES.append((f0, "boing_hi"))
    CUES.append((f1, "plop"))
SNORE_FRAMES = list(range(0, 300, BREATH_PERIOD))
