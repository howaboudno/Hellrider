"""app/leftovers.py: a new version makes what started an older Hellrider start
this one, and leaves settings, old folders and a test version alone.

The shortcuts are real, in a scratch folder. No test reads or changes this
PC's own shortcuts or logon tasks."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import leftovers, paths, takeover  # noqa: E402


def installed(home: Path, *programs: str, channel="stable") -> Path:
    for i, p in enumerate(programs):
        v = home / "versions" / p
        (v / "app").mkdir(parents=True)
        (v / "build.json").write_text(json.dumps({"channel": channel, "build": int(p.split("-b")[1]),
                                                  "version": p.split("-b")[0], "runtime": f"py{i}"}))
        (home / "runtime" / f"py{i}").mkdir(parents=True)
    (home / "current.txt").write_text(f"{programs[-1]}\npy{len(programs) - 1}\n")
    (home / "Hellrider.exe").write_bytes(b"")
    (home / "data").mkdir()
    return home


def unzipped(folder: Path) -> Path:
    for d in ("app", "tools", "data"):
        (folder / d).mkdir(parents=True)
    (folder / "app" / "main.py").write_text("")
    (folder / "run.bat").write_text("")
    (folder / "data" / "settings.json").write_text('{"mine": 1}')
    return folder


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """This Hellrider, an old one, a test version, and a PC's shortcut folders."""
    class PC:
        home = installed(tmp_path / "Programs" / "Hellrider", "4.1-b1", "4.2-b2", "4.3-b3")
        old = unzipped(tmp_path / "dev" / "Hellrider old")
        test = installed(tmp_path / "Programs" / "Hellrider Test", "4.4-b4", channel="test-x")
        where = {n: str(tmp_path / n) for n in ("desktop", "menu", "taskbar")} | {"startup": str(tmp_path / "menu" / "Startup")}
        applied = []

        def link(self, place, name, target, args=""):
            f = Path(self.where[place]) / name
            leftovers._powershell("$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:F);"
                                  "$l.TargetPath = $env:T; $l.Arguments = $env:A; $l.Save()", F=str(f), T=str(target), A=args)
            return f

        def tidy(self, autostart=True):
            leftovers.tidy_entries(autostart, self.applied.append, self.where, tasks="")

        def links(self):
            return {(e["place"], Path(e["item"]).name): e["target"] for e in leftovers.entries(self.where, tasks="")}
    for d in PC.where.values():
        Path(d).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(paths, "HOME", PC.home)
    monkeypatch.setattr(paths, "DATA", PC.home / "data")
    monkeypatch.setattr(paths, "INSTALLED", True)
    return PC()


def boot(folder):
    return f'"{folder}\\tools\\boot.pyw"'


def test_the_logon_task_that_started_the_old_one_goes(pc):
    e = {"place": "task", "item": "Hellrider", "target": r"C:\Python313\pythonw.exe", "args": boot(pc.old)}
    assert leftovers.plan([e], pc.home) == {"remove": [], "point": [], "tasks": ["Hellrider"], "starts": False}


@pytest.mark.parametrize("target", ["this", "test", r"C:\Windows\System32\cmd.exe"])
def test_a_logon_task_that_is_right_or_not_ours_stays(pc, target):
    target = {"this": pc.home / "Hellrider.exe", "test": pc.test / "Hellrider.exe"}.get(target, target)
    e = {"place": "task", "item": "Hellrider", "target": str(target), "args": "--boot"}
    todo = leftovers.plan([e], pc.home)
    assert todo["tasks"] == [] and todo["starts"] is True


def test_shortcuts(pc):
    exe = pc.home / "Hellrider.exe"
    pc.link("desktop", "Hellrider.lnk", exe)
    pc.link("desktop", "Hellrider 2.lnk", pc.old / "run.bat")
    pc.link("desktop", "Hellrider Test.lnk", pc.test / "Hellrider.exe")
    pc.link("desktop", "Notepad.lnk", r"C:\Windows\notepad.exe")
    pc.link("menu", "Hellrider Preview.lnk", exe, "--preview")
    pc.link("menu", "Old.lnk", pc.old / "run.bat")
    pc.link("taskbar", "Hellrider.lnk", pc.old / "bin" / "HellriderWindow.exe")
    pc.link("startup", "Hellrider.lnk", sys.executable, boot(pc.old))
    (Path(pc.where["startup"]) / "Hellrider.bat").write_text(f'@start "" /min "{pc.old}\\run.bat"\n')
    (Path(pc.where["startup"]) / "mine.bat").write_text('@start "" /min "C:\\Games\\run.bat"\n')
    pc.tidy()
    got = {k: v.lower() for k, v in pc.links().items()}
    here = str(exe).lower()
    assert got == {("desktop", "Hellrider.lnk"): here, ("desktop", "Notepad.lnk"): r"c:\windows\notepad.exe",
                   ("desktop", "Hellrider Test.lnk"): str(pc.test / "Hellrider.exe").lower(),
                   ("menu", "Hellrider Preview.lnk"): here,
                   ("menu", "Old.lnk"): here,              # the only one there that opens Hellrider: sent here
                   ("taskbar", "Hellrider.lnk"): here,     # a pin is sent here, never deleted
                   ("startup", "mine.bat"): r"c:\games\run.bat"}
    assert pc.applied == [True], "the switch says on and nothing started this one"
    assert (pc.old / "data" / "settings.json").read_text() == '{"mine": 1}' and (pc.old / "run.bat").exists()


