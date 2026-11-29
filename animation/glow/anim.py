"""All performance: Mochi, hero firefly, swarm, cameras. Baked to per-frame keys.

Pass 1: authored curves (keys + procedural layers) -> rig object & bones.
Pass 2: evaluate the rig per frame to get head/eye/nose world matrices.
Pass 3: things that depend on pass 2: firefly landing, eye look-at, lids-follow, antenna springs, cameras.
"""
import math
import random
import json
import numpy as np
import bpy
from mathutils import Vector, Matrix, Quaternion, Euler
import timeline as T
import environment as ENV

NF = T.NF
FR = np.arange(NF, dtype=float)
rng = random.Random(11)


# ------------------------------------------------------------------ curve helpers
def ease(u, kind):
    if kind == "l":
        return u
    if kind == "h":
        return 0.0
    if kind == "i":
        return u * u * u
    if kind == "o":
        return 1 - (1 - u) ** 3
    if kind == "o2":
        return 1 - (1 - u) ** 2
    if kind == "back":   # overshoot then settle
        s = 1.70158
        u -= 1
        return u * u * ((s + 1) * u + s) + 1
    return u * u * (3 - 2 * u)  # 'e'


def K(*keys, n=NF):
    """keys: (frame, value[, ease_to_next]). Returns array (NF,) or (NF, dim)."""
    keys = [k if len(k) == 3 else (k[0], k[1], "e") for k in keys]
    keys.sort(key=lambda k: k[0])
    v0 = np.atleast_1d(np.array(keys[0][1], dtype=float))
    out = np.zeros((n, v0.size))
    for f in range(n):
        if f <= keys[0][0]:
            out[f] = keys[0][1]
            continue
        if f >= keys[-1][0]:
            out[f] = keys[-1][1]
            continue
        for a, b in zip(keys, keys[1:]):
            if a[0] <= f < b[0]:
                u = ease((f - a[0]) / (b[0] - a[0]), a[2])
                out[f] = np.array(a[1]) * (1 - u) + np.array(b[1]) * u
                break
    return out[:, 0] if v0.size == 1 else out


def pulse(f0, attack, hold, release, amp=1.0):
    """Smooth bump that starts at f0."""
    return K((f0, 0.0), (f0 + attack, amp, "e"), (f0 + attack + hold, amp), (f0 + attack + hold + release, 0.0))


def smooth_noise(seed, freq, amp, octaves=2):
    r = random.Random(seed)
    out = np.zeros(NF)
    for o in range(octaves):
        ph = [r.uniform(0, 6.28) for _ in range(3)]
        fr = freq * (2.1 ** o)
        out += (amp / (1.8 ** o)) * (np.sin(FR * fr + ph[0]) * 0.6 + np.sin(FR * fr * 1.37 + ph[1]) * 0.4)
    return out


def damped(values, freq_hz, zeta):
    """Critically-ish damped follower: returns lagged version of a signal (overlap)."""
    w = 2 * math.pi * freq_hz
    dt = 1.0 / T.FPS
    x = np.array(values[0], dtype=float)
    v = np.zeros_like(x)
    out = np.zeros_like(values, dtype=float)
    for f in range(NF):
        for _ in range(4):
            h = dt / 4
            a = w * w * (values[f] - x) - 2 * zeta * w * v
            v = v + a * h
            x = x + v * h
        out[f] = x
    return out


# ------------------------------------------------------------------ baking
INTERP_LINEAR = 1


def bake(id_block, path, values, index=-1, group=None):
    ad = id_block.animation_data or id_block.animation_data_create()
    if ad.action is None:
        ad.action = bpy.data.actions.new(id_block.name + "_Action")
    act = ad.action
    vals = np.asarray(values, dtype=float)
    if vals.ndim == 1:
        chans = [(index if index >= 0 else 0, vals)]
        if index < 0:
            chans = [(-1, vals)]
    else:
        chans = [(i, vals[:, i]) for i in range(vals.shape[1])]
    for idx, v in chans:
        fc = act.fcurve_ensure_for_datablock(id_block, path, index=max(idx, 0))
        fc.keyframe_points.clear()
        fc.keyframe_points.add(NF)
        co = np.empty(NF * 2)
        co[0::2] = FR
        co[1::2] = v
        fc.keyframe_points.foreach_set("co", co)
        fc.keyframe_points.foreach_set("interpolation", [INTERP_LINEAR] * NF)
        fc.update()


def world_rot_to_local(rig, bone, q_arm):
    r = rig.data.bones[bone].matrix_local.to_quaternion()
    return r.inverted() @ q_arm @ r


