"""Shared helpers: mesh builders and a terse material-node API."""
import math
import bpy
import bmesh
from mathutils import Vector, Matrix


# ---------------------------------------------------------------- objects
def link(obj, coll=None):
    (coll or bpy.context.scene.collection).objects.link(obj)
    return obj


def mesh_obj(name, verts, faces, coll=None, smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.validate()
    me.update()
    if smooth:
        me.shade_smooth()
    return link(bpy.data.objects.new(name, me), coll)


def bm_obj(name, bm, coll=None, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
    return link(bpy.data.objects.new(name, me), coll)


def uv_sphere(name, radius=1.0, u=48, v=24, coll=None, fn=None):
    """UV sphere; optional fn(Vector unit)->Vector to reshape each vertex."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=1.0)
    for vert in bm.verts:
        p = vert.co.copy()
        vert.co = fn(p) if fn else p * radius
    return bm_obj(name, bm, coll)


def subsurf(obj, view=1, render=2):
    m = obj.modifiers.new("Subsurf", "SUBSURF")
    m.levels = view
    m.render_levels = render
    return m


def tube(name, pts, radii, seg=16, coll=None, cap_start=True, cap_end=True, smooth=True):
    """Tube through points with per-point radius, rounded by pole caps."""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    tangents = []
    for i in range(n):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, n - 1)]
        tangents.append((b - a).normalized())
    # parallel transport frame
    t0 = tangents[0]
    ref = Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))
    nrm = t0.cross(ref).normalized()
    frames = []
    for i in range(n):
        t = tangents[i]
        if i > 0:
            nrm = (nrm - t * nrm.dot(t)).normalized()
        frames.append((nrm.copy(), t.cross(nrm).normalized()))
    verts, faces = [], []
    for i in range(n):
        nx, ny = frames[i]
        for k in range(seg):
            a = 2 * math.pi * k / seg
            verts.append(pts[i] + (nx * math.cos(a) + ny * math.sin(a)) * radii[i])
    for i in range(n - 1):
        for k in range(seg):
            k2 = (k + 1) % seg
            faces.append((i * seg + k, i * seg + k2, (i + 1) * seg + k2, (i + 1) * seg + k))
    def cap(i0, sign, center, t, r, nx, ny):
        # hemispherical cap: extra shrinking rings, then a pole
        prev = list(range(i0 * seg, i0 * seg + seg))
        rings = 4
        for k in range(1, rings + 1):
            a = (math.pi / 2) * k / (rings + 1)
            rr = r * math.cos(a)
            off = t * sign * r * math.sin(a)
            row = []
            for q in range(seg):
                ang = 2 * math.pi * q / seg
                verts.append(center + off + (nx * math.cos(ang) + ny * math.sin(ang)) * rr)
                row.append(len(verts) - 1)
            for q in range(seg):
                q2 = (q + 1) % seg
                if sign > 0:
                    faces.append((prev[q], prev[q2], row[q2], row[q]))
                else:
                    faces.append((prev[q], row[q], row[q2], prev[q2]))
            prev = row
        verts.append(center + t * sign * r)
        c = len(verts) - 1
        for q in range(seg):
            q2 = (q + 1) % seg
            if sign > 0:
                faces.append((prev[q], prev[q2], c))
            else:
                faces.append((prev[q], c, prev[q2]))

    if cap_start:
        cap(0, -1, pts[0], tangents[0], radii[0], *frames[0])
    if cap_end:
        cap(n - 1, 1, pts[-1], tangents[-1], radii[-1], *frames[-1])
    return mesh_obj(name, verts, faces, coll, smooth)


def lathe(name, profile, seg=48, coll=None, smooth=True):
    """Revolve [(r, z), ...] around Z. r==0 points become poles."""
    verts, faces, rows = [], [], []
    for r, z in profile:
        if r < 1e-6:
            verts.append((0, 0, z))
            rows.append([len(verts) - 1] * seg)
        else:
            row = []
            for k in range(seg):
                a = 2 * math.pi * k / seg
                verts.append((r * math.cos(a), r * math.sin(a), z))
                row.append(len(verts) - 1)
            rows.append(row)
    for i in range(len(rows) - 1):
        A, B = rows[i], rows[i + 1]
        for k in range(seg):
            k2 = (k + 1) % seg
            q = [A[k], A[k2], B[k2], B[k]]
            uniq = []
            for x in q:
                if x not in uniq:
                    uniq.append(x)
            if len(uniq) >= 3:
                faces.append(tuple(uniq))
    return mesh_obj(name, verts, faces, coll, smooth)


def set_parent_keep(obj, parent, bone=None):
    bpy.context.view_layer.update()
    mw = obj.matrix_world.copy()
    obj.parent = parent
    if bone:
        obj.parent_type = "BONE"
        obj.parent_bone = bone
    obj.matrix_parent_inverse = Matrix.Identity(4)
    bpy.context.view_layer.update()
    obj.matrix_world = mw


# ---------------------------------------------------------------- materials
class NT:
    """Tiny node-tree builder.  n = NT(mat); x = n.node('ShaderNodeMath', operation='ADD')"""

    def __init__(self, mat):
        mat.use_nodes = True
        self.mat = mat
        self.t = mat.node_tree
        self.t.nodes.clear()
        self.out = self.node("ShaderNodeOutputMaterial")

    def node(self, kind, **props):
        nd = self.t.nodes.new(kind)
        for k, v in props.items():
            if k.startswith("in_"):
                key = k[3:].replace("_", " ")
                nd.inputs[key].default_value = v
            else:
                setattr(nd, k, v)
        return nd

    def link(self, a, b):
        """a: socket or (node, out_name/idx); b: socket or (node, in_name/idx)"""
        if isinstance(a, tuple):
            a = a[0].outputs[a[1]]
        elif hasattr(a, "outputs"):
            a = a.outputs[0]
        if isinstance(b, tuple):
            b = b[0].inputs[b[1]]
        self.t.links.new(a, b)

    def math(self, op, a, b=None, clamp=False):
        m = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                m.inputs[i].default_value = v
            else:
                self.link(v, m.inputs[i])
        return m

    def mix(self, fac, a, b, blend="MIX"):
        m = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        for sock, v in ((0, fac), (6, a), (7, b)):
            if isinstance(v, (int, float)):
                m.inputs[sock].default_value = v
            elif isinstance(v, tuple) and not (len(v) == 2 and hasattr(v[0], "bl_idname")):
                m.inputs[sock].default_value = v
            else:
                self.link(v, m.inputs[sock])
        return (m, 2)

    def ramp(self, fac, stops, interp="LINEAR"):
        r = self.node("ShaderNodeValToRGB")
        r.color_ramp.interpolation = interp
        el = r.color_ramp.elements
        while len(el) > 1:
            el.remove(el[-1])
        el[0].position, el[0].color = stops[0][0], stops[0][1]
        for pos, col in stops[1:]:
            e = el.new(pos)
            e.color = col
        self.link(fac, r.inputs[0])
        return r

    def principled(self, **kw):
        p = self.node("ShaderNodeBsdfPrincipled")
        for k, v in kw.items():
            key = k.replace("_", " ")
            if hasattr(v, "bl_idname") or isinstance(v, tuple) and len(v) == 2 and hasattr(v[0], "bl_idname"):
                self.link(v, p.inputs[key])
            else:
                p.inputs[key].default_value = v
        return p

    def output(self, shader, socket="Surface"):
        self.link(shader, self.out.inputs[socket])


def new_mat(name):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    return m, NT(m)


def rgb(h):
    """hex -> linear RGBA"""
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return (*lin, 1.0)


def assign(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)
