"""Mochi: a fuzzy round meadow sprite. Builds meshes, materials and a full armature rig.

Rig conventions: every 'up' bone points +Z with roll 0, so in bone-local space
  X = world X (pitch axis), Y = world Z (yaw / stretch axis), Z = world -Y (roll axis).
"""
import math
import bpy
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
import gutil as G
from gutil import rgb

R = 0.20  # body radius (m)


def smoothstep(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------ materials
def make_materials():
    M = {}
    # fuzzy body: warm apricot, lighter belly, rosy cheeks, felt bump
    m, n = G.new_mat("Mochi_Fur")
    tc = n.node("ShaderNodeTexCoord")
    sep = n.node("ShaderNodeSeparateXYZ")
    n.link((tc, "Object"), sep.inputs[0])
    # belly: front (-y) and lower
    belly = n.math("MULTIPLY", (sep, "Y"), -8.0)
    belly = n.math("ADD", belly, -0.85, clamp=True)
    lowz = n.math("MULTIPLY", (sep, "Z"), -5.0)
    lowz = n.math("ADD", lowz, 1.6, clamp=True)
    bfac = n.math("MULTIPLY", belly, lowz, clamp=True)
    base, cream = rgb("#f08a3c"), rgb("#ffd7a3")
    col = n.mix(bfac, base, cream)
    # top slightly deeper
    topf = n.math("MULTIPLY", (sep, "Z"), 3.0)
    topf = n.math("ADD", topf, -0.85, clamp=True)
    col = n.mix(topf, col, rgb("#d8642a"))
    # cheeks: two soft blobs
    cheek_total = None
    for sx in (-1, 1):
        d = n.node("ShaderNodeVectorMath", operation="DISTANCE")
        n.link((tc, "Object"), d.inputs[0])
        d.inputs[1].default_value = (sx * 0.118, -0.155, 0.135)
        f = n.math("MULTIPLY", (d, "Value"), -1 / 0.045)
        f = n.math("ADD", f, 1.0, clamp=True)
        f = n.math("POWER", f, 1.5)
        cheek_total = f if cheek_total is None else n.math("ADD", cheek_total, f, clamp=True)
    ck = n.math("MULTIPLY", cheek_total, 0.75)
    col = n.mix(ck, col, rgb("#ff6f7d"))
    # fine fur noise variation
    noise = n.node("ShaderNodeTexNoise", in_Scale=900.0, in_Detail=2.0)
    n.link((tc, "Object"), noise.inputs["Vector"])
    noise2 = n.node("ShaderNodeTexNoise", in_Scale=60.0, in_Detail=3.0)
    n.link((tc, "Object"), noise2.inputs["Vector"])
    nv = n.math("MULTIPLY", (noise2, "Fac"), 0.16)
    nv = n.math("ADD", nv, 0.92)
    colf = n.node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
    colf.inputs[0].default_value = 1.0
    n.link(col, colf.inputs[6])
    gray = n.node("ShaderNodeCombineColor")
    for i in range(3):
        n.link(nv, gray.inputs[i])
    n.link(gray, colf.inputs[7])
    bump = n.node("ShaderNodeBump", in_Strength=0.06, in_Distance=0.001)
    n.link((noise, "Fac"), bump.inputs["Height"])
    tc.name = "FurCoords"
    p = n.principled(Roughness=0.62)
    n.link((colf, 2), p.inputs["Base Color"])
    p.inputs["Subsurface Weight"].default_value = 0.35
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.45, 0.25)
    p.inputs["Subsurface Scale"].default_value = 0.03
    p.inputs["Sheen Weight"].default_value = 0.9
    p.inputs["Sheen Roughness"].default_value = 0.35
    p.inputs["Sheen Tint"].default_value = rgb("#ffe0c0")
    n.link(bump, p.inputs["Normal"])
    n.output(p)
    M["fur"] = m
    lid = m.copy()
    lid.name = "Mochi_Lid"
    lid.node_tree.nodes["Principled BSDF"].inputs["Subsurface Weight"].default_value = 0.0
    M["lid"] = lid

    # eye: sclera / iris / pupil from object-space direction, glossy coat
    m, n = G.new_mat("Mochi_Eye")
    tc = n.node("ShaderNodeTexCoord")
    nrm = n.node("ShaderNodeVectorMath", operation="NORMALIZE")
    n.link((tc, "Object"), nrm.inputs[0])
    sep = n.node("ShaderNodeSeparateXYZ")
    n.link(nrm, sep.inputs[0])
    f = n.math("MULTIPLY", (sep, "Y"), -1.0)  # 1 at front
    pupil = n.node("ShaderNodeValue", name="PupilSize", label="PupilSize")
    pupil.outputs[0].default_value = 0.30  # radians
    pc = n.math("COSINE", pupil)
    irisc = math.cos(0.60)
    # iris radial streaks
    vor = n.node("ShaderNodeTexNoise", in_Scale=40.0, in_Detail=2.0)
    stretch = n.node("ShaderNodeVectorMath", operation="MULTIPLY")
    n.link(nrm, stretch.inputs[0])
    stretch.inputs[1].default_value = (1.0, 0.05, 1.0)
    n.link(stretch, vor.inputs["Vector"])
    irisr = n.node("ShaderNodeMapRange", in_From_Min=irisc, in_From_Max=1.0)
    n.link(f, irisr.inputs[0])
    iris = n.ramp(irisr, [(0.0, rgb("#0b3a3e")), (0.08, rgb("#11666a")), (0.45, rgb("#2fa39a")),
                          (0.75, rgb("#e3c15a")), (1.0, rgb("#e8b74a"))])
    irisn = n.mix((vor, "Fac"), iris, rgb("#0d4d50"), "OVERLAY")
    irisn[0].inputs[0].default_value = 0.45
    # sclera with slight edge shading
    scl = n.ramp(f, [(0.0, rgb("#c9b8b0")), (0.5, rgb("#f4efe9")), (1.0, rgb("#fbf8f4"))])
    irism = n.node("ShaderNodeMapRange", in_From_Min=irisc - 0.006, in_From_Max=irisc + 0.004)
    n.link(f, irism.inputs[0])
    col = n.mix(irism, scl, irisn)
    pmin = n.math("SUBTRACT", pc, 0.004)
    pmax = n.math("ADD", pc, 0.004)
    pm = n.node("ShaderNodeMapRange")
    n.link(f, pm.inputs[0])
    n.link(pmin, pm.inputs[1])
    n.link(pmax, pm.inputs[2])
    col = n.mix(pm, col, rgb("#050506"))
    p = n.principled(Roughness=0.35)
    n.link(col, p.inputs["Base Color"])
    p.inputs["Coat Weight"].default_value = 1.0
    p.inputs["Coat Roughness"].default_value = 0.015
    p.inputs["Coat IOR"].default_value = 1.45
    p.inputs["Subsurface Weight"].default_value = 0.1
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.5, 0.4)
    p.inputs["Subsurface Scale"].default_value = 0.005
    n.output(p)
    M["eye"] = m

    m, n = G.new_mat("Mochi_Mouth")
    uv = n.node("ShaderNodeUVMap")
    sep = n.node("ShaderNodeSeparateXYZ")
    n.link(uv, sep.inputs[0])
    col = n.ramp((sep, "Y"), [(0.0, rgb("#3a0a12")), (0.45, rgb("#4f0f1a")), (0.8, rgb("#c94a5a")),
                             (1.0, rgb("#d9606a"))])
    p = n.principled(Roughness=0.4)
    n.link(col, p.inputs["Base Color"])
    p.inputs["Subsurface Weight"].default_value = 0.2
    n.output(p)
    M["mouth"] = m

    m, n = G.new_mat("Mochi_Brow")
    p = n.principled(**{"Base Color": rgb("#7a3417"), "Roughness": 0.7})
    p.inputs["Sheen Weight"].default_value = 0.6
    n.output(p)
    M["brow"] = m

    m, n = G.new_mat("Mochi_Stalk")
    p = n.principled(**{"Base Color": rgb("#e0763a"), "Roughness": 0.55})
    p.inputs["Subsurface Weight"].default_value = 0.3
    p.inputs["Subsurface Scale"].default_value = 0.01
    p.inputs["Sheen Weight"].default_value = 0.6
    n.output(p)
    M["stalk"] = m

    # antenna bulb: glow amount comes from the object's custom property 'glow'
    m, n = G.new_mat("Mochi_Bulb")
    attr = n.node("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="glow")
    lw = n.node("ShaderNodeLayerWeight", in_Blend=0.35)
    em = n.math("MULTIPLY", (attr, "Fac"), 18.0)
    core = n.math("SUBTRACT", 1.0, (lw, "Facing"))
    core = n.math("ADD", core, 0.35)
    em = n.math("MULTIPLY", em, core)
    p = n.principled(**{"Base Color": rgb("#ffe6a0"), "Roughness": 0.25})
    p.inputs["Subsurface Weight"].default_value = 0.8
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.8, 0.3)
    p.inputs["Subsurface Scale"].default_value = 0.02
    p.inputs["Coat Weight"].default_value = 0.6
    p.inputs["Emission Color"].default_value = rgb("#ffd36a")
    n.link(em, p.inputs["Emission Strength"])
    n.output(p)
    M["bulb"] = m
    return M


