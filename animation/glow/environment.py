"""Moonlit meadow: terrain, grass, hero mushroom, glow-shrooms, rocks, flowers, trees, sky, moon, fireflies."""
import math
import random
import bpy
import bmesh
from mathutils import Vector, noise
import gutil as G
from gutil import rgb

HERO_MUSH = Vector((0.30, 0.42, 0.0))


def height(x, y):
    d = math.hypot(x, y)
    flat = min(1.0, max(0.0, (d - 2.5) / 6.0))
    h = 0.06 * noise.noise(Vector((x * 0.6, y * 0.6, 0.3)))
    h += flat * (0.6 * noise.noise(Vector((x * 0.08, y * 0.08, 1.7))) + 0.25 * noise.noise(Vector((x * 0.25, y * 0.25, 3.1))))
    # rising hills far behind the mushroom (toward +y)
    h += max(0.0, (y - 9.0)) * 0.08 * (1 + 0.5 * noise.noise(Vector((x * 0.05, 4.0, 0))))
    return h


# ------------------------------------------------------------------ materials
def materials():
    M = {}
    m, n = G.new_mat("Ground")
    tc = n.node("ShaderNodeTexCoord")
    nz = n.node("ShaderNodeTexNoise", in_Scale=0.8, in_Detail=6.0)
    n.link((tc, "Object"), nz.inputs[0])
    col = n.ramp((nz, "Fac"), [(0.3, rgb("#2a4a30")), (0.55, rgb("#3b6438")), (0.75, rgb("#566436"))])
    nz2 = n.node("ShaderNodeTexNoise", in_Scale=30.0, in_Detail=4.0)
    n.link((tc, "Object"), nz2.inputs[0])
    bump = n.node("ShaderNodeBump", in_Strength=0.4)
    n.link((nz2, "Fac"), bump.inputs["Height"])
    p = n.principled(Roughness=0.9)
    n.link(col, p.inputs["Base Color"])
    n.link(bump, p.inputs["Normal"])
    n.output(p)
    M["ground"] = m

    m, n = G.new_mat("Grass")
    hi = n.node("ShaderNodeHairInfo")
    rnd = n.node("ShaderNodeObjectInfo")
    col = n.ramp((hi, "Random"), [(0.0, rgb("#3a7a3e")), (0.5, rgb("#4f9a48")), (0.85, rgb("#7fb04a")),
                                  (1.0, rgb("#a8b85a"))])
    tipc = n.mix((hi, "Intercept"), rgb("#1e4024"), col)
    p = n.principled(Roughness=0.55)
    n.link(tipc, p.inputs["Base Color"])
    p.inputs["Subsurface Weight"].default_value = 0.0
    p.inputs["Transmission Weight"].default_value = 0.0
    p.inputs["Sheen Weight"].default_value = 0.3
    n.output(p)
    M["grass"] = m

    # hero mushroom cap: red-orange with cream spots, translucent-ish
    m, n = G.new_mat("MushCap")
    tc = n.node("ShaderNodeTexCoord")
    vor = n.node("ShaderNodeTexVoronoi", in_Scale=5.5, feature="F1")
    vor.inputs["Randomness"].default_value = 0.9
    n.link((tc, "Object"), vor.inputs["Vector"])
    spot = n.node("ShaderNodeMapRange", in_From_Min=0.24, in_From_Max=0.20)
    n.link((vor, "Distance"), spot.inputs[0])
    sep = n.node("ShaderNodeSeparateXYZ")
    n.link((tc, "Object"), sep.inputs[0])
    geo = n.node("ShaderNodeNewGeometry")
    vt = n.node("ShaderNodeVectorTransform", vector_type="NORMAL", convert_from="WORLD", convert_to="OBJECT")
    n.link((geo, "Normal"), vt.inputs[0])
    sepn = n.node("ShaderNodeSeparateXYZ")
    n.link(vt, sepn.inputs[0])
    under = n.node("ShaderNodeMapRange", in_From_Min=-0.15, in_From_Max=0.1)
    n.link((sepn, "Z"), under.inputs[0])
    capc = n.ramp((sep, "Z"), [(0.0, rgb("#9a1e18")), (0.2, rgb("#c93224")), (0.34, rgb("#e2502c"))])
    c1 = n.mix(spot, capc, rgb("#fbe9cf"))
    c2 = n.mix(under, rgb("#e9d3b0"), c1)
    nz = n.node("ShaderNodeTexNoise", in_Scale=25.0)
    n.link((tc, "Object"), nz.inputs[0])
    bump = n.node("ShaderNodeBump", in_Strength=0.15)
    n.link((nz, "Fac"), bump.inputs["Height"])
    p = n.principled(Roughness=0.42)
    n.link(c2, p.inputs["Base Color"])
    p.inputs["Subsurface Weight"].default_value = 0.4
    p.inputs["Subsurface Radius"].default_value = (1.0, 0.3, 0.2)
    p.inputs["Subsurface Scale"].default_value = 0.05
    p.inputs["Coat Weight"].default_value = 0.3
    p.inputs["Coat Roughness"].default_value = 0.2
    n.link(bump, p.inputs["Normal"])
    n.output(p)
    M["cap"] = m

    m, n = G.new_mat("MushStem")
    tc = n.node("ShaderNodeTexCoord")
    nz = n.node("ShaderNodeTexNoise", in_Scale=12.0, in_Detail=5.0)
    st = n.node("ShaderNodeVectorMath", operation="MULTIPLY")
    n.link((tc, "Object"), st.inputs[0])
    st.inputs[1].default_value = (6.0, 6.0, 0.4)
    n.link(st, nz.inputs[0])
    col = n.ramp((nz, "Fac"), [(0.3, rgb("#d9c7a3")), (0.7, rgb("#f3e6c8"))])
    bump = n.node("ShaderNodeBump", in_Strength=0.3)
    n.link((nz, "Fac"), bump.inputs["Height"])
    p = n.principled(Roughness=0.6)
    n.link(col, p.inputs["Base Color"])
    p.inputs["Subsurface Weight"].default_value = 0.3
    p.inputs["Subsurface Scale"].default_value = 0.03
    n.link(bump, p.inputs["Normal"])
    n.output(p)
    M["stem"] = m

    # bioluminescent cyan mushrooms
    m, n = G.new_mat("GlowShroom")
    lw = n.node("ShaderNodeLayerWeight", in_Blend=0.4)
    em = n.math("MULTIPLY", (lw, "Facing"), 3.0)
    em = n.math("ADD", em, 1.2)
    p = n.principled(**{"Base Color": rgb("#7fe8f0"), "Roughness": 0.3})
    p.inputs["Subsurface Weight"].default_value = 0.6
    p.inputs["Emission Color"].default_value = rgb("#3fd8ff")
    n.link(em, p.inputs["Emission Strength"])
    n.output(p)
    M["glowshroom"] = m

    m, n = G.new_mat("Rock")
    tc = n.node("ShaderNodeTexCoord")
    nz = n.node("ShaderNodeTexNoise", in_Scale=6.0, in_Detail=8.0)
    n.link((tc, "Object"), nz.inputs[0])
    sep = n.node("ShaderNodeSeparateXYZ")
    n.link((tc, "Normal"), sep.inputs[0])
    moss = n.node("ShaderNodeMapRange", in_From_Min=0.45, in_From_Max=0.85)
    n.link((sep, "Z"), moss.inputs[0])
    rc = n.ramp((nz, "Fac"), [(0.3, rgb("#4a4a52")), (0.7, rgb("#6f6d72"))])
    mossn = n.math("MULTIPLY", moss, (nz, "Fac"))
    mossn = n.math("MULTIPLY", mossn, 2.2, clamp=True)
    c = n.mix(mossn, rc, rgb("#3f6a2c"))
    bump = n.node("ShaderNodeBump", in_Strength=0.6)
    n.link((nz, "Fac"), bump.inputs["Height"])
    p = n.principled(Roughness=0.85)
    n.link(c, p.inputs["Base Color"])
    n.link(bump, p.inputs["Normal"])
    n.output(p)
    M["rock"] = m

    for nm, c in (("Petal", "#dfe8ff"), ("PetalPink", "#ffb3d0"), ("FlowerCore", "#ffcc33"),
                  ("Stem", "#2f6a2a"), ("TreeFar", "#0f2131"), ("TreeMid", "#14301f"), ("Trunk", "#2a1f1a")):
        m, n = G.new_mat(nm)
        p = n.principled(**{"Base Color": rgb(c), "Roughness": 0.6})
        if nm.startswith("Petal"):
            p.inputs["Subsurface Weight"].default_value = 0.5
            p.inputs["Sheen Weight"].default_value = 0.5
        n.output(p)
        M[nm] = m

    m, n = G.new_mat("Moon")
    tc = n.node("ShaderNodeTexCoord")
    nz = n.node("ShaderNodeTexNoise", in_Scale=2.5, in_Detail=6.0)
    n.link((tc, "Object"), nz.inputs[0])
    c = n.ramp((nz, "Fac"), [(0.35, rgb("#c9d4ee")), (0.6, rgb("#fffaf0"))])
    em = n.node("ShaderNodeEmission", in_Strength=6.0)
    n.link(c, em.inputs[0])
    n.output(em)
    M["moon"] = m

    # firefly glow (strength from object property 'glow')
    m, n = G.new_mat("FireflyGlow")
    attr = n.node("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="glow")
    s = n.math("MULTIPLY", (attr, "Fac"), 14.0)
    em = n.node("ShaderNodeEmission")
    em.inputs[0].default_value = rgb("#ffe27a")
    n.link(s, em.inputs[1])
    n.output(em)
    M["ffglow"] = m

    m, n = G.new_mat("FireflyBody")
    p = n.principled(**{"Base Color": rgb("#2a1a14"), "Roughness": 0.35})
    p.inputs["Coat Weight"].default_value = 0.8
    n.output(p)
    M["ffbody"] = m
    m, n = G.new_mat("FireflyHead")
    p = n.principled(**{"Base Color": rgb("#e0582a"), "Roughness": 0.4})
    n.output(p)
    M["ffhead"] = m

    m, n = G.new_mat("FireflyWing")
    lw = n.node("ShaderNodeLayerWeight", in_Blend=0.3)
    gl = n.node("ShaderNodeBsdfGlossy", in_Roughness=0.15)
    gl.inputs[0].default_value = rgb("#cfe6ff")
    tr = n.node("ShaderNodeBsdfTransparent")
    mx = n.node("ShaderNodeMixShader")
    f = n.math("ADD", (lw, "Facing"), 0.15, clamp=True)
    n.link(f, mx.inputs[0])
    n.link(tr, mx.inputs[1])
    n.link(gl, mx.inputs[2])
    n.output(mx)
    M["ffwing"] = m
    return M


# ------------------------------------------------------------------ builders
def build_world(sc):
    w = bpy.data.worlds.new("NightSky")
    sc.world = w
    t = w.node_tree
    t.nodes.clear()
    out = t.nodes.new("ShaderNodeOutputWorld")
    tc = t.nodes.new("ShaderNodeTexCoord")
    sep = t.nodes.new("ShaderNodeSeparateXYZ")
    t.links.new(tc.outputs["Generated"], sep.inputs[0])
    grad = t.nodes.new("ShaderNodeValToRGB")
    el = grad.color_ramp.elements
    el[0].position, el[0].color = 0.0, rgb("#1b3a5c")
    el[1].position, el[1].color = 0.35, rgb("#06101f")
    e = el.new(0.08)
    e.color = rgb("#123056")
    t.links.new(sep.outputs["Z"], grad.inputs[0])
    # stars
    vor = t.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 420.0
    vor.inputs["Randomness"].default_value = 1.0
    t.links.new(tc.outputs["Generated"], vor.inputs["Vector"])
    st = t.nodes.new("ShaderNodeMapRange")
    st.inputs[1].default_value = 0.06
    st.inputs[2].default_value = 0.0
    t.links.new(vor.outputs["Distance"], st.inputs[0])
    rnd = t.nodes.new("ShaderNodeMath")
    rnd.operation = "GREATER_THAN"
    rnd.inputs[1].default_value = 0.72
    t.links.new(vor.outputs["Color"], rnd.inputs[0])
    sm = t.nodes.new("ShaderNodeMath")
    sm.operation = "MULTIPLY"
    t.links.new(st.outputs[0], sm.inputs[0])
    t.links.new(rnd.outputs[0], sm.inputs[1])
    abv = t.nodes.new("ShaderNodeMapRange")
    abv.inputs[1].default_value = 0.0
    abv.inputs[2].default_value = 0.12
    t.links.new(sep.outputs["Z"], abv.inputs[0])
    sm2 = t.nodes.new("ShaderNodeMath")
    sm2.operation = "MULTIPLY"
    t.links.new(sm.outputs[0], sm2.inputs[0])
    t.links.new(abv.outputs[0], sm2.inputs[1])
    sm3 = t.nodes.new("ShaderNodeMath")
    sm3.operation = "MULTIPLY"
    sm3.inputs[1].default_value = 3.0
    t.links.new(sm2.outputs[0], sm3.inputs[0])
    add = t.nodes.new("ShaderNodeMix")
    add.data_type = "RGBA"
    add.blend_type = "ADD"
    t.links.new(sm3.outputs[0], add.inputs[0])
    t.links.new(grad.outputs[0], add.inputs[6])
    add.inputs[7].default_value = (1.0, 0.95, 0.85, 1)
    bg = t.nodes.new("ShaderNodeBackground")
    bg.inputs[1].default_value = 1.0
    t.links.new(add.outputs[2], bg.inputs[0])
    # light paths see a dimmer, flat ambient (keeps shadows deep blue)
    lp = t.nodes.new("ShaderNodeLightPath")
    bg2 = t.nodes.new("ShaderNodeBackground")
    bg2.inputs[0].default_value = rgb("#2c4f80")
    bg2.inputs[1].default_value = 0.9
    mix = t.nodes.new("ShaderNodeMixShader")
    t.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    t.links.new(bg2.outputs[0], mix.inputs[1])
    t.links.new(bg.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs[0])
    return w


def build(sc, coll):
    M = materials()
    random.seed(7)
    E = {"mat": M}

    # ---- terrain
    N, S = 220, 60.0
    verts, faces = [], []
    for j in range(N + 1):
        for i in range(N + 1):
            # denser sampling near the center
            u = -1 + 2 * i / N
            v = -1 + 2 * j / N
            x = math.copysign(abs(u) ** 1.7, u) * S / 2
            y = math.copysign(abs(v) ** 1.7, v) * S / 2
            verts.append((x, y, height(x, y)))
    for j in range(N):
        for i in range(N):
            a = j * (N + 1) + i
            faces.append((a, a + 1, a + N + 2, a + N + 1))
    ground = G.mesh_obj("Ground", verts, faces, coll)
    G.assign(ground, M["ground"])
    ground.data.materials.append(M["grass"])
    E["ground"] = ground

    # grass density vertex group (dense near action, fades out)
    vg = ground.vertex_groups.new(name="grass")
    vgf = ground.vertex_groups.new(name="flowers")
    for vtx in ground.data.vertices:
        d = math.hypot(vtx.co.x - 0.0, vtx.co.y - 0.2)
        w = max(0.0, 1.0 - max(0.0, d - 4.5) / 6.0)
        # clear patch where Mochi sits & hops
        if d < 0.28:
            w *= 0.0
        # trampled path along Mochi's hops: shorter, sparser grass
        ax, ay, bx, by = 0.1, 0.1, -1.75, -0.12
        t = max(0.0, min(1.0, ((vtx.co.x - ax) * (bx - ax) + (vtx.co.y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
        dp = math.hypot(vtx.co.x - (ax + t * (bx - ax)), vtx.co.y - (ay + t * (by - ay)))
        w *= 0.35 + 0.65 * min(1.0, max(0.0, (dp - 0.18) / 0.35))
        if w > 0:
            vg.add([vtx.index], w, "REPLACE")
        fw = max(0.0, 1.0 - d / 6.0) * (0.5 + 0.5 * noise.noise(Vector((vtx.co.x * 0.7, vtx.co.y * 0.7, 9))))
        if d > 0.5 and fw > 0:
            vgf.add([vtx.index], fw, "REPLACE")

    mod = ground.modifiers.new("Grass", "PARTICLE_SYSTEM")
    ps = mod.particle_system
    st = ps.settings
    st.name = "GrassSettings"
    st.type = "HAIR"
    st.use_advanced_hair = True
    st.count = 14000
    st.hair_length = 0.16
    st.emit_from = "FACE"
    st.use_emit_random = True
    st.normal_factor = 1.0
    st.factor_random = 0.25
    st.tangent_factor = 0.0
    st.brownian_factor = 0.0
    st.length_random = 0.55
    st.hair_step = 4
    st.render_step = 3
    st.display_step = 2
    st.child_type = "INTERPOLATED"
    st.child_percent = 6
    st.rendered_child_count = 10
    st.child_radius = 0.05
    st.child_roundness = 1.0
    st.clump_factor = 0.4
    st.roughness_1 = 0.03
    st.roughness_1_size = 1.0
    st.roughness_endpoint = 0.02
    st.kink = "NO"
    st.root_radius = 1.0
    st.tip_radius = 0.0
    st.radius_scale = 0.006
    st.material_slot = "Grass"
    st.use_hair_bspline = True
    st.hair_length = 0.16
    st.factor_random = 0.022
    ps.vertex_group_density = "grass"
    ps.vertex_group_length = "grass"
    E["grass"] = st

    # ---- hero mushroom
    mush = bpy.data.collections.new("Mushroom")
    coll.children.link(mush)
    hpos = HERO_MUSH
    stem_pts, stem_r = [], []
    for i in range(14):
        t = i / 13
        stem_pts.append(hpos + Vector((0.05 * math.sin(t * 2.2), -0.03 * t, 1.05 * t)))
        stem_r.append(0.115 - 0.035 * t + 0.05 * (1 - t) ** 4)
    stem = G.tube("Mush_Stem", stem_pts, stem_r, seg=28, coll=mush, cap_end=False)
    G.assign(stem, M["stem"])
    G.subsurf(stem, 1, 2)
    prof = []
    CAPR = 0.62
    for i in range(25):
        t = i / 24
        r = CAPR * math.sin(t * math.pi / 2)
        z = 0.34 * math.cos(t * math.pi / 2) ** 1.4
        prof.append((r, z))
    prof.append((CAPR * 1.02, -0.02))
    prof.append((CAPR * 0.92, -0.07))
    prof.append((CAPR * 0.5, -0.05))
    prof.append((0.07, 0.0))
    prof.append((0.0, 0.0))
    cap = G.lathe("Mush_Cap", prof, seg=64, coll=mush)
    cap.location = stem_pts[-1] + Vector((0, 0, -0.06))
    cap.rotation_euler = (0.12, -0.08, 0)
    G.assign(cap, M["cap"])
    G.subsurf(cap, 1, 2)
    # subtle wobble of cap rim
    for vtx in cap.data.vertices:
        a = math.atan2(vtx.co.y, vtx.co.x)
        rr = math.hypot(vtx.co.x, vtx.co.y)
        vtx.co.z += 0.025 * math.sin(a * 3 + 1) * (rr / CAPR) ** 2
    E["cap"] = cap
    E["stem"] = stem

    # ---- small mushrooms (some glowing)
    def small_mush(name, pos, h, r, glow, tilt):
        c = bpy.data.collections["Mushroom"]
        sp = [pos + Vector((0.2 * h * math.sin(t * 2) * tilt, 0, h * t)) for t in [i / 6 for i in range(7)]]
        s = G.tube(name + "_s", sp, [r * 0.28 * (1.2 - 0.3 * i / 6) for i in range(7)], seg=12, coll=c, cap_end=False)
        G.assign(s, M["glowshroom"] if glow else M["stem"])
        G.subsurf(s, 0, 1)
        pr = [(r * math.sin(t * math.pi / 2), r * 0.6 * math.cos(t * math.pi / 2) ** 1.3) for t in [i / 10 for i in range(11)]]
        pr += [(r * 0.85, -0.01 * r), (0.0, 0.0)]
        cp = G.lathe(name + "_c", pr, seg=24, coll=c)
        cp.location = sp[-1] - Vector((0, 0, 0.1 * r))
        cp.rotation_euler = (random.uniform(-0.2, 0.2), random.uniform(-0.2, 0.2), 0)
        G.assign(cp, M["glowshroom"] if glow else M["cap"])
        G.subsurf(cp, 0, 1)

    spots = [((-0.55, 0.55), 0.16, 0.08, True), ((-0.68, 0.40), 0.10, 0.05, True), ((-0.45, 0.72), 0.08, 0.04, True),
             ((0.95, 0.15), 0.22, 0.10, False), ((1.05, 0.3), 0.13, 0.06, False),
             ((-1.6, -0.6), 0.12, 0.06, True), ((-1.75, -0.45), 0.08, 0.045, True),
             ((1.9, 1.8), 0.14, 0.07, True), ((2.05, 1.7), 0.09, 0.05, True), ((-2.4, 2.2), 0.2, 0.1, False),
             ((0.7, 2.6), 0.12, 0.06, True), ((3.2, -0.8), 0.15, 0.08, True)]
    for k, ((x, y), h, r, gl) in enumerate(spots):
        small_mush("SMush%d" % k, Vector((x, y, height(x, y) - 0.01)), h, r, gl, random.uniform(-1, 1))

    # ---- rocks
    rocks = bpy.data.collections.new("Rocks")
    coll.children.link(rocks)
    for k, (x, y, s) in enumerate([(1.3, 0.9, 0.22), (-1.1, 1.2, 0.3), (2.6, 2.4, 0.4), (-2.8, 0.5, 0.35),
                                    (0.6, -1.6, 0.12), (-0.9, -1.2, 0.1), (4.0, 3.5, 0.6), (-4.5, 3.0, 0.7)]):
        seed = Vector((k * 3.1, k * 1.7, 0.5))

        def shape(p, s=s, seed=seed):
            d = 1 + 0.35 * noise.noise(p * 1.3 + seed) + 0.12 * noise.noise(p * 4 + seed)
            return Vector((p.x * s * d * 1.2, p.y * s * d, max(p.z, -0.3) * s * d * 0.7))
        rk = G.uv_sphere("Rock%d" % k, u=32, v=16, coll=rocks, fn=shape)
        rk.location = (x, y, height(x, y) - 0.03 * s)
        rk.rotation_euler = (0, 0, random.uniform(0, 6.28))
        G.assign(rk, M["rock"])
        G.subsurf(rk, 0, 1)

    # ---- flowers (particle instanced)
    fcoll = bpy.data.collections.new("FlowerProtos")
    coll.children.link(fcoll)
    protos = []
    for k, pm in enumerate(("Petal", "PetalPink", "Petal")):
        parts = []
        st_ = G.tube("Fl%d_stem" % k, [(0, 0, 0), (0.005, 0, 0.06), (0, 0.004, 0.12)], [0.0025, 0.002, 0.0018], seg=6, coll=fcoll)
        G.assign(st_, M["Stem"])
        parts.append(st_)
        core = G.uv_sphere("Fl%d_core" % k, radius=0.008, u=12, v=8, coll=fcoll)
        core.location = (0, 0.004, 0.122)
        G.assign(core, M["FlowerCore"])
        parts.append(core)
        npet = 7
        for q in range(npet):
            a = 2 * math.pi * q / npet
            pet = G.uv_sphere("Fl%d_p%d" % (k, q), u=10, v=6, coll=fcoll,
                              fn=lambda p: Vector((p.x * 0.014, p.y * 0.006, p.z * 0.002)))
            pet.location = (0.014 * math.cos(a), 0.004 + 0.014 * math.sin(a), 0.122)
            pet.rotation_euler = (0, -0.25, a)
            G.assign(pet, M[pm])
            parts.append(pet)
        # join
        bpy.ops.object.select_all(action="DESELECT")
        for p_ in parts:
            p_.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]
        bpy.ops.object.join()
        fl = bpy.context.view_layer.objects.active
        fl.name = "FlowerProto%d" % k
        fl.location = (0, 0, -50)
        protos.append(fl)
    fcoll.hide_render = False
    mod = ground.modifiers.new("Flowers", "PARTICLE_SYSTEM")
    fs = mod.particle_system.settings
    fs.name = "FlowerSettings"
    fs.type = "HAIR"
    fs.count = 420
    fs.hair_length = 1.0
    fs.render_type = "COLLECTION"
    fs.instance_collection = fcoll
    fs.use_collection_pick_random = True
    fs.particle_size = 1.0
    fs.size_random = 0.5
    fs.use_rotations = True
    fs.rotation_mode = "OB_Z"
    fs.phase_factor_random = 2.0
    mod.particle_system.vertex_group_density = "flowers"
    mod.particle_system.seed = 3
    E["flower_coll"] = fcoll

    # ---- tree line
    trees = bpy.data.collections.new("Trees")
    coll.children.link(trees)
    k = 0
    for ring, cnt, rad0, matn in ((0, 40, 21.0, "TreeMid"), (1, 56, 30.0, "TreeFar")):
        for q in range(cnt):
            a = 2 * math.pi * q / cnt + random.uniform(-0.05, 0.05)
            rr = rad0 + random.uniform(-2, 3)
            x, y = rr * math.cos(a), rr * math.sin(a)
            if y < -6 and ring == 0:
                continue  # keep the camera side open
            hgt = random.uniform(3.0, 5.5) * (1.25 if ring else 1.0)
            base = Vector((x, y, height(x, y) - 0.2))
            seed = Vector((k * 1.3, 2.0, k * 0.7))
            k += 1
            tr = G.tube("Trunk%d" % k, [base, base + Vector((0, 0, hgt * 0.45))], [0.18, 0.12], seg=8, coll=trees)
            G.assign(tr, M["Trunk"])

            def crown(p, s=hgt, seed=seed):
                d = 1 + 0.3 * noise.noise(p * 2 + seed)
                return Vector((p.x * s * 0.24 * d, p.y * s * 0.24 * d, p.z * s * 0.5 * d))
            cr = G.uv_sphere("Crown%d" % k, u=20, v=12, coll=trees, fn=crown)
            cr.location = base + Vector((0, 0, hgt * 0.62))
            G.assign(cr, M[matn])

    # ---- moon
    moon = G.uv_sphere("Moon", radius=3.2, u=48, v=24, coll=coll)
    moon.location = Vector((-22, 80, 34))
    G.assign(moon, M["moon"])
    moon.visible_shadow = False
    moon.visible_diffuse = False
    moon.visible_glossy = False
    E["moon"] = moon

    build_world(sc)

    # ---- moonlight + fills
    sun = bpy.data.lights.new("Moonlight", "SUN")
    sun.energy = 2.6
    sun.color = (0.58, 0.72, 1.0)
    sun.angle = math.radians(4.0)
    so = bpy.data.objects.new("Moonlight", sun)
    coll.objects.link(so)
    so.rotation_euler = (Vector((0, 0, 0)) - Vector((-3.0, -2.2, 3.2))).to_track_quat("-Z", "Y").to_euler()
    E["sun"] = so
    rim = bpy.data.lights.new("MoonRim", "SUN")
    rim.energy = 3.5
    rim.color = (0.55, 0.75, 1.0)
    rim.angle = math.radians(3.0)
    ro = bpy.data.objects.new("MoonRim", rim)
    coll.objects.link(ro)
    ro.rotation_euler = (Vector((0, 0, 0)) - Vector((1.0, 4.0, 1.6))).to_track_quat("-Z", "Y").to_euler()
    ro.visible_shadow = True
    E["rim"] = ro
    return E


# ------------------------------------------------------------------ fireflies
def build_firefly(coll, M, name="Hero_Firefly", scale=1.0):
    """Stylized firefly: dark body, orange head, glowing abdomen, flapping wings. Returns root empty."""
    root = bpy.data.objects.new(name, None)
    coll.objects.link(root)
    root.empty_display_size = 0.02
    s = 0.011 * scale
    thorax = G.uv_sphere(name + "_Thorax", u=16, v=10, coll=coll,
                         fn=lambda p: Vector((p.x * s, p.y * s * 1.3, p.z * s * 0.9)))
    G.assign(thorax, M["ffbody"])
    head = G.uv_sphere(name + "_Head", radius=s * 0.75, u=16, v=10, coll=coll)
    head.location = (0, -s * 1.5, s * 0.2)
    G.assign(head, M["ffhead"])
    butt = G.uv_sphere(name + "_Glow", u=16, v=10, coll=coll,
                       fn=lambda p: Vector((p.x * s * 0.95, p.y * s * 1.5, p.z * s * 0.85)))
    butt.location = (0, s * 2.1, -s * 0.3)
    butt["glow"] = 1.0
    G.assign(butt, M["ffglow"])
    for o in (thorax, head, butt):
        o.parent = root
    # antennae
    for sx in (-1, 1):
        a = G.tube(name + "_Ant%d" % sx, [(sx * s * 0.3, -s * 2.0, s * 0.6), (sx * s * 0.9, -s * 3.2, s * 1.8),
                                          (sx * s * 1.2, -s * 3.6, s * 2.1)], [s * 0.08, s * 0.06, s * 0.05], seg=5, coll=coll)
        G.assign(a, M["ffbody"])
        a.parent = root
    wings = []
    for sx in (-1, 1):
        w = G.uv_sphere(name + "_Wing%d" % sx, u=12, v=6, coll=coll,
                        fn=lambda p, sx=sx: Vector((p.x * s * 1.6 + sx * s * 1.6, p.y * s * 0.9 + s * 0.6, p.z * s * 0.05)))
        w.location = (0, 0, s * 0.8)
        G.assign(w, M["ffwing"])
        w.parent = root
        w.rotation_mode = "XYZ"
        w.visible_shadow = False
        wings.append(w)
    ld = bpy.data.lights.new(name + "_Light", "POINT")
    ld.color = (1.0, 0.85, 0.4)
    ld.shadow_soft_size = 0.012
    ld.energy = 0.6
    lo = bpy.data.objects.new(name + "_Light", ld)
    coll.objects.link(lo)
    lo.parent = root
    lo.location = (0, s * 2.1, -s * 1.8)
    return {"root": root, "glow": butt, "light": lo, "wings": wings}


def build_swarm(coll, M, count=46):
    """Small glowing fireflies: emissive dot + point light each."""
    flies = []
    for k in range(count):
        o = G.uv_sphere("Fly%02d" % k, radius=0.0065, u=10, v=6, coll=coll)
        o["glow"] = 0.0
        G.assign(o, M["ffglow"])
        o.visible_shadow = False
        ld = bpy.data.lights.new("FlyL%02d" % k, "POINT")
        ld.color = (1.0, 0.82, 0.38)
        ld.shadow_soft_size = 0.01
        ld.energy = 0.0
        lo = bpy.data.objects.new("FlyL%02d" % k, ld)
        coll.objects.link(lo)
        lo.parent = o
        flies.append((o, lo))
    return flies