def test_with_the_switch_off_nothing_starts_with_windows(pc):
    pc.link("startup", "Hellrider.lnk", sys.executable, boot(pc.old))
    pc.tidy(autostart=False)
    assert pc.links() == {} and pc.applied == []


def test_what_counts_as_old(pc, tmp_path):
    other = installed(tmp_path / "elsewhere" / "Hellrider", "4.0-b1")
    assert leftovers.is_old(pc.old, pc.home) and leftovers.is_old(other, pc.home)
    assert leftovers.is_old(tmp_path / "Hellrider-v3 gone", pc.home)
    assert not leftovers.is_old(Path(str(pc.home).upper()), pc.home)
    for no in (None, pc.test, tmp_path / "gone", tmp_path):
        assert not leftovers.is_old(no, pc.home), no
    in_version = pc.home / "versions" / "4.1-b1"
    assert leftovers.home_of(str(in_version / "bin" / "HellriderWindow.exe"), "") == pc.home


def test_this_version_and_the_one_before_stay(pc):
    assert sorted(leftovers.tidy_versions(pc.home)) == ["4.1-b1", "py0"]
    assert sorted(d.name for d in (pc.home / "versions").iterdir()) == ["4.2-b2", "4.3-b3"]
    assert sorted(d.name for d in (pc.home / "runtime").iterdir()) == ["py1", "py2"]


def test_no_version_goes_while_the_one_in_use_is_missing(pc):
    (pc.home / "current.txt").write_text("9.9-b9\npy9\n")
    assert leftovers.tidy_versions(pc.home) == []


def test_no_version_goes_during_a_download(pc):
    (pc.home / "data" / "update-download").mkdir()
    with pytest.raises(OSError):
        leftovers.tidy_versions(pc.home)
    assert len(list((pc.home / "versions").iterdir())) == 3 and len(list((pc.home / "runtime").iterdir())) == 3


def test_once_per_version_and_again_when_it_failed(pc, monkeypatch):
    ran = []
    monkeypatch.setattr(leftovers, "tidy_apps_list", lambda v: None)
    monkeypatch.setattr(paths, "build", lambda: {"channel": "stable", "build": 3, "version": "4.3"})
    monkeypatch.setattr(leftovers, "tidy_entries", lambda *a: ran.append(a))
    (pc.home / "data" / "settings.json").write_text('{"mine": 2}')
    assert leftovers.tidy(True, None) is True and leftovers.tidy(True, None) is False and len(ran) == 1
    assert leftovers.tidy(True, None, again=True) is True and len(ran) == 2, "Setup always does it"
    monkeypatch.setattr(paths, "build", lambda: {"channel": "stable", "build": 4, "version": "4.4"})

    def fails(*a):
        ran.append(a)
        raise OSError("no")
    monkeypatch.setattr(leftovers, "tidy_entries", fails)
    assert leftovers.tidy(True, None) is False and leftovers.tidy(True, None) is False and len(ran) == 4
    assert (pc.home / "data" / "settings.json").read_text() == '{"mine": 2}'


def test_a_test_version_leaves_the_shortcuts_alone(pc, monkeypatch):
    monkeypatch.setattr(leftovers, "tidy_apps_list", lambda v: None)
    monkeypatch.setattr(paths, "build", lambda: {"channel": "test-x", "build": 4, "version": "4.4"})
    monkeypatch.setattr(leftovers, "tidy_entries", lambda *a: 1 / 0)
    assert leftovers.tidy(True, None) is True


def test_a_checkout_does_nothing(monkeypatch):
    monkeypatch.setattr(leftovers, "tidy_entries", lambda *a: 1 / 0)
    assert not paths.INSTALLED and leftovers.tidy(True, None) is False


def test_the_mark_does_not_move_to_another_install():
    assert takeover.NOT_MOVED.match(leftovers.DONE)
