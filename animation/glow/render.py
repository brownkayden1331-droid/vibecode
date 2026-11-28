"""Render glow.blend to PNG frames (resumable).  python render.py glow.blend outdir [width] [spp]"""
import sys, os, bpy
blend, out = sys.argv[1], sys.argv[2]
rx = int(sys.argv[3]) if len(sys.argv) > 3 else 960
spp = int(sys.argv[4]) if len(sys.argv) > 4 else 8
bpy.ops.wm.open_mainfile(filepath=blend)
sc = bpy.context.scene; cy = sc.cycles
cy.samples = spp; cy.adaptive_threshold = 0.08; cy.adaptive_min_samples = 4
cy.diffuse_bounces = 1; cy.glossy_bounces = 1; cy.max_bounces = 3
sc.render.resolution_x = rx; sc.render.resolution_y = rx * 9 // 16
sc.render.use_overwrite = False; sc.render.use_placeholder = True
os.makedirs(out, exist_ok=True)
sc.render.filepath = os.path.join(out, "f")
bpy.ops.render.render(animation=True)
print("RENDER COMPLETE")
