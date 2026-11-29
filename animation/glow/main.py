"""Build the whole short into glow.blend.   python main.py [out.blend]"""
import os, sys, json, math, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import gutil as G, character as C, environment as E, anim as A, timeline as T

OUT = sys.argv[-1] if sys.argv[-1].endswith(".blend") else os.path.join(os.path.dirname(os.path.abspath(__file__)), "glow.blend")
t0 = time.time()
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.name = "Glow"
cc = bpy.data.collections.new("Mochi"); sc.collection.children.link(cc)
ec = bpy.data.collections.new("Meadow"); sc.collection.children.link(ec)
fc = bpy.data.collections.new("Fireflies"); sc.collection.children.link(fc)
kc = bpy.data.collections.new("Cameras"); sc.collection.children.link(kc)
ch = C.build(cc)
env = E.build(sc, ec)
hero = E.build_firefly(fc, env["mat"])
swarm = E.build_swarm(fc, env["mat"], 46)
# flower prototypes live far below the ground; hide them from view
for o in env["flower_coll"].objects:
    o.hide_render = False

sc.render.fps = T.FPS
sc.frame_start, sc.frame_end = 0, T.NF - 1
meta = A.animate(sc, ch, env, hero, swarm, kc)

# ---- render settings
r = sc.render
r.engine = "CYCLES"
cy = sc.cycles
cy.device = "CPU"
cy.samples = 24
cy.adaptive_threshold = 0.04
cy.use_denoising = True
cy.denoiser = "OPENIMAGEDENOISE"
cy.denoising_input_passes = "RGB_ALBEDO_NORMAL"
cy.max_bounces = 4
cy.diffuse_bounces = 2
cy.glossy_bounces = 2
cy.transmission_bounces = 4
cy.transparent_max_bounces = 6
cy.volume_bounces = 0
cy.caustics_reflective = False
cy.caustics_refractive = False
cy.blur_glossy = 1.0
cy.sample_clamp_indirect = 4.0
r.use_motion_blur = True
r.motion_blur_shutter = 0.45
r.resolution_x, r.resolution_y = 1280, 720
r.resolution_percentage = 100
r.use_persistent_data = True
r.film_transparent = False
r.image_settings.file_format = "PNG"
r.image_settings.color_depth = "8"
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast"
sc.view_settings.exposure = 0.0
cy.film_exposure = 1.0
with open(os.path.join(os.path.dirname(OUT), "meta.json"), "w") as f:
    json.dump({"swarm_rise": meta["swarm_rise"]}, f)
bpy.ops.wm.save_as_mainfile(filepath=OUT, compress=True)
print("BUILD DONE in %.1fs -> %s" % (time.time() - t0, OUT))
