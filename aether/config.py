"""Settings model, presets and persistence."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "Virtua Strings"
APP_ID = "VirtuaStrings"
APP_VERSION = "2.0.0"
SETTINGS_VERSION = 3   # bump to reset saved settings when defaults change meaningfully

# In the packaged .exe, models and captures live next to VirtuaStrings.exe
ROOT_DIR = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent.parent)
MODELS_DIR = ROOT_DIR / "models"
CAPTURES_DIR = ROOT_DIR / "captures"


def settings_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home())) / APP_ID
    else:
        base = Path.home() / ".config" / APP_ID
    base.mkdir(parents=True, exist_ok=True)
    return base / "settings.json"


EFFECT_KEYS = [
    ("skeleton_hands", "Hand skeleton"),
    ("plasma_beam", "Plasma beam + musical strings"),
    ("note_labels", "Note names on strings"),
    ("particles", "Sparks"),
    ("pinch_core", "Pinch energy point"),
    ("fingertip_trails", "Fingertip trails"),
    ("lightning", "Lightning between hands"),
    ("hand_web", "Hand-to-hand web"),
    ("light_painting", "Light painting (point)"),
    ("geometry", "Palm energy field"),
    ("fist_sphere", "Fist compression sphere"),
    ("shockwave", "Shockwave distortion"),
    ("bloom", "Bloom / glow"),
]

SCALES = {
    "Pentatonic minor": [0, 3, 5, 7, 10],
    "Pentatonic major": [0, 2, 4, 7, 9],
    "Natural minor": [0, 2, 3, 5, 7, 8, 10],
    "Major": [0, 2, 4, 5, 7, 9, 11],
    "Dorian": [0, 2, 3, 5, 7, 9, 10],
    "Japanese (In)": [0, 1, 5, 7, 8],
    "Chromatic": list(range(12)),
}
ROOTS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
INSTRUMENTS = ["Harp", "Glass", "Synth Pluck", "Bass"]


@dataclass
class Settings:
    version: int = SETTINGS_VERSION
    # camera
    camera_index: int = 0
    resolution: str = "1280x720"
    mirror: bool = True
    # tracking (hands only)
    sensitivity: float = 0.55      # 0..1  higher = detects more easily / gestures trigger sooner
    smoothing: float = 0.6         # 0..1  higher = steadier when still (motion stays responsive)
    performance: bool = False      # lighter processing for slower PCs
    panel_open: bool = False
    inference_width: int = 640
    # look
    preset: str = "Strings"
    skeleton_style: str = "Classic"   # Classic (green/red like the reference) | Neon
    primary: str = "#ff4fd8"
    secondary: str = "#00e5ff"
    accent: str = "#39ff88"
    hue_cycle: bool = True
    glow: float = 0.9
    particle_intensity: float = 0.6
    trail_persistence: float = 0.8
    string_lifetime: float = 60.0
    camera_dim: float = 0.15
    show_hud: bool = False
    # music
    sound: bool = True
    volume: float = 0.7
    scale: str = "Pentatonic minor"
    root: str = "A"
    instrument: str = "Harp"
    effects: dict = field(default_factory=lambda: dict(PRESETS["Strings"]["effects"]))

    def size(self) -> tuple[int, int]:
        try:
            w, h = self.resolution.lower().split("x")
            return int(w), int(h)
        except Exception:
            return 1280, 720

    def fx(self, key: str) -> bool:
        return bool(self.effects.get(key, False))

    # -- persistence -------------------------------------------------------
    def save(self) -> None:
        try:
            settings_path().write_text(json.dumps(asdict(self), indent=2))
        except Exception as exc:  # pragma: no cover
            print("[settings] save failed:", exc)

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        p = settings_path()
        old = p.parent.parent / "AETHER" / "settings.json"     # carry settings over from the old name
        if not p.exists() and old.exists():
            p = old
        if p.exists():
            try:
                data = json.loads(p.read_text())
                if data.get("version") != SETTINGS_VERSION:
                    # defaults changed: keep only the camera choice
                    for k in ("camera_index", "resolution", "mirror", "instrument", "scale", "root", "volume",
                              "sound", "preset", "skeleton_style", "primary", "secondary", "accent", "effects"):
                        if k in data:
                            setattr(s, k, data[k])
                    known = {k for k, _ in EFFECT_KEYS}
                    merged = dict(PRESETS.get(s.preset, PRESETS["Strings"])["effects"])
                    merged.update({k: bool(v) for k, v in (s.effects or {}).items() if k in known})
                    s.effects = merged
                    return s
                names = {f.name for f in fields(cls)}
                for k, v in data.items():
                    if k in names:
                        setattr(s, k, v)
                known = {k for k, _ in EFFECT_KEYS}
                merged = dict(PRESETS.get(s.preset, PRESETS["Strings"])["effects"])   # new effects get defaults
                merged.update({k: bool(v) for k, v in (s.effects or {}).items() if k in known})
                s.effects = merged
            except Exception as exc:
                print("[settings] load failed, using defaults:", exc)
        return s


def _fx(**on) -> dict:
    d = {k: False for k, _ in EFFECT_KEYS}
    d.update(on)
    return d


PRESETS: dict[str, dict] = {
    "Strings": dict(  # clean, closest to the reference video
        skeleton_style="Classic", primary="#ff4fd8", secondary="#00e5ff", accent="#39ff88",
        camera_dim=0.15, glow=0.9, particle_intensity=0.6, trail_persistence=0.8,
        effects=_fx(skeleton_hands=True, plasma_beam=True, note_labels=True, particles=True,
                    pinch_core=True, bloom=True)),
    "Strings Minimal": dict(
        skeleton_style="Classic", camera_dim=0.1, glow=0.7, particle_intensity=0.3,
        effects=_fx(skeleton_hands=True, plasma_beam=True, bloom=True)),
    "Energy Hands": dict(
        skeleton_style="Neon", primary="#ff2bd6", secondary="#00e5ff", accent="#39ff88",
        camera_dim=0.35, glow=1.1, particle_intensity=1.0, trail_persistence=1.2,
        effects=_fx(skeleton_hands=True, plasma_beam=True, note_labels=True, particles=True,
                    pinch_core=True, lightning=True, geometry=True, fist_sphere=True,
                    shockwave=True, fingertip_trails=True, bloom=True)),
    "Particle Storm": dict(
        skeleton_style="Neon", primary="#ff3b3b", secondary="#ffb000", accent="#ff6a00",
        camera_dim=0.55, glow=1.3, particle_intensity=1.8, trail_persistence=2.0,
        effects=_fx(skeleton_hands=True, particles=True, fingertip_trails=True, fist_sphere=True,
                    shockwave=True, bloom=True, light_painting=True, plasma_beam=True)),
    "Skeleton Only": dict(
        skeleton_style="Classic", camera_dim=0.0, glow=0.5, particle_intensity=0.3,
        effects=_fx(skeleton_hands=True)),
}


def apply_preset(s: Settings, name: str) -> None:
    p = PRESETS.get(name)
    if not p:
        return
    for k, v in p.items():
        setattr(s, k, dict(v) if isinstance(v, dict) else v)
    s.preset = name
