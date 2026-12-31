"""MediaPipe model files: locations, verification and first-run download."""
from __future__ import annotations

import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from .config import MODELS_DIR

BASE = "https://storage.googleapis.com/mediapipe-models"
MODELS = {
    "hand": ("hand_landmarker.task",
             f"{BASE}/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"),
}


def model_path(kind: str) -> Path:
    return MODELS_DIR / MODELS[kind][0]


def is_valid(path: Path) -> bool:
    """A .task bundle is a zip archive; a truncated download fails this check."""
    try:
        return path.exists() and path.stat().st_size > 100_000 and zipfile.is_zipfile(path)
    except OSError:
        return False


def missing_models() -> list[str]:
    return [k for k in MODELS if not is_valid(model_path(k))]


def download(kinds: list[str] | None = None,
             progress: Callable[[str, float], None] | None = None) -> list[str]:
    """Download the given models. Returns list of error strings (empty on success)."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    errors = []
    for kind in kinds or missing_models():
        name, url = MODELS[kind]
        dest = MODELS_DIR / name
        tmp = dest.with_suffix(".part")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "VirtuaStrings/2.0"})
            with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if progress:
                        progress(name, got / total if total else 0.0)
            if not zipfile.is_zipfile(tmp):
                raise IOError("downloaded file is not a valid model bundle")
            tmp.replace(dest)
            if progress:
                progress(name, 1.0)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            try:
                tmp.unlink()
            except OSError:
                pass
    return errors


if __name__ == "__main__":
    need = missing_models()
    if not need:
        print("All models present in", MODELS_DIR)
        sys.exit(0)
    print("Downloading:", ", ".join(MODELS[k][0] for k in need))
    last = {}

    def _p(name, frac):
        pct = int(frac * 100)
        if last.get(name) != pct and pct % 10 == 0:
            last[name] = pct
            print(f"  {name}: {pct}%")

    errs = download(need, _p)
    if errs:
        print("ERRORS:\n  " + "\n  ".join(errs))
        sys.exit(1)
    print("Models ready.")
