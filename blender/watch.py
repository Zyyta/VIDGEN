"""Ouvert DANS l'interface de Blender : joue la scène en boucle, vue caméra, avec le son.

    blender.exe scene.blend -P blender/watch.py -- <mix.wav> [capture.png]
Espace = lecture/pause ; molette et clic milieu = tourner autour de la scène.
"""
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
bpy.context.preferences.view.show_splash = False


def setup():
    wm = bpy.context.window_manager
    win = wm.windows[0]
    scene = win.scene
    if args:
        ed = scene.sequence_editor or scene.sequence_editor_create()
        if not any(s.type == "SOUND" for s in ed.strips):
            ed.strips.new_sound("mix", args[0], channel=1, frame_start=1)
        if hasattr(win.workspace, "sequencer_scene"):
            win.workspace.sequencer_scene = scene
    scene.render.use_sequencer = False
    scene.sync_mode = "AUDIO_SYNC"            # saute des images plutôt que de décaler le son
    scene.eevee.taa_samples = 4
    area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    sp = area.spaces.active
    sp.region_3d.view_perspective = "CAMERA"
    sp.shading.type = "RENDERED"
    sp.overlay.show_overlays = False
    sp.show_gizmo = False
    region = next(r for r in area.regions if r.type == "WINDOW")
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.view3d.view_center_camera()
    scene.frame_set(1)
    with bpy.context.temp_override(window=win, area=area, region=region):
        bpy.ops.screen.animation_play()
    print("[watch] lecture lancée", flush=True)
    return None


def capture():
    win = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=win):
        bpy.ops.screen.screenshot(filepath=args[1])
    print("[watch] capture image", win.scene.frame_current, "lecture", win.screen.is_animation_playing, flush=True)
    return None


bpy.app.timers.register(setup, first_interval=1.0)
if len(args) > 1:
    bpy.app.timers.register(capture, first_interval=12.0)
