"""Build the Windows app folder and release zip with PyInstaller, then check that the result starts.

    python -m pip install -r requirements.txt "pyinstaller>=6.10,<7"
    python tools/build_exe.py
"""
import hashlib
import importlib.metadata as md
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST, BUILD = ROOT / "dist", ROOT / "build"
NAME = "VirtuaStrings"
APP = DIST / NAME
# pulled in by mediapipe's requirements but never used by this app
EXCLUDE = ["jax", "jaxlib", "scipy", "sentencepiece", "tkinter", "IPython", "pytest"]


def copy_licenses(dest: Path):
    shutil.copytree(ROOT / "licenses", dest, dirs_exist_ok=True)
    for dist in md.distributions():
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", dist.metadata["Name"] or "unknown")
        for f in dist.files or []:
            in_info = ".dist-info" in f.parts[0]
            if in_info and re.search(r"licen[sc]e|copying|notice", f.name, re.I):
                src = Path(dist.locate_file(f))
                if src.is_file():
                    out = dest / name
                    out.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, out / f.name)
    for base in (Path(sys.base_prefix), Path(os.__file__).parent):
        if (base / "LICENSE.txt").is_file():
            (dest / "Python").mkdir(exist_ok=True)
            shutil.copy2(base / "LICENSE.txt", dest / "Python" / "LICENSE.txt")
            break


def main():
    shutil.rmtree(APP, ignore_errors=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
           "--name", NAME, "--icon", str(ROOT / "assets" / "virtua.ico"),
           "--distpath", str(DIST), "--workpath", str(BUILD), "--specpath", str(BUILD),
           "--add-data", f"{ROOT / 'assets' / 'virtua.ico'}{os.pathsep}assets",
           "--collect-data", "mediapipe", "--collect-binaries", "mediapipe"]
    for m in EXCLUDE:
        cmd += ["--exclude-module", m]
    subprocess.run(cmd + [str(ROOT / "main.py")], check=True, cwd=ROOT)

    for f in ("LICENSE", "COPYRIGHT", "NOTICE", "THIRD_PARTY_LICENSES.md", "README.md"):
        shutil.copy2(ROOT / f, APP / f)
    copy_licenses(APP / "licenses")

    print("Checking the finished app...")
    exe = APP / (NAME + (".exe" if sys.platform == "win32" else ""))
    report = BUILD / "check.txt"
    report.unlink(missing_ok=True)
    code = subprocess.run([str(exe), "--check", str(report)], timeout=300).returncode
    print(report.read_text(encoding="utf-8") if report.exists() else "The app wrote no report.")
    if code:
        sys.exit("The app was built but did not pass its check.")
    shutil.rmtree(APP / "models", ignore_errors=True)   # downloaded on first launch instead

    z = Path(shutil.make_archive(str(DIST / f"{NAME}-windows"), "zip", DIST, NAME))
    digest = hashlib.sha256(z.read_bytes()).hexdigest()
    (DIST / (z.name + ".sha256")).write_text(f"{digest}  {z.name}\n")
    print(f"Built {z} ({z.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
