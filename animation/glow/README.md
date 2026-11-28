# glow (a 60-second animated short)

A small fuzzy meadow sprite, **Mochi**, sleeps under a giant mushroom. A firefly lands on its nose, Mochi chases it, misses and gets sad. Then the firefly comes back with the whole swarm, and Mochi's own antenna bulb lights up.

Everything is made from scratch in code: the models, materials, rig, animation, lighting, cameras, music and sound effects. No downloaded assets.

| File | What it does |
| --- | --- |
| `character.py` | Mochi's model, shaders and full rig: body squash/stretch, head, eye look, upper and lower lids, brows, 2-bone arms, feet, a 3-bone antenna, and mouth shape keys (`smile`, `open`, `oo`, `frown`, `wide`) driven by sliders on the rig, plus pupil size and bulb glow |
| `environment.py` | Terrain, particle grass and flowers, hero mushroom, glowing mushrooms, rocks, tree line, night sky, moon, lights, and the firefly models |
| `anim.py` | The whole performance: squash and stretch hops, eye look-at, blinks and saccades, a spring-driven antenna, overlap on the arms, the firefly flight, a 46-firefly swarm, and 9 camera shots with depth of field |
| `timeline.py` | Shot list, hop timings and sound cues shared by picture and audio |
| `audio.py` | Synthesized score (celesta, glockenspiel, plucks, pads, bass), creature voice (formant synthesis), sound effects, ambience and reverb |
| `main.py` / `render.py` / `post.sh` | Build `glow.blend`, render with Cycles (resumable), then add bloom, vignette and the title, and mux the audio |

## Rebuild
```bash
pip install bpy==5.3.0 numpy scipy        # Blender as a Python module (Python 3.13)
python main.py out/glow.blend             # build scene + animation (~10 s)
python render.py out/glow.blend out/frames 960 8
python audio.py out/glow.wav out/meta.json
./post.sh out/frames out/glow.wav glow.mp4
```
Open `glow.blend` in Blender 5.x to scrub the animation or pose Mochi. The expression sliders are custom properties on `Mochi_Rig`.
