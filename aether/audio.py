"""Real-time string synthesizer.

Each pluck is rendered with the Karplus–Strong physical string model (vectorised, cached per
pitch) and mixed live in a low-latency sounddevice output stream with a stereo echo.
"""
from __future__ import annotations

import threading

import numpy as np

from .config import ROOTS, SCALES

SR = 48000
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

try:
    import sounddevice as sd
    AUDIO_ERROR = ""
except Exception as exc:  # pragma: no cover
    sd = None
    AUDIO_ERROR = f"sounddevice unavailable: {exc}"


# ----------------------------------------------------------------------------- music theory
def midi_to_freq(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def midi_name(m: int) -> str:
    return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"


def scale_notes(scale: str, root: str, low: int = 45, high: int = 84) -> list[int]:
    """All MIDI notes of the scale between low and high (inclusive)."""
    steps = SCALES.get(scale, SCALES["Pentatonic minor"])
    r = ROOTS.index(root) if root in ROOTS else 9
    return [m for m in range(low, high + 1) if (m - r) % 12 in steps]


def note_for_length(length_norm: float, scale: str, root: str, instrument: str) -> int:
    """Longer string → lower note, like a real instrument. length_norm = length / frame width."""
    low, high = (33, 60) if instrument == "Bass" else (45, 84)
    notes = scale_notes(scale, root, low, high)
    x = float(np.clip((length_norm - 0.08) / (0.85 - 0.08), 0.0, 1.0))
    idx = int(round((1.0 - x) * (len(notes) - 1)))
    return notes[idx]


# ----------------------------------------------------------------------------- synthesis
def _karplus(freq: float, instrument: str, dur: float = 3.0) -> np.ndarray:
    rng = np.random.default_rng(int(freq * 100))
    n_period = max(2, int(round(SR / freq)))
    total = int(SR * dur)
    buf = np.zeros(total + n_period + 2, np.float32)
    exc = rng.uniform(-1, 1, n_period).astype(np.float32)
    if instrument in ("Harp", "Bass"):   # softer pluck: low-pass the excitation
        for _ in range(2 if instrument == "Harp" else 4):
            exc = 0.5 * (exc + np.roll(exc, 1))
    buf[:n_period] = exc
    # per-period loss tuned so every note rings for a musically similar time
    ring = {"Harp": 2.6, "Glass": 3.5, "Synth Pluck": 1.1, "Bass": 2.2}.get(instrument, 2.5)
    loss = float(np.exp(np.log(0.001) / (ring * freq)))
    step = n_period - 1
    for start in range(n_period, total, step):
        end = min(start + step, total)
        a = buf[start - n_period:end - n_period]
        b = buf[start - n_period + 1:end - n_period + 1]
        buf[start:end] = loss * 0.5 * (a + b)
    y = buf[:total]
    t = np.arange(total, dtype=np.float32) / SR
    if instrument == "Glass":      # bell-like shimmer
        y = 0.55 * y + 0.35 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t * 1.6) \
            + 0.15 * np.sin(2 * np.pi * freq * 3.01 * t) * np.exp(-t * 2.5)
    elif instrument == "Synth Pluck":
        saw = 2 * ((freq * t) % 1.0) - 1
        y = 0.5 * y + 0.35 * saw * np.exp(-t * 5.0)
    elif instrument == "Bass":
        y = 0.7 * y + 0.4 * np.sin(2 * np.pi * freq * t) * np.exp(-t * 1.2)
    # 3 ms attack ramp to avoid clicks, fade the tail
    att = int(SR * 0.003)
    y[:att] *= np.linspace(0, 1, att, dtype=np.float32)
    y[-int(SR * 0.3):] *= np.linspace(1, 0, int(SR * 0.3), dtype=np.float32)
    peak = float(np.abs(y).max()) or 1.0
    return (y / peak).astype(np.float32)