# ------------------------------------------------------------------ geometry
def body_shape(p):
    x, y, z = p
    w = 1.0 + 0.10 * (-z)          # pear: wider at the bottom
    if z < -0.72:                   # flat-ish seat
        z = -0.72 - (-0.72 - z) * 0.3
    belly = 1.0 + 0.04 * max(0.0, -y) * (1 - abs(z))
    return Vector((x * R * w, y * R * w * 0.93 * belly, z * R * 1.06))


def build(coll):
    M = make_materials()
    obj = {}

    # ---- body
    body = G.uv_sphere("Mochi_Body", u=64, v=40, coll=coll, fn=body_shape)
    zmin = min(v.co.z for v in body.data.vertices)
    for v in body.data.vertices:
        v.co.z -= zmin
    body.data.update()
    H = max(v.co.z for v in body.data.vertices)
    center = Vector((0, 0, H * 0.5))
    G.assign(body, M["fur"])
    G.subsurf(body, 1, 2)
    obj["body"] = body
    M["fur"].node_tree.nodes["FurCoords"].object = body
    M["lid"].node_tree.nodes["FurCoords"].object = body

    me = body.data
    bvh = BVHTree.FromPolygons([v.co.copy() for v in me.vertices], [tuple(p.vertices) for p in me.polygons])

    def surf(az, el, origin=center):
        d = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
        hit = bvh.ray_cast(origin + d * 0.6, -d)
        return hit[0], d

    # ---- eyes
    ER = 0.057
    eye_info = {}
    for side, sx in (("L", 1), ("R", -1)):
        P, d = surf(sx * 0.37, 0.20)
        c = P - d * ER * 0.42
        eye = G.uv_sphere("Mochi_Eye." + side, radius=ER, u=48, v=32, coll=coll)
        eye.location = c
        G.assign(eye, M["eye"])
        G.subsurf(eye, 0, 1)
        obj["eye." + side] = eye
        eye_info[side] = c
        # lids: hemisphere shells (upper: z>=0, lower: z<=0), solidified, body fur material
        for lid, zs in (("up", 1), ("lo", -1)):
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=ER * 1.02)
            kill = [v for v in bm.verts if v.co.z * zs < -1e-5]
            bmesh.ops.delete(bm, geom=kill, context="VERTS")
            lo = G.bm_obj("Mochi_Lid%s.%s" % (lid, side), bm, coll)
            lo.location = c
            G.assign(lo, M["lid"])
            s = lo.modifiers.new("Thick", "SOLIDIFY")
            s.thickness = 0.0035
            s.offset = 1.0
            s.use_even_offset = True
            G.subsurf(lo, 1, 2)
            obj["lid%s.%s" % (lid, side)] = lo

    # ---- brows: small curved beans above each eye
    for side, sx in (("L", 1), ("R", -1)):
        pts, rad = [], []
        for i in range(9):
            t = i / 8
            az = sx * (0.20 + 0.36 * t)
            el = 0.66 + 0.05 * math.sin(math.pi * t) - 0.06 * t
            P, d = surf(az, el)
            pts.append(P + d * 0.004)
            rad.append(0.0105 * (0.55 + 0.45 * math.sin(math.pi * (0.15 + 0.7 * t))))
        b = G.tube("Mochi_Brow." + side, pts, rad, seg=12, coll=coll)
        G.assign(b, M["brow"])
        G.subsurf(b, 1, 2)
        obj["brow." + side] = b

    # ---- mouth: a surface decal with expression shape keys
    NS, NT = 41, 9
    mouth_el = -0.13

    def shape_fns(name):
        if name == "Basis":      # small closed smile
            w = 0.20
            up = lambda s: 0.075 * s * s - 0.012
            lo = lambda s: up(s) - 0.018 * (1 - s * s) ** 1.2
        elif name == "smile":    # big open grin
            w = 0.30
            up = lambda s: 0.10 * s * s - 0.035
            lo = lambda s: up(s) - 0.17 * (1 - s * s) ** 0.9
        elif name == "open":     # surprised gasp
            w = 0.16
            up = lambda s: 0.035 * (1 - s * s) ** 0.6 - 0.005
            lo = lambda s: -0.03 - 0.12 * (1 - s * s) ** 0.7
        elif name == "oo":       # small round 'ooh'
            w = 0.085
            up = lambda s: 0.045 * (1 - s * s) ** 0.5
            lo = lambda s: -0.065 * (1 - s * s) ** 0.5
        elif name == "frown":    # sad
            w = 0.17
            up = lambda s: -0.07 * s * s + 0.02
            lo = lambda s: up(s) - 0.02 * (1 - s * s) ** 1.2
        elif name == "wide":     # mouth corners stretched (grimace/effort)
            w = 0.27
            up = lambda s: 0.02 * s * s - 0.005
            lo = lambda s: up(s) - 0.05 * (1 - s * s) ** 0.8
        return w, up, lo

    def mouth_verts(name):
        w, up, lo = shape_fns(name)
        vs = []
        for j in range(NT):
            t = j / (NT - 1)
            for i in range(NS):
                s = -1 + 2 * i / (NS - 1)
                el = mouth_el + up(s) * (1 - t) + lo(s) * t
                P, d = surf(s * w, el)
                vs.append(P + d * 0.0012)
        return vs

    faces = []
    for j in range(NT - 1):
        for i in range(NS - 1):
            a = j * NS + i
            faces.append((a, a + 1, a + 1 + NS, a + NS))
    mouth = G.mesh_obj("Mochi_Mouth", mouth_verts("Basis"), faces, coll)
    uvl = mouth.data.uv_layers.new(name="UVMap")
    for poly in mouth.data.polygons:
        for li in poly.loop_indices:
            vi = mouth.data.loops[li].vertex_index
            j, i = divmod(vi, NS)
            uvl.data[li].uv = (i / (NS - 1), j / (NT - 1))
    mouth.shape_key_add(name="Basis")
    for nm in ("smile", "open", "oo", "frown", "wide"):
        sk = mouth.shape_key_add(name=nm, from_mix=False)
        for k, v in enumerate(mouth_verts(nm)):
            sk.data[k].co = v
    G.assign(mouth, M["mouth"])
    obj["mouth"] = mouth

    # ---- antenna: stalk curving up/back then forward, bulb at tip
    P0, d0 = surf(0.0, 1.25)
    base = P0 - d0 * 0.01
    ant_pts = []
    for i in range(13):
        t = i / 12
        ant_pts.append(base + Vector((0, 0.035 * math.sin(math.pi * t) - 0.05 * t * t, 0.16 * t)))
    ant_rad = [0.011 * (1 - 0.45 * i / 12) for i in range(13)]
    stalk = G.tube("Mochi_Antenna", ant_pts, ant_rad, seg=12, coll=coll)
    G.assign(stalk, M["stalk"])
    G.subsurf(stalk, 1, 2)
    obj["antenna"] = stalk
    tip = ant_pts[-1]
    bulb = G.uv_sphere("Mochi_Bulb", radius=0.027, u=32, v=16, coll=coll)
    bulb.location = tip + Vector((0, -0.008, 0.016))
    bulb.scale = (1, 1, 1.12)
    bulb["glow"] = 0.0
    G.assign(bulb, M["bulb"])
    G.subsurf(bulb, 1, 2)
    obj["bulb"] = bulb

    # ---- arms
    arm_info = {}
    for side, sx in (("L", 1), ("R", -1)):
        P, d = surf(sx * 1.45, -0.10)
        sh = P - d * 0.02
        el = sh + Vector((sx * 0.04, -0.012, -0.05))
        hand = el + Vector((sx * 0.022, -0.02, -0.048))
        pts, rad = [], []
        for i in range(10):
            t = i / 9
            p = sh.lerp(el, t * 2) if t <= 0.5 else el.lerp(hand, (t - 0.5) * 2)
            pts.append(p)
            rad.append(0.025 - 0.005 * t + 0.004 * smoothstep(0.7, 1.0, t))
        a = G.tube("Mochi_Arm." + side, pts, rad, seg=14, coll=coll)
        G.assign(a, M["fur"])
        G.subsurf(a, 1, 2)
        obj["arm." + side] = a
        arm_info[side] = (sh, el, hand)

    # ---- feet
    feet = {}
    for side, sx in (("L", 1), ("R", -1)):
        f = G.uv_sphere("Mochi_Foot." + side, u=32, v=16, coll=coll,
                        fn=lambda p: Vector((p.x * 0.045, p.y * 0.06, p.z * 0.026)))
        f.location = (sx * 0.075, -0.115, 0.022)
        f.rotation_euler = (0, 0, sx * -0.25)
        G.assign(f, M["fur"])
        G.subsurf(f, 1, 2)
        obj["foot." + side] = f
        feet[side] = Vector(f.location)

    # ------------------------------------------------------------- armature
    arm_data = bpy.data.armatures.new("Mochi_RigData")
    rig = bpy.data.objects.new("Mochi_Rig", arm_data)
    coll.objects.link(rig)
    arm_data.display_type = "STICK"
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def bone(name, head, tail, parent=None, roll=0.0, deform=True):
        b = eb.new(name)
        b.head, b.tail, b.roll = Vector(head), Vector(tail), roll
        if parent:
            b.parent = eb[parent]
        b.use_deform = deform
        return b

    up = Vector((0, 0, 1))
    bone("root", (0, 0, 0), (0, 0, 0.1), deform=False)
    bone("body", (0, 0, 0), (0, 0, H * 0.45), "root")
    bone("head", (0, 0, H * 0.45), (0, 0, H), "body")
    for side in ("L", "R"):
        c = eye_info[side]
        bone("eye." + side, c, c + up * 0.04, "head", deform=False)
        bone("lidup." + side, c, c + up * 0.04, "head", deform=False)
        bone("lidlo." + side, c, c + up * 0.04, "head", deform=False)
        bc = sum((v.co for v in obj["brow." + side].data.vertices), Vector()) / len(obj["brow." + side].data.vertices)
        bone("brow." + side, bc, bc + up * 0.03, "head", deform=False)
        sh, elb, hand = arm_info[side]
        bone("arm." + side, sh, elb, "body")
        bone("forearm." + side, elb, hand, "arm." + side).use_connect = True
        fp = feet[side]
        bone("foot." + side, fp, fp + up * 0.04, "root", deform=False)
    mc = sum((v.co for v in mouth.data.vertices), Vector()) / len(mouth.data.vertices)
    bone("mouth", mc, mc + up * 0.03, "head", deform=False)
    bone("ant1", ant_pts[0], ant_pts[4], "head")
    bone("ant2", ant_pts[4], ant_pts[8], "ant1").use_connect = True
    bone("ant3", ant_pts[8], ant_pts[12], "ant2").use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")

    # expression sliders live on the rig as custom properties
    for nm, d in (("smile", 0.0), ("open", 0.0), ("oo", 0.0), ("frown", 0.0), ("wide", 0.0),
                  ("pupil", 0.30), ("glow", 0.0)):
        rig[nm] = d
        ui = rig.id_properties_ui(nm)
        ui.update(min=0.0, max=1.0 if nm != "pupil" else 0.6, soft_min=0.0, soft_max=1.0)

    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"

    # ---- skinning
    def vg_weights(o, groups):
        for gname in groups:
            o.vertex_groups.new(name=gname)
        for v in o.data.vertices:
            ws = groups_fn(o, v.co)
            for gname, w in ws.items():
                if w > 0:
                    o.vertex_groups[gname].add([v.index], w, "REPLACE")
        mod = o.modifiers.new("Armature", "ARMATURE")
        mod.object = rig
        # armature before subsurf / solidify
        while o.modifiers.find("Armature") > 0:
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.modifier_move_up(modifier="Armature")

    def groups_fn(o, co):
        if o is body:
            w = smoothstep(H * 0.36, H * 0.62, co.z)
            return {"body": 1 - w, "head": w}
        if o.name.startswith("Mochi_Arm"):
            side = o.name[-1]
            sh, elb, hand = arm_info[side]
            axis = hand - sh
            t = (co - sh).dot(axis) / axis.length_squared
            w = smoothstep(0.35, 0.6, t)
            return {"arm." + side: 1 - w, "forearm." + side: w}
        if o is stalk:
            t = (co.z - ant_pts[0].z) / (ant_pts[-1].z - ant_pts[0].z)
            w1 = 1 - smoothstep(0.2, 0.42, t)
            w3 = smoothstep(0.58, 0.8, t)
            return {"ant1": w1, "ant2": max(0.0, 1 - w1 - w3), "ant3": w3}
        return {}

    vg_weights(body, ["body", "head"])
    for side in ("L", "R"):
        vg_weights(obj["arm." + side], ["arm." + side, "forearm." + side])
    vg_weights(stalk, ["ant1", "ant2", "ant3"])

    # rigid parts parented to bones
    for side in ("L", "R"):
        G.set_parent_keep(obj["eye." + side], rig, "eye." + side)
        G.set_parent_keep(obj["lidup." + side], rig, "lidup." + side)
        G.set_parent_keep(obj["lidlo." + side], rig, "lidlo." + side)
        G.set_parent_keep(obj["brow." + side], rig, "brow." + side)
        G.set_parent_keep(obj["foot." + side], rig, "foot." + side)
    G.set_parent_keep(mouth, rig, "mouth")
    G.set_parent_keep(bulb, rig, "ant3")
    for o in (body, stalk, obj["arm.L"], obj["arm.R"]):
        o.parent = rig

    # ---- drivers: rig sliders -> mouth shape keys, pupil size, bulb glow
    def drive(id_block, path, prop, index=-1):
        fc = id_block.driver_add(path, index) if index >= 0 else id_block.driver_add(path)
        dr = fc.driver
        dr.type = "AVERAGE"
        v = dr.variables.new()
        v.type = "SINGLE_PROP"
        v.targets[0].id = rig
        v.targets[0].data_path = '["%s"]' % prop
        return fc

    for nm in ("smile", "open", "oo", "frown", "wide"):
        drive(mouth.data.shape_keys, 'key_blocks["%s"].value' % nm, nm)
    pnode = M["eye"].node_tree.nodes["PupilSize"]
    drive(M["eye"].node_tree, 'nodes["PupilSize"].outputs[0].default_value', "pupil")
    drive(bulb, '["glow"]', "glow")

    # bulb light
    ld = bpy.data.lights.new("Mochi_BulbLight", "POINT")
    ld.energy = 0.0
    ld.color = (1.0, 0.78, 0.38)
    ld.shadow_soft_size = 0.03
    lo = bpy.data.objects.new("Mochi_BulbLight", ld)
    coll.objects.link(lo)
    lo.location = bulb.location + Vector((0, -0.04, 0.0))
    G.set_parent_keep(lo, rig, "ant3")
    fc = ld.driver_add("energy")
    fc.driver.type = "SCRIPTED"
    fc.driver.expression = "g*4.0"
    fc.driver.use_self = False
    v = fc.driver.variables.new()
    v.name = "g"
    v.targets[0].id = rig
    v.targets[0].data_path = '["glow"]'
    obj["bulb_light"] = lo

    Pn, dn = surf(0.0, 0.05)
    obj["nose"] = Pn + dn * 0.013
    obj["bulb_top"] = bulb.matrix_world.translation + Vector((0, -0.004, 0.034))
    obj["rig"] = rig
    obj["H"] = H
    obj["eye_center"] = eye_info
    return obj
