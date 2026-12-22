"""Starting with Windows must not leave a command prompt behind.

`start "" /min run.bat` runs the batch file under `cmd /K`, so the prompt
outlived it on every boot. The Startup folder now holds a shortcut straight to
pythonw.exe, and no step of the path may go through cmd or a batch file.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import main as app_main


def read_link(path: Path) -> dict:
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:HR_LINK);"
              "@{target=$s.TargetPath; args=$s.Arguments; cwd=$s.WorkingDirectory} | ConvertTo-Json")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                         text=True, check=True, env=dict(os.environ, HR_LINK=str(path)))
    return json.loads(out.stdout)


@pytest.fixture
def startup(tmp_path, monkeypatch):
    folder = tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    folder.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return folder


def test_the_startup_entry_is_a_windowless_shortcut(startup):
    (startup / "Hellrider.bat").write_text('start "" /min "run.bat"\n', encoding="ascii")
    app_main.apply_autostart(True)
    assert not (startup / "Hellrider.bat").exists(), "the batch file that kept cmd open is still there"
    link = read_link(startup / "Hellrider.lnk")
    assert Path(link["target"]).name.lower() == "pythonw.exe"
    assert "boot.pyw" in link["args"] and "cmd" not in link["args"].lower()
    assert Path(link["cwd"]) == ROOT


def test_switching_it_off_removes_both_kinds_of_entry(startup):
    (startup / "Hellrider.bat").write_text("old\n", encoding="ascii")
    app_main.apply_autostart(True)
    (startup / "Hellrider.bat").write_text("old\n", encoding="ascii")
    app_main.apply_autostart(False)
    assert list(startup.iterdir()) == []


def test_the_boot_launcher_goes_straight_to_python():
    code = (ROOT / "tools" / "boot.pyw").read_text(encoding="utf-8")
    ns = {"__file__": str(ROOT / "tools" / "boot.pyw"), "__name__": "boot"}
    exec(compile(code, "boot.pyw", "exec"), ns)
    cmd = ns["command"]()
    assert cmd[1:3] == ["-m", "app.main"] and "--background" in cmd
    assert not any(part.lower().endswith((".bat", "cmd.exe")) for part in cmd)
    assert "shell=True" not in code
