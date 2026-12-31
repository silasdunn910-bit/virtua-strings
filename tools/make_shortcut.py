"""Create a Windows desktop shortcut for Virtua Strings (called by Install.bat)."""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
pyw = root / ".venv" / "Scripts" / "pythonw.exe"
if sys.platform != "win32" or not pyw.exists():
    print("  (skipping shortcut)")
    sys.exit(0)


def q(p):  # PowerShell single-quoted literal
    return "'" + str(p).replace("'", "''") + "'"


ps = (
    "$d=[Environment]::GetFolderPath('Desktop');"
    "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Virtua Strings.lnk'));"
    f"$s.TargetPath={q(pyw)};"
    f"$s.Arguments={q(chr(34) + str(root / 'main.py') + chr(34))};"
    f"$s.WorkingDirectory={q(root)};"
    f"$s.IconLocation={q(root / 'assets' / 'virtua.ico')};"
    "$s.Description='Virtua Strings - play strings in the air';$s.Save();$o=Join-Path $d 'AETHER.lnk'; if (Test-Path $o) { Remove-Item $o }"
)
r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                   capture_output=True, text=True)
print("  Desktop shortcut created." if r.returncode == 0 else f"  Shortcut failed: {r.stderr.strip()[:200]}")