class StringSynth:
    MAX_VOICES = 24

    def __init__(self):
        self.enabled = True
        self.volume = 0.7
        self.instrument = "Harp"
        self.error = AUDIO_ERROR
        self._cache: dict[tuple, np.ndarray] = {}
        self._voices: list[list] = []   # [buffer, pos, gain_l, gain_r]
        self._lock = threading.Lock()
        self._stream = None
        d = int(SR * 0.23)
        self._delay = np.zeros((d, 2), np.float32)
        self._dpos = 0
        self.last_notes: list[str] = []

    # ------------------------------------------------------------------ lifecycle
    def start(self):
        if sd is None or self._stream is not None:
            return
        try:
            self._stream = sd.OutputStream(samplerate=SR, channels=2, dtype="float32", blocksize=256,
                                           latency="low", callback=self._callback)
            self._stream.start()
            self.error = ""
        except Exception as exc:
            self._stream = None
            self.error = f"No audio output: {exc}"

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    @property
    def ok(self) -> bool:
        return self._stream is not None

    # ------------------------------------------------------------------ play
    def prewarm(self, scale: str, root: str, instrument: str):
        """Synthesize every note of the scale in the background so plucks never stall a frame."""
        low, high = (33, 60) if instrument == "Bass" else (45, 84)
        notes = scale_notes(scale, root, low, high)

        def work():
            for m in notes:
                key = (round(midi_to_freq(m), 2), instrument)
                if key not in self._cache:
                    self._cache[key] = _karplus(midi_to_freq(m), instrument)

        threading.Thread(target=work, daemon=True, name="synth-prewarm").start()

    def tone(self, freq: float) -> np.ndarray:
        key = (round(freq, 2), self.instrument)
        buf = self._cache.get(key)
        if buf is None:
            buf = _karplus(freq, self.instrument)
            if len(self._cache) > 160:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = buf
        return buf

    def pluck(self, midi: int, velocity: float = 0.8, pan: float = 0.0):
        """Play a note. velocity 0..1, pan -1 (left) .. 1 (right). Safe to call from any thread."""
        if not self.enabled or not self.ok:
            return
        buf = self.tone(midi_to_freq(midi))
        v = float(np.clip(velocity, 0.05, 1.0)) ** 1.3
        pan = float(np.clip(pan, -1, 1))
        gl, gr = v * np.sqrt((1 - pan) / 2), v * np.sqrt((1 + pan) / 2)
        with self._lock:
            # re-plucking the same string damps its previous ring, like a real string
            for vc in self._voices:
                if vc[4] == midi:
                    vc[2] *= 0.3
                    vc[3] *= 0.3
            self._voices.append([buf, 0, gl, gr, midi])
            if len(self._voices) > self.MAX_VOICES:
                self._voices.pop(0)
        self.last_notes = (self.last_notes + [midi_name(midi)])[-6:]

    def _callback(self, out, frames, _time, _status):
        mix = np.zeros((frames, 2), np.float32)
        with self._lock:
            keep = []
            for vc in self._voices:
                buf, pos = vc[0], vc[1]
                n = min(frames, len(buf) - pos)
                if n > 0:
                    seg = buf[pos:pos + n]
                    mix[:n, 0] += seg * vc[2]
                    mix[:n, 1] += seg * vc[3]
                    vc[1] = pos + n
                if vc[1] < len(buf):
                    keep.append(vc)
            self._voices = keep
        # stereo ping-pong echo for space
        d = len(self._delay)
        idx = (self._dpos + np.arange(frames)) % d
        echo = self._delay[idx].copy()
        self._delay[idx, 0] = mix[:, 1] * 0.35 + echo[:, 1] * 0.32
        self._delay[idx, 1] = mix[:, 0] * 0.35 + echo[:, 0] * 0.32
        self._dpos = int((self._dpos + frames) % d)
        y = (mix + echo * 0.6) * (0.95 * self.volume)
        out[:] = np.tanh(y)
