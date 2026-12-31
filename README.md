# VIRTUA STRINGS — play glowing strings in the air

A native Windows desktop app (Python + PySide6) that tracks your **hands** through your webcam
with Google MediaPipe and turns them into a light-and-sound instrument: pinch with both hands to
stretch a plasma beam, let go to hang it in the air as a glowing string, then strum the strings
with your fingertips to play real notes.

## Download (easiest)

Get `VirtuaStrings-windows.zip` from the **Releases** page, unzip the whole folder and run **`VirtuaStrings.exe`**.
You don't need Python. The first launch downloads the hand model (~8 MB).

The app isn't code-signed, so Windows SmartScreen may warn you about it. You can check the download against the
`.sha256` file on the release, or run it from source as described below.

## Install & launch from source

1. Double-click **`Install.bat`** (once). It finds Python 3.10–3.13, creates a private
   `.venv`, installs the packages, downloads the MediaPipe hand model (~8 MB) into
   `models\`, and puts a **Virtua Strings** shortcut on your desktop.
2. Launch from the desktop shortcut or **`Virtua Strings.bat`**
   (`Make Desktop Shortcut.bat` recreates the shortcut on its own).
3. Stand ~1 m from the camera with your hands in view.

`AETHER-debug.bat` launches with a console window (shows errors).
`Self-test.bat` runs a 10-second headless pipeline test on webcam 0 and saves a contact sheet to `captures\`.

Requires Python 3.10–3.13 (3.12 recommended) from python.org, and a webcam.

## Playing music

* **Pinch with both hands** and pull apart: a plasma beam appears, labelled with the note it will play.
* **Let go**: the beam hangs in the air as a string and sounds its note once.
* **Swipe a fingertip across a string** to play it. Faster swipes are louder; slow hand movements
  pass through silently. Up to 12 strings. Each note has its own colour.
* **Pinch a string's end** and drag it to re-tune (it slides through the notes as you move);
  drop it onto the other end to delete that string. **Z / Backspace** removes the last string.
* **Longer string = lower note**, like a real instrument. Notes snap to the chosen scale, so any
  combination sounds good together.
* Panel → **Music**: sound on/off, volume, instrument (Harp, Glass, Synth Pluck, Bass), scale
  (pentatonic, major, minor, Dorian, Japanese, chromatic) and key. Changing scale or key re-tunes
  the strings already hanging.
* **C** clears all strings. Playing a string keeps it alive; untouched strings fade after *String lifetime*.

Sound is synthesized live with a physical string model (Karplus–Strong) and a stereo echo;
strings on the left of the screen sound on the left speaker.

## Other gestures (switch on under Effects)

| Gesture | Effect |
|---|---|
| Pinch with one hand | Pulsing energy point |
| Peace sign (hold) | Shifts the colour palette |
| Open palm | Rotating geometric energy field |
| Fist | Particles compressed into a spinning sphere; open the hand to blast them out |
| Point | Light painting |
| Hands approaching / meeting | Lightning arcs, then an energy burst with shockwave |

## Controls

Top bar: tracking status, FPS/inference time, Start/Stop, Snapshot, Clear, Fullscreen, Panel.
Side panel: camera selection & resolution, mirror, presets, every effect on/off, sensitivity, smoothing, particle intensity, glow, trail persistence, string lifetime,
camera dim, skeleton style, three custom colours, HUD toggle.

Keys: **Space** start/stop · **F11/F** fullscreen · **Esc** exit fullscreen · **Tab** hide panel ·
**Z** undo string · **C** clear · **S** snapshot (saved to `captures\`) · **H** HUD.

Settings are saved automatically to `%APPDATA%\VirtuaStrings\settings.json`.

Presets: **Strings** (default, clean), **Strings Minimal**,
**Energy Hands**, **Particle Storm**, **Skeleton Only**.

## Architecture

```
camera thread  ──newest frame──▶  tracker thread (MediaPipe hand landmarker, VIDEO mode,
 (OpenCV, MJPG,                      One-Euro smoothing, stable hand ids, gesture rules)
  mirrored)                                   │ newest TrackFrame
                                              ▼
                               render thread @60 FPS (effects, particles, bloom, distortion)
                                              │ newest output frame
                                              ▼
                                  Qt UI (viewport + HUD + controls)
```

* Every stage only ever takes the **newest** item from the stage before it — no queues, so
  inference can never block or lag the render loop. Effects animate at 60 FPS even when
  tracking runs at 25–30.
* Inference runs on a 640 px copy of the frame.
* Rendering is vectorised NumPy/OpenCV: particles (up to 9 000) are updated as arrays, glow is a
  two-level bloom computed at ¼ and ¹⁄₁₆ resolution, trails use decaying feedback buffers,
  shockwaves use a displacement-map remap.
* MediaPipe's GPU delegate is not available for Python on Windows, so inference runs on the CPU
  through XNNPACK (fast on any modern CPU).

```
main.py                 entry point
aether/config.py        settings, presets, persistence
aether/models.py        model download / validation (python -m aether.models)
aether/camera.py        camera capture thread + camera enumeration
aether/tracking.py      MediaPipe hand tracker thread, One-Euro filter
aether/audio.py         string synthesizer + scales / note mapping
aether/gestures.py      gesture recognition (per hand + two-hand)
aether/engine.py        thread orchestration, status
aether/fx/particles.py  particle system
aether/fx/draw.py       neon primitives: plasma beam, lightning, energy field, sphere, core
aether/fx/renderer.py   effect logic + compositing
aether/ui/              PySide6 window, viewport/HUD, stylesheet
tools/selftest.py       headless pipeline test
```

## Build the .exe

Run `Install.bat` once, then **`Build EXE.bat`**. The app folder and a ready-to-share zip are created in `dist\`.
The build starts the finished .exe once to check that it loads properly.

## Troubleshooting

* **"Camera unavailable"** — close other apps using the camera (Teams, Discord, OBS, browser),
  check Windows Settings → Privacy & security → Camera → *Let desktop apps access your camera*,
  then press ↻ in the panel.
* **Model download failed** — re-run `Install.bat`, or download `hand_landmarker.task` into `models\`
  manually (URL in `aether/models.py`).
* **No sound** — the top bar says "NO AUDIO DEVICE" if no output was found; check your default
  playback device in Windows and restart the app.
* **Low FPS / lag** — turn on **Performance mode** (Settings → Setup), use 960x540, or lower Sparks.
  If you use Camo, a USB cable has much less delay than Wi-Fi.
* **Gestures trigger too easily / not enough** — adjust *Sensitivity*.
* **Poor tracking** — light your face and hands from the front; avoid strong backlight.

## Privacy

Camera frames are processed on your PC. The app only goes online to download the hand model.
Snapshots are saved locally in `captures\`.

## License and ownership

Copyright (c) 2026 Silas. Released under the MIT License, see [LICENSE](LICENSE) and [COPYRIGHT](COPYRIGHT).

Third-party credits and licenses are in [NOTICE](NOTICE) and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
To report a security problem, see [SECURITY.md](SECURITY.md).