# ------------------------------------------------------------------ main
def animate(sc, ch, env, hero, swarm, cams_coll):
    rig = ch["rig"]
    H = ch["H"]
    rig.rotation_mode = "XYZ"
    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"
    for nm in ("arm.L", "arm.R", "forearm.L", "forearm.R", "ant1", "ant2", "ant3"):
        rig.pose.bones[nm].rotation_mode = "QUATERNION"

    cues_extra = []

    # =========================================================== PASS 1: Mochi body
    # ---- position & facing
    P0 = np.array(T.P0)
    P5 = np.array(T.P5)
    xy = np.tile(P0, (NF, 1)).astype(float)
    hop_z = np.zeros(NF)
    for f0, f1, a, b, h in T.HOPS:
        a, b = np.array(a), np.array(b)
        for f in range(f0, NF):
            if f <= f1:
                u = (f - f0) / (f1 - f0)
                xy[f] = a + (b - a) * u
                hop_z[f] = 4 * h * u * (1 - u)
            else:
                xy[f] = b
    # land, then the forward roll carries the center a bit
    phi = K((0, T.PHI0), (480, T.PHI0), (505, T.PHI_CHASE, "o2"), (568, T.PHI_CHASE), (600, T.PHI_CHASE - 0.1),
            (690, T.PHI_CHASE - 0.25), (712, -1.15), (748, -1.15), (800, -1.15), (835, T.PHI_SAD), (1140, T.PHI_SAD),
            (1205, T.PHI_SAD - 0.15))
    for f0, f1, h, spin in T.JOY_HOPS:
        for f in range(f0, NF):
            u = min(1.0, (f - f0) / (f1 - f0))
            if f <= f1:
                hop_z[f] += 4 * h * u * (1 - u)
            phi[f] += spin * ease(u, "e")

    # ---- squash & stretch (stretch factor s: >1 tall, <1 squashed)
    sq = np.ones(NF)
    breath_amp = K((0, 0.035), (300, 0.035), (345, 0.012), (1440, 0.012))
    sq += breath_amp * np.sin(2 * math.pi * FR / T.BREATH_PERIOD)
    for f0, f1, *_ in T.HOPS + [(a, b) for a, b, *_ in T.JOY_HOPS]:
        big = (f1 - f0) > 30
        sq += K((f0 - 12, 0), (f0 - 2, -0.22 if big else -0.15, "o"), (f0 + 3, 0.22 if big else 0.16, "o"),
                (f0 + 9, 0.04), ((f0 + f1) // 2, 0.0), (f1 - 3, 0.08), (f1, -0.30 if big else -0.2, "o"),
                (f1 + 4, 0.07), (f1 + 8, -0.03), (f1 + 13, 0.0))
    # extra authored beats
    sq += K((470, 0), (478, -0.08), (490, 0.10, "o"), (500, 0.03), (508, 0.0))           # get up
    sq += K((376, 0), (379, 0.05), (382, -0.04), (385, 0.05), (388, -0.04), (391, 0.04), (396, 0))  # giggle
    sq += K((690, 0), (708, -0.16, "e"), (712, -0.18))                                     # big crouch
    sq += K((895, 0), (906, 0.06), (922, -0.07, "o2"), (945, -0.04), (1060, -0.03), (1080, 0.04), (1100, 0.02))
    sq += K((1172, 0), (1175, 0.09, "o"), (1182, -0.03), (1188, 0))                       # gasp
    sq += K((1290, 0), (1293, 0.04), (1296, -0.03), (1299, 0.04), (1302, -0.03), (1306, 0))  # giggle 2
    sq += 0.025 * np.sin(2 * math.pi * (FR - 1300) / 40) * K((1300, 0), (1320, 1), (1440, 1))   # happy sway bounce

    # ---- body rotation (x: lean fwd +, y: twist, z: side tilt +=toward -X)
    body = np.zeros((NF, 3))
    body[:, 0] = K((0, -0.13), (330, -0.13), (365, 0.0), (470, 0), (480, -0.06), (492, 0.14), (505, 0.06),
                   (690, 0.05), (708, 0.22), (712, -0.12, "o"), (730, -0.05), (748, 0.0), (840, 0.0),
                   (880, 0.0), (920, 0.10), (985, 0.10), (1005, -0.06), (1060, -0.04), (1100, 0.0),
                   (1165, -0.1), (1185, 0.0))
    body[:, 2] = K((0, 0.07), (330, 0.07), (365, 0.0), (1140, 0.0))
    for f0, f1, *_ in T.HOPS:
        body[:, 0] += K((f0 - 3, 0), (f0 + 2, 0.12), (f1 - 3, -0.06), (f1 + 2, 0.08), (f1 + 10, 0))
    body[:, 2] += 0.10 * np.sin(2 * math.pi * (FR - 1300) / 48) * K((1296, 0), (1320, 1), (1440, 0.8))

    # ---- tumble after the big landing: rolling rock about the body center
    rock = K((748, 0), (757, 0.95, "o"), (771, -0.42), (783, 0.16), (793, -0.05), (800, 0.0))

    # ---- head (x: nod down +, y: turn toward +X, z: tilt)
    head = np.zeros((NF, 3))
    head[:, 2] = K((0, 0.14), (335, 0.14), (365, 0.04), (420, 0.0), (790, 0), (800, 0.12), (812, -0.12),
                   (824, 0.08), (834, 0.0), (1100, 0.0), (1110, 0.10), (1180, 0.10), (1190, -0.06), (1210, 0),
                   (1330, 0), (1360, 0.12), (1440, 0.12))
    head[:, 0] = K((0, 0.10), (330, 0.10), (365, 0.0), (870, 0.0), (900, 0.28), (985, 0.30), (1005, -0.05),
                   (1150, -0.05), (1165, -0.18), (1180, -0.12), (1200, 0.0), (1330, 0.0), (1365, -0.16))
    head[:, 1] = K((840, 0), (848, -0.42), (858, -0.42), (868, 0.40), (876, 0.40), (884, 0.0),
                   (1030, 0.0), (1045, -0.45), (1065, -0.45), (1080, 0.42), (1095, 0.42), (1108, 0.0))

    # ---- lids, brows, mouth, pupils, glow
    up_open = K((0, 0.0), (316, 0.0), (319, 0.35, "o"), (322, 0.0), (329, 0.0), (332, 0.5, "o"), (336, 0.15),
                (342, 0.65, "o"), (348, 0.65), (352, 1.05, "o"), (358, 1.0), (748, 1.0), (750, 0.0), (764, 0.0),
                (772, 0.55), (795, 0.55), (800, 0.8), (870, 0.95), (880, 0.62), (985, 0.62), (994, 1.08, "o"),
                (1004, 1.0), (1330, 1.0), (1385, 1.0), (1395, 0.0), (1440, 0.0))
    lo_open = K((0, 0.0), (316, 0.0), (330, 0.7), (352, 1.0), (364, 1.0), (372, 0.55), (410, 0.6), (420, 1.0),
                (748, 1.0), (750, 0.3), (764, 0.3), (772, 0.9), (1185, 1.0), (1192, 0.5), (1300, 0.55),
                (1330, 0.6), (1390, 0.45))
    blinks = [190 + 0, 452, 520, 585, 640, 680, 805, 822, 852, 905, 938, 1012, 1058, 1122, 1208, 1246, 1305, 1350]
    blink = np.zeros(NF)
    for b in blinks:
        blink = np.maximum(blink, K((b - 1, 0), (b + 2, 1.0, "o"), (b + 4, 1.0), (b + 8, 0.0)))
    brow_raise = K((0, -0.004), (300, -0.004), (306, -0.010), (314, -0.002), (350, 0.012), (360, 0.012), (380, 0.004),
                   (425, 0.012), (450, 0.006), (570, 0.0), (600, -0.006), (700, -0.008), (748, -0.004),
                   (770, -0.006), (800, 0.006), (870, 0.004), (880, -0.003), (985, -0.003), (995, 0.014),
                   (1110, 0.010), (1170, 0.010), (1174, 0.018), (1190, 0.010), (1440, 0.008))
    brow_sad = K((0, 0.10), (300, 0.10), (306, -0.15), (312, 0.0), (420, 0.0), (575, 0.0), (590, -0.22),
                 (660, -0.22), (690, -0.30), (712, -0.1), (748, -0.3), (770, -0.3), (790, 0.25), (830, 0.1),
                 (872, 0.1), (882, 0.42), (985, 0.42), (995, 0.05), (1440, 0.0))
    smile = K((0, 0), (360, 0), (374, 0.95, "back"), (395, 0.85), (418, 0.35), (425, 0.0), (480, 0), (600, 0),
              (1090, 0.0), (1110, 0.45), (1165, 0.3), (1172, 0.0), (1182, 0.0), (1192, 1.0, "back"), (1300, 1.0),
              (1330, 0.75), (1440, 0.6))
    oo = K((0, 0.22), (300, 0.22), (306, 0.0), (350, 0.0), (352, 0.45), (360, 0.0), (425, 0), (430, 0.75),
           (450, 0.5), (470, 0.0), (790, 0), (800, 0.35), (840, 0.35), (846, 0.55), (855, 0.2), (990, 0.0),
           (997, 0.8), (1030, 0.6), (1060, 0.7), (1090, 0.4), (1105, 0.0), (1330, 0), (1338, 0.4), (1350, 0.0))
    oo += 0.12 * np.sin(2 * math.pi * FR / T.BREATH_PERIOD + 1.0) * K((0, 1), (300, 1), (306, 0))
    openm = K((0, 0), (376, 0), (378, 0.5), (381, 0.1), (384, 0.5), (387, 0.1), (390, 0.4), (396, 0.0),
              (704, 0), (712, 0.5), (722, 0.9), (740, 0.6), (748, 0.0), (1172, 0), (1175, 0.95, "o"), (1186, 0.6),
              (1192, 0.0), (1288, 0), (1291, 0.45), (1294, 0.1), (1297, 0.45), (1300, 0.1), (1304, 0.0))
    frown = K((0, 0), (748, 0), (870, 0), (878, 0.0), (890, 0.85), (985, 0.85), (995, 0.0))
    wide = K((0, 0), (304, 0), (307, 0.35), (313, 0.0), (590, 0), (600, 0.25), (690, 0.3), (705, 0.55), (712, 0.0),
             (748, 0.0), (750, 0.75), (764, 0.75), (772, 0.0), (896, 0), (906, 0.15), (918, 0))
    pupil = K((0, 0.30), (348, 0.30), (360, 0.42, "o"), (420, 0.38), (440, 0.34), (840, 0.32), (880, 0.27),
              (995, 0.30), (1010, 0.44), (1140, 0.42), (1172, 0.40), (1176, 0.50, "o"), (1300, 0.44))
    glow = K((0, 0), (1167, 0), (1171, 1.7, "o"), (1178, 0.8), (1186, 1.05), (1440, 1.0))
    glow += 0.06 * np.sin(FR * 0.31) * K((1186, 0), (1200, 1))
    droop = K((0, 0.3), (330, 0.3), (365, 0.0), (870, 0.0), (885, 0.0), (910, 0.5, "o2"), (985, 0.5),
              (995, -0.25, "o"), (1010, 0.0))

    # ---- arms: (raise, forward, bend) radians in armature space
    armL = np.zeros((NF, 3))
    armR = np.zeros((NF, 3))
    base_arm = K((0, (0.05, 0.25, 0.25)), (330, (0.05, 0.25, 0.25)), (365, (0.15, 0.1, 0.2)))
    armL[:] = base_arm
    armR[:] = base_arm
    armR += K((436, (0, 0, 0)), (448, (2.0, 0.7, -0.5), "o"), (462, (1.9, 0.8, -0.3)), (474, (0, 0, 0)))  # reach
    armL += K((436, (0, 0, 0)), (448, (0.5, 0.2, 0.3)), (474, (0, 0, 0)))
    for arr in (armL, armR):
        arr += K((690, (0, 0, 0)), (708, (0.5, -0.9, 0.3)), (712, (2.6, 0.4, -0.3), "o"), (735, (2.4, 0.2, -0.2)),
                 (748, (0.9, 0, 0.2)), (756, (1.4, 0.8, 0.2)), (770, (0.3, -0.3, 0)), (790, (0, 0, 0)))
        arr += K((880, (0, 0, 0)), (910, (-0.12, 0.25, 0.2)), (985, (-0.12, 0.25, 0.2)), (1000, (0, 0, 0)))
        arr += K((1176, (0, 0, 0)), (1186, (0.8, 0.6, 0.6), "o"), (1194, (2.4, 0.15, -0.2), "o"), (1290, (2.3, 0.15, -0.1)),
                 (1320, (1.0, 0.3, 0.3)), (1440, (0.9, 0.3, 0.3)))
    # waving in the finale
    armR[:, 0] += 0.35 * np.sin(2 * math.pi * (FR - 1300) / 26) * K((1300, 0), (1320, 1), (1440, 1))
    armL[:, 0] += 0.35 * np.sin(2 * math.pi * (FR - 1300) / 26 + 2.5) * K((1300, 0), (1320, 1), (1440, 1))
    # overlap: arms flop with vertical motion
    vz = np.gradient(hop_z + 0.08 * (sq - 1))
    flop = damped(np.clip(-vz * 18, -1.2, 1.2), 3.0, 0.35)
    armL[:, 0] += flop
    armR[:, 0] += flop

    # ---- life layers: idle noise on head
    awake = K((0, 0), (345, 0), (365, 1), (1440, 1))
    head[:, 0] += awake * smooth_noise(1, 0.05, 0.025)
    head[:, 1] += awake * smooth_noise(2, 0.04, 0.035)
    head[:, 2] += awake * smooth_noise(3, 0.045, 0.025)
    # overlapping action: head lags body motion a little
    head_lag = damped(body.copy(), 2.2, 0.45) - body
    head += head_lag * 0.6

    # ---- compose rig object transform (location on terrain + rolling rock)
    loc = np.zeros((NF, 3))
    rot = np.zeros((NF, 3))
    cz = H * 0.5
    for f in range(NF):
        x, y = xy[f]
        z = ENV.height(x, y) - 0.01 + hop_z[f]
        th = rock[f]
        # roll about body center without slipping: center advances by r*theta
        fwd = Vector((math.sin(phi[f]), -math.cos(phi[f]), 0))
        c_local = Vector((0, 0, cz))
        rot_m = Matrix.Rotation(th, 3, "X")
        offs = c_local - rot_m @ c_local + Vector((0, -cz * th * 0.9, 0))
        offs = Matrix.Rotation(phi[f], 3, "Z") @ offs
        loc[f] = (x + offs.x, y + offs.y, z + offs.z)
        rot[f] = (th, 0, phi[f])
    bake(rig, "location", loc)
    bake(rig, "rotation_euler", rot)

    # ---- bones
    pbs = rig.pose.bones
    s = np.clip(sq, 0.5, 1.5)
    bake(rig, 'pose.bones["body"].scale', np.stack([1 / np.sqrt(s), s, 1 / np.sqrt(s)], 1))
    bake(rig, 'pose.bones["body"].rotation_euler', body)
    bake(rig, 'pose.bones["head"].rotation_euler', head)
    for nm, arr in (("smile", smile), ("oo", np.clip(oo, 0, 1)), ("open", openm), ("frown", frown), ("wide", wide),
                    ("pupil", pupil), ("glow", glow)):
        bake(rig, '["%s"]' % nm, arr)
    # brows
    for side, sgn in (("L", -1), ("R", 1)):
        bl = np.zeros((NF, 3))
        bl[:, 1] = brow_raise
        bake(rig, 'pose.bones["brow.%s"].location' % side, bl)
        br = np.zeros((NF, 3))
        br[:, 2] = sgn * brow_sad
        bake(rig, 'pose.bones["brow.%s"].rotation_euler' % side, br)
    # feet: tuck in the air
    air = np.clip(hop_z / 0.1, 0, 1)
    for side in "LR":
        fr = np.zeros((NF, 3))
        fr[:, 0] = 0.5 * air
        bake(rig, 'pose.bones["foot.%s"].rotation_euler' % side, fr)
        fl = np.zeros((NF, 3))
        fl[:, 1] = 0.02 * air
        bake(rig, 'pose.bones["foot.%s"].location' % side, fl)

    def arm_quats(arr, side):
        qs_up, qs_lo = [], []
        rax = Vector((0, -1, 0)) if side == "L" else Vector((0, 1, 0))
        for f in range(NF):
            r_, fw, bd = arr[f]
            qa = Quaternion(Vector((1, 0, 0)), -fw) @ Quaternion(rax, r_)
            qf = Quaternion(rax, bd)
            qs_up.append(tuple(world_rot_to_local(rig, "arm." + side, qa)))
            qs_lo.append(tuple(world_rot_to_local(rig, "forearm." + side, qf)))
        return np.array(qs_up), np.array(qs_lo)

    for side, arr in (("L", armL), ("R", armR)):
        qu, ql = arm_quats(arr, side)
        bake(rig, 'pose.bones["arm.%s"].rotation_quaternion' % side, qu)
        bake(rig, 'pose.bones["forearm.%s"].rotation_quaternion' % side, ql)

    # =========================================================== PASS 2: evaluate head frames
    print("pass 2: evaluating rig")
    ground = env["ground"]
    saved = [(m, m.show_viewport) for o in sc.objects for m in o.modifiers if m.type in ("SUBSURF", "PARTICLE_SYSTEM")]
    for m, _ in saved:
        m.show_viewport = False
    head_w, eye_w, nose_w, bulb_w = [], [], [], []
    bone_head = rig.data.bones["head"].matrix_local
    nose_in_head = bone_head.inverted() @ ch["nose"]
    bulb_in_head = bone_head.inverted() @ ch["bulb_top"]
    for f in range(NF):
        sc.frame_set(f)
        mw = rig.matrix_world
        hm = mw @ pbs["head"].matrix
        head_w.append(hm.copy())
        eye_w.append({s_: (mw @ pbs["eye." + s_].matrix).copy() for s_ in "LR"})
        nose_w.append(hm @ nose_in_head)
        bulb_w.append(hm @ bulb_in_head)
    for m, v in saved:
        m.show_viewport = v
    head_pos = np.array([tuple(m.translation) for m in head_w])
    nose_w = np.array([tuple(v) for v in nose_w])
    bulb_w = np.array([tuple(v) for v in bulb_w])

    # =========================================================== PASS 3a: hero firefly path
    gx = lambda x, y: ENV.height(x, y)
    p5 = Vector((P5[0], P5[1], 0))
    fwd_sad = Vector((math.sin(T.PHI_SAD), -math.cos(T.PHI_SAD), 0))
    side_sad = Vector((-fwd_sad.y, fwd_sad.x, 0))
    face5 = Vector(tuple(head_pos[1000])) + fwd_sad * 0.30 + Vector((0, 0, 0.10))
    keys = [
        (0, (-3.2, 0.6, 1.2)), (150, (-2.4, 0.4, 1.0)), (185, (-1.3, -0.4, 0.75)), (215, (-0.5, -0.5, 0.55)),
        (240, (0.12, -0.25, 0.62)), (258, (0.42, -0.10, 0.50)), (272, (0.25, -0.42, 0.34)), (283, "nose+"),
        (290, "nose"), (424, "nose"), (432, "nose_up"), (446, (0.02, -0.38, 0.52)), (470, (-0.12, -0.42, 0.66)),
        (500, (-0.30, -0.32, 0.58)), (530, (-0.55, -0.36, 0.62)), (560, (-0.78, -0.38, 0.55)),
        (590, (-0.98, -0.36, 0.60)), (620, (-1.20, -0.32, 0.56)), (650, (-1.46, -0.30, 0.60)),
        (668, (-1.56, -0.36, 0.48)), (690, (-1.58, -0.30, 0.46)), (712, (-1.62, -0.24, 0.62)),
        (722, (-1.66, -0.20, 1.25), "o"), (760, (-1.9, 0.6, 2.4)), (800, (-2.6, 2.5, 3.6)),
        (960, (-2.6, 2.5, 3.6)), (966, tuple(p5 + fwd_sad * 0.55 - side_sad * 0.35 + Vector((0, 0, 0.03)))),
        (985, tuple(p5 + fwd_sad * 0.52 - side_sad * 0.30 + Vector((0, 0, 0.10)))),
        (1010, tuple(face5)), (1140, tuple(face5)), (1158, "bulb_hi"), (1168, "bulb"), (1180, "bulb_out"),
        (1210, tuple(p5 + side_sad * 0.5 + Vector((0, 0, 0.6)))), (1260, tuple(p5 - side_sad * 0.6 + fwd_sad * 0.3 + Vector((0, 0, 0.45)))),
        (1320, tuple(p5 + fwd_sad * 0.5 + side_sad * 0.3 + Vector((0, 0, 0.55)))), (1440, tuple(p5 + fwd_sad * 0.3 + Vector((0, 0, 1.0)))),
    ]
    hero_pos = np.zeros((NF, 3))
    pts = []
    for k in keys:
        f, v = k[0], k[1]
        if v == "nose":
            v = tuple(nose_w[f])
        elif v == "nose+":
            v = tuple(nose_w[f] + np.array([0.05, -0.08, 0.06]))
        elif v == "nose_up":
            v = tuple(nose_w[f] + np.array([0.0, -0.08, 0.10]))
        elif v == "bulb":
            v = tuple(bulb_w[f])
        elif v == "bulb_hi":
            v = tuple(bulb_w[f] + np.array([0.08, -0.12, 0.16]))
        elif v == "bulb_out":
            v = tuple(bulb_w[f] + np.array([-0.15, -0.1, 0.18]))
        pts.append((f, v, k[2] if len(k) > 2 else "e"))
    # Catmull-Rom through points (smooth flight), except holds
    for i in range(len(pts) - 1):
        f0, a, _ = pts[i]
        f1, b, e = pts[i + 1]
        p_prev = np.array(pts[max(i - 1, 0)][1])
        p_next = np.array(pts[min(i + 2, len(pts) - 1)][1])
        a, b = np.array(a), np.array(b)
        for f in range(f0, min(f1 + 1, NF)):
            u = (f - f0) / (f1 - f0)
            u = ease(u, "l" if e == "e" else e)
            m0 = (b - p_prev) * 0.5
            m1 = (p_next - a) * 0.5
            if (290 <= f <= 424) or np.allclose(a, b):
                hero_pos[f] = a + (b - a) * u
                continue
            h00 = 2 * u ** 3 - 3 * u ** 2 + 1
            h10 = u ** 3 - 2 * u ** 2 + u
            h01 = -2 * u ** 3 + 3 * u ** 2
            h11 = u ** 3 - u ** 2
            hero_pos[f] = h00 * a + h10 * m0 + h01 * b + h11 * m1
    hero_pos[pts[-1][0]:] = pts[-1][1]
    # when landed, ride the nose exactly
    hero_pos[290:425] = nose_w[290:425]
    # hover jitter while flying
    flying = np.ones(NF)
    flying[289:426] = 0
    flying = damped(flying, 3.0, 1.0)
    for i in range(3):
        hero_pos[:, i] += flying * smooth_noise(20 + i, 0.21, 0.018, 3)
    # heading from velocity
    vel = np.gradient(hero_pos, axis=0)
    yaw = np.zeros(NF)
    last = 0.0
    for f in range(NF):
        sp = math.hypot(vel[f, 0], vel[f, 1])
        if sp > 0.002:
            last = math.atan2(vel[f, 0], -vel[f, 1])  # body faces -Y locally
        yaw[f] = last
    # when on the nose, face Mochi's face
    for f in range(285, 426):
        hf = head_pos[f] - hero_pos[f]
        yaw[f] = math.atan2(-hf[0], hf[1]) + math.pi
    yaw = np.unwrap(yaw)
    yaw = damped(yaw, 2.5, 0.9)
    pitch = np.clip(-vel[:, 2] * 8, -0.5, 0.5) * flying
    root = hero["root"]
    root.rotation_mode = "XYZ"
    bake(root, "location", hero_pos)
    bake(root, "rotation_euler", np.stack([pitch, np.zeros(NF), yaw], 1))
    # wings: fast flap while flying (motion blur turns it into a shimmer), folded when landed
    flap = np.sin(FR * 2.6) * 0.9 * flying + (1 - flying) * 0.15
    # extra flap on takeoff / buzz bursts
    for w, sgn in zip(hero["wings"], (-1, 1)):
        wr = np.zeros((NF, 3))
        wr[:, 1] = sgn * (0.35 + flap)
        wr[:, 2] = sgn * (0.5 * (1 - flying))
        bake(w, "rotation_euler", wr)
    hglow = 0.55 + 0.25 * np.sin(FR * 0.18) + 0.2 * np.sin(FR * 0.07)
    for f0, amp in ((290, 1.0), (396, 1.6), (402, 1.2), (968, 0.9), (1000, 1.2), (1168, 2.0)):
        hglow += pulse(f0, 2, 3, 8, amp)
    bake(hero["glow"], '["glow"]', hglow)
    bake(hero["light"].data, "energy", hglow * 0.30)

    # =========================================================== PASS 3b: eyes look-at
    def look_target(f):
        # pick a target per beat
        if f < 300:
            return None
        if f < 840:
            return Vector(tuple(hero_pos[f]))
        if f < 848:
            return Vector(tuple(head_pos[f])) + Vector(tuple(np.array([math.sin(phi[f]), -math.cos(phi[f]), 0]))) * 1.0
        if f < 985:
            # searching then down
            h = head_w[f]
            d = h.to_3x3() @ Vector((0, 0.0, -1.0)) if False else None
            return None
        if f < 1150:
            if 1030 <= f < 1108:
                return None  # eyes lead the head turns
            return Vector(tuple(hero_pos[f]))
        if f < 1190:
            return Vector(tuple(hero_pos[f]))
        if f < 1330:
            return Vector(tuple(hero_pos[f]))
        return None

    eye_rot = {"L": np.zeros((NF, 3)), "R": np.zeros((NF, 3))}
    for f in range(NF):
        tgt = look_target(f)
        for s_ in "LR":
            if tgt is None:
                yaw_e, pitch_e = 0.0, 0.0
                # default gaze: follow head intention (lead turns), look down when sad
                yaw_e = float(np.clip(head[min(f + 6, NF - 1), 1] - head[f, 1], -0.3, 0.3)) * 3.0
                pitch_e = 0.0
                if 885 <= f < 990:
                    pitch_e = 0.35
                if 1030 <= f < 1108:
                    yaw_e = float(np.clip(head[min(f + 8, NF - 1), 1] * 1.4, -0.55, 0.55))
                    pitch_e = -0.25
                if f >= 1330:
                    pitch_e = -0.3
            else:
                em = eye_w[f][s_]
                d = em.inverted().to_3x3() @ (tgt - em.translation)  # bone-local: X left, Y up, Z front
                yaw_e = math.atan2(d.x, d.z)
                pitch_e = math.atan2(-d.y, math.hypot(d.x, d.z))
            eye_rot[s_][f] = (float(np.clip(pitch_e, -0.6, 0.6)), float(np.clip(yaw_e, -0.75, 0.75)), 0)
    # saccades: tiny darts layered on top
    sac = np.zeros((NF, 2))
    f = 360
    r2 = random.Random(5)
    while f < NF:
        dur = r2.randint(14, 40)
        sac[f:f + dur] = (r2.uniform(-0.05, 0.05), r2.uniform(-0.07, 0.07))
        f += dur
    for s_ in "LR":
        er = eye_rot[s_]
        er[:, 0] = damped(er[:, 0], 6.0, 0.9) + sac[:, 0]
        er[:, 1] = damped(er[:, 1], 6.0, 0.9) + sac[:, 1]
        bake(rig, 'pose.bones["eye.%s"].rotation_euler' % s_, er)

    # lids: openness, blink, follow eye pitch
    eye_pitch = (eye_rot["L"][:, 0] + eye_rot["R"][:, 0]) * 0.5
    uo = np.clip(up_open * (1 - blink), -0.1, 1.2)
    lo = np.clip(lo_open * (1 - 0.85 * blink), 0, 1.2)
    up_rot = 0.16 + (-1.08 - 0.16) * uo + 0.45 * np.clip(eye_pitch, -0.3, 0.6)
    lo_rot = 0.05 + (1.25 - 0.05) * lo + 0.25 * np.clip(eye_pitch, -0.3, 0.6)
    for s_ in "LR":
        a = np.zeros((NF, 3))
        a[:, 0] = up_rot
        bake(rig, 'pose.bones["lidup.%s"].rotation_euler' % s_, a)
        b = np.zeros((NF, 3))
        b[:, 0] = lo_rot
        bake(rig, 'pose.bones["lidlo.%s"].rotation_euler' % s_, b)

    # =========================================================== PASS 3c: antenna springs
    tip_rest = rig.data.bones["ant3"].tail_local
    L = (tip_rest - rig.data.bones["ant1"].head_local).length
    target = np.array([tuple(m @ (bone_head.inverted() @ tip_rest)) for m in head_w])
    w = 2 * math.pi * 2.4
    zeta = 0.22
    dt = 1.0 / T.FPS
    x = target[0].copy()
    v = np.zeros(3)
    defl = np.zeros((NF, 3))
    for f in range(NF):
        for _ in range(6):
            h = dt / 6
            a_ = w * w * (target[f] - x) - 2 * zeta * w * v
            v = v + a_ * h
            x = x + v * h
        d = head_w[f].inverted().to_3x3() @ Vector(tuple(x - target[f]))
        dl = bone_head.to_3x3() @ d  # head-bone local -> armature rest axes
        defl[f] = tuple(dl)
    qs = {n_: [] for n_ in ("ant1", "ant2", "ant3")}
    for f in range(NF):
        dx, dy = defl[f, 0], defl[f, 1]
        bx = -math.asin(max(-0.9, min(0.9, dy / L)))
        by = math.asin(max(-0.9, min(0.9, dx / L)))
        dr = droop[f]
        for n_, share, dshare in (("ant1", 0.35, 0.35), ("ant2", 0.35, 0.55), ("ant3", 0.45, 0.7)):
            q = Quaternion(Vector((0, 1, 0)), by * share) @ Quaternion(Vector((1, 0, 0)), bx * share + dr * dshare)
            qs[n_].append(tuple(world_rot_to_local(rig, n_, q)))
    for n_ in qs:
        bake(rig, 'pose.bones["%s"].rotation_quaternion' % n_, np.array(qs[n_]))

    # =========================================================== swarm
    swarm_info = []
    C = Vector((P5[0], P5[1], 0))
    r3 = random.Random(21)
    rise_frames = []
    for k, (o, lo_) in enumerate(swarm):
        pos = np.zeros((NF, 3))
        gl = np.zeros(NF)
        if k < 8:  # ambient fireflies far out in the meadow, all film long
            ang = r3.uniform(0.4, 2.8) if k % 2 else r3.uniform(-2.6, 0.2)
            rad = r3.uniform(3.0, 7.5)
            base = Vector((rad * math.cos(ang), rad * math.sin(ang) + 1.5, 0))
            base.z = gx(base.x, base.y) + r3.uniform(0.3, 1.3)
            for i in range(3):
                pos[:, i] = base[i] + smooth_noise(100 + k * 3 + i, r3.uniform(0.01, 0.02), 0.35, 2)
            ph = r3.uniform(0, 6.28)
            per = r3.uniform(70, 130)
            gl = np.clip(np.sin(2 * math.pi * FR / per + ph) * 1.6 - 0.2, 0, 1) * 0.9
        else:
            ang = r3.uniform(0, 2 * math.pi)
            rad = r3.uniform(0.45, 2.6)
            rest = C + Vector((rad * math.cos(ang), rad * math.sin(ang), 0))
            rest.z = gx(rest.x, rest.y) + 0.03
            tr = int(1012 + (k - 8) / (len(swarm) - 8) * 95 + r3.uniform(-6, 6))
            rise_frames.append(tr)
            hgt = r3.uniform(0.25, 1.3)
            orb_r = r3.uniform(0.35, 1.25)
            orb_h = r3.uniform(0.12, 0.95)
            orb_w = r3.choice([-1, 1]) * r3.uniform(0.012, 0.03)
            orb_a0 = math.atan2(rest.y - C.y, rest.x - C.x)
            for f in range(NF):
                if f < tr:
                    p = rest.copy()
                    g = 0.0
                else:
                    u = min(1.0, (f - tr) / 70)
                    p = rest + Vector((0, 0, hgt * ease(u, "o2")))
                    g = min(1.0, (f - tr) / 14)
                # orbit blend
                ob = min(1.0, max(0.0, (f - 1130 - (k % 7) * 4) / 60))
                ob = ob * ob * (3 - 2 * ob)
                if ob > 0:
                    a = orb_a0 + orb_w * (f - 1130)
                    rr = orb_r * (1 + 0.6 * max(0, f - 1320) / 120)
                    hh = orb_h + 0.08 * math.sin(f * 0.05 + k) + 0.5 * max(0, f - 1320) / 120
                    po = C + Vector((rr * math.cos(a), rr * math.sin(a), gx(C.x, C.y) + hh))
                    p = p.lerp(po, ob)
                pos[f] = tuple(p)
                gl[f] = g
            for i in range(3):
                pos[:, i] += smooth_noise(300 + k * 3 + i, r3.uniform(0.05, 0.09), 0.035, 2) * (gl > 0)
            flick = 0.75 + 0.25 * np.sin(FR * r3.uniform(0.1, 0.25) + k)
            gl = gl * flick
        bake(o, "location", pos)
        bake(o, '["glow"]', gl)
        bake(lo_.data, "energy", gl * 0.12)
    cues_extra = sorted(rise_frames)

    # =========================================================== cameras
    def look(cam_pos, tgt):
        d = Vector(tuple(tgt)) - Vector(tuple(cam_pos))
        return d.to_track_quat("-Z", "Y").to_euler()

    headp = head_pos
    mochi_c = loc + np.array([0, 0, H * 0.55])
    cams = []

    def cam(name, f0, f1, pos_fn, tgt_fn, lens, fstop=2.8, focus_fn=None, shake=0.0):
        cd = bpy.data.cameras.new(name)
        cd.lens = lens if not callable(lens) else lens(f0)
        cd.sensor_width = 36
        cd.clip_start = 0.02
        cd.clip_end = 400
        cd.dof.use_dof = True
        cd.dof.aperture_fstop = fstop
        cd.dof.aperture_blades = 7
        co = bpy.data.objects.new(name, cd)
        cams_coll.objects.link(co)
        co.rotation_mode = "XYZ"
        P = np.zeros((NF, 3))
        R = np.zeros((NF, 3))
        Fd = np.zeros(NF)
        Ls = np.zeros(NF)
        prev = None
        for f in range(NF):
            ff = min(max(f, f0 - 2), f1 + 2)
            p = np.array(pos_fn(ff), dtype=float)
            if shake:
                p += np.array([smooth_noise(500, 0.15, shake)[ff], 0, smooth_noise(501, 0.13, shake)[ff]])
            t = np.array(tgt_fn(ff), dtype=float)
            P[f] = p
            e = look(p, t)
            if prev is not None:
                e.make_compatible(prev)
            prev = e
            R[f] = tuple(e)
            fp = focus_fn(ff) if focus_fn else headp[ff]
            Fd[f] = float(np.linalg.norm(np.array(fp) - p))
            Ls[f] = lens(ff) if callable(lens) else lens
        bake(co, "location", P)
        bake(co, "rotation_euler", R)
        bake(cd, "dof.focus_distance", Fd)
        bake(cd, "lens", Ls)
        m = sc.timeline_markers.new(name, frame=f0)
        m.camera = co
        cams.append(co)
        return co

    def lerpk(f, f0, f1, a, b, e="e"):
        u = ease(min(1, max(0, (f - f0) / (f1 - f0))), e)
        return np.array(a) * (1 - u) + np.array(b) * u

    sh = T.SHOTS
    # S1 establishing: slow crane down/push in over the meadow
    cam("CAM_S1", 0, 180, lambda f: lerpk(f, 0, 185, (2.6, -7.2, 2.1), (1.15, -3.0, 0.62), "e"),
        lambda f: lerpk(f, 0, 185, (-0.6, 4.0, 2.4), (0.1, 0.3, 0.42), "e"), lambda f: 24 + 6 * f / 180, 5.6,
        shake=0.0)
    # S2 sleeping medium
    cam("CAM_S2", 180, 300, lambda f: lerpk(f, 180, 300, (0.75, -1.45, 0.40), (0.58, -1.18, 0.33), "l"),
        lambda f: headp[f] + np.array([0.0, 0, -0.03]) + 0.25 * (np.array(hero_pos[f]) - headp[f]) * (f < 285),
        50, 2.8, shake=0.002)
    # S3 close-up face, slow push
    nose0 = nose_w[300]
    fwd0 = np.array([math.sin(T.PHI0), -math.cos(T.PHI0), 0])
    rgt0 = np.array([math.cos(T.PHI0), math.sin(T.PHI0), 0])
    cam("CAM_S3", 300, 420, lambda f: lerpk(f, 300, 420, nose0 + fwd0 * 1.05 + rgt0 * 0.22 + np.array([0, 0, 0.04]),
                                             nose0 + fwd0 * 0.92 + rgt0 * 0.18 + np.array([0, 0, 0.03]), "l"),
        lambda f: headp[f] * 0.6 + nose_w[f] * 0.4 + np.array([0, 0, 0.01]), 50, 2.8,
        focus_fn=lambda f: nose_w[f] - fwd0 * 0.04, shake=0.0015)
    # S4 take-off: medium, pans to follow
    cam("CAM_S4", 420, 600, lambda f: lerpk(f, 420, 600, (0.85, -1.85, 0.50), (-0.75, -1.95, 0.42), "e"),
        lambda f: headp[f] * 0.65 + hero_pos[f] * 0.35, 35, 4.0, shake=0.003)
    # S5 chase: side tracking
    def s5pos(f):
        x = mochi_c[f][0] * 0.85 - 0.45
        p = np.array([x, -2.25, 0.45])
        return lerpk(f, 770, 840, p, np.array([mochi_c[f][0] + 0.25, -1.55, 0.36]), "e") if f > 770 else p

    def s5tgt(f):
        t = np.array([mochi_c[f][0] - 0.18, mochi_c[f][1], 0.34])
        t[2] += 0.35 * ease(min(1, max(0, (f - 700) / 25)), "e") * (1 - ease(min(1, max(0, (f - 735) / 20)), "e"))
        return t
    cam("CAM_S5", 600, 840, s5pos, s5tgt, 30, 5.0, shake=0.004)
    # S6 sad close-up
    fs = np.array([math.sin(T.PHI_SAD), -math.cos(T.PHI_SAD), 0])
    rs = np.array([math.cos(T.PHI_SAD), math.sin(T.PHI_SAD), 0])
    c6 = np.array([loc[850][0], loc[850][1], 0.0])
    cam("CAM_S6", 840, 960, lambda f: lerpk(f, 840, 960, c6 + fs * 1.30 - rs * 0.15 + np.array([0, 0, 0.34]),
                                             c6 + fs * 1.12 - rs * 0.12 + np.array([0, 0, 0.32]), "l"),
        lambda f: headp[f] + np.array([0, 0, -0.01]), 60, 2.8, shake=0.0015)
    # S7 return of the light: wider, low, slowly rising to reveal the swarm
    cam("CAM_S7", 960, 1140, lambda f: lerpk(f, 960, 1140, c6 + fs * 1.55 - rs * 0.5 + np.array([0, 0, 0.18]),
                                              c6 + fs * 1.85 - rs * 0.25 + np.array([0, 0, 0.30]), "e"),
        lambda f: lerpk(f, 960, 1140, headp[f] + np.array([0, 0, 0.02]), headp[f] + np.array([0, 0, 0.22]), "e"),
        lambda f: 40 - 10 * ease(min(1, max(0, (f - 960) / 180)), "e"), 3.2, shake=0.002)
    # S8 the glow: low orbit
    def s8pos(f):
        a = lerpk(f, 1140, 1320, -1.05, -0.35, "l")
        base = T.PHI_SAD
        d = np.array([math.sin(base + a), -math.cos(base + a), 0])
        return c6 + d * 1.2 + np.array([0, 0, 0.24])
    cam("CAM_S8", 1140, 1320, s8pos, lambda f: headp[f] * 0.8 + mochi_c[f] * 0.2 + np.array([0, 0, 0.12]), 28, 3.5,
        shake=0.002)
    # S9 finale: pull back & crane up
    cam("CAM_S9", 1320, 1440, lambda f: lerpk(f, 1320, 1440, c6 + fs * 1.6 + rs * 0.5 + np.array([0, 0, 0.35]),
                                               c6 + fs * 4.6 + rs * 1.6 + np.array([0, 0, 2.0]), "o2"),
        lambda f: lerpk(f, 1320, 1440, headp[f] + np.array([0, 0, 0.1]), c6 + np.array([0, 1.2, 0.9]), "e"),
        30, 5.6, shake=0.0)
    sc.camera = cams[0]

    return {"swarm_rise": cues_extra, "hero_pos": hero_pos.tolist()}
