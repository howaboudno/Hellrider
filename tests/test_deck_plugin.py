"""The UlanziDeck plugin is a folder of JSON and JS that only the deck app
ever runs, so these check the things a typo there would break silently:
the manifest's own rules, every file it points at, and that the installer
produces every image the manifest names.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "tools" / "ulanzi-plugin" / "com.hellrider.ulanzideck.ulanziPlugin"
MANIFEST = json.loads((PLUGIN / "manifest.json").read_text(encoding="utf-8"))
APP_JS = (PLUGIN / "plugin" / "app.js").read_text(encoding="utf-8")


def test_uuids_follow_the_sdk_rule():
    # the SDK tells main service from action by the number of dot-segments
    assert len(MANIFEST["UUID"].split(".")) == 4
    for a in MANIFEST["Actions"]:
        assert len(a["UUID"].split(".")) > 4, a["Name"]
        assert a["UUID"].startswith(MANIFEST["UUID"] + ".")


def test_every_file_the_manifest_names_is_there():
    for rel in [MANIFEST["CodePath"], MANIFEST["Icon"], MANIFEST["CategoryIcon"]]:
        assert (PLUGIN / rel).exists() or rel.startswith("assets/icons/"), rel
    for a in MANIFEST["Actions"]:
        assert (PLUGIN / a["PropertyInspectorPath"]).exists(), a["Name"]
        assert a["Controllers"] in (["Keypad"], ["Encoder"], ["Keypad", "Encoder"])
        if "Encoder" in a:                       # a dial layout must be a built-in one:
            assert a["Encoder"]["layout"] in ("$UA1", "$UA2")   # custom files are not implemented
        assert a["DisableAutomaticStates"] is True   # we set the icon ourselves


def test_the_main_service_knows_every_action():
    """Every action in the manifest is one the main service names and acts
    on - a key that exists but does nothing is the failure to catch here."""
    names = re.search(r"\[([^\]]+)\]\.forEach", APP_JS).group(1)
    known = set(re.findall(r'"([a-z]+)"', names))
    for a in MANIFEST["Actions"]:
        tail = a["UUID"].rsplit(".", 1)[1]
        assert tail in known, f"{a['UUID']} is not in the main service's action list"
        assert f"A.{tail}" in APP_JS, f"{a['UUID']} is never acted on"


def test_every_lit_key_is_driven_by_the_live_state():
    """The second image of a two-state action only ever appears because the
    websocket said so, so the state reader has to decide all of them."""
    look = APP_JS[APP_JS.index("function look("):APP_JS.index("function volumeText(")]
    for a in MANIFEST["Actions"]:
        if len(a["States"]) < 2:
            continue
        tail = a["UUID"].rsplit(".", 1)[1]
        assert f"case A.{tail}:" in look, f"{a['Name']} has a lit image nothing switches on"


def test_no_function_is_declared_twice():
    """JavaScript lets a second `function send()` silently replace the first.
    That once turned the dial slot's picture into a volume request."""
    names = re.findall(r"^(?:async\s+)?function\s+(\w+)\s*\(", APP_JS, re.M)
    twice = sorted({n for n in names if names.count(n) > 1})
    assert not twice, f"declared more than once: {twice}"


def test_only_the_hold_key_uses_press_and_release():
    assert "$UD.onKeyDown" in APP_JS and "$UD.onKeyUp" in APP_JS
    assert "MAX_HOLD_MS" in APP_JS          # a hold nobody released still ends
    assert "/hold/down" in APP_JS and "/hold/up" in APP_JS


def test_the_inspectors_load_the_shared_script_and_the_sdk():
    for a in MANIFEST["Actions"]:
        html = (PLUGIN / a["PropertyInspectorPath"]).read_text(encoding="utf-8")
        assert "../common.js" in html and "ulanziApi.js" in html, a["Name"]
        assert 'name="host"' in html and 'name="port"' in html, a["Name"]


def test_the_installer_draws_every_icon(tmp_path):
    out = tmp_path / "built"
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "install_ulanzi_plugin.py"),
                        "--out", str(out), "--only", "desk"],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = out / PLUGIN.name          # one folder per plugin: there are two now
    wanted = {MANIFEST["Icon"], MANIFEST["CategoryIcon"]}
    for a in MANIFEST["Actions"]:
        wanted.add(a["Icon"])
        wanted.update(s["Image"] for s in a["States"])
    for rel in wanted:
        assert (out / rel).exists(), rel
    assert (out / "libs" / "js" / "ulanziApi.js").exists()


def test_the_wide_key_draws_itself():
    """Now playing is the one key that is a picture, not an icon with a
    word on it - and the one that must not redraw on every music frame."""
    assert "setBaseDataIcon" in APP_JS and "toDataURL" in APP_JS
    assert "A.nowplaying) return paint" in APP_JS
    assert "BARS" in APP_JS                      # progress redraws are rationed
    np = next(a for a in MANIFEST["Actions"] if a["UUID"].endswith(".nowplaying"))
    assert len(np["States"]) == 1                # the image is pushed, not picked
    html = (PLUGIN / np["PropertyInspectorPath"]).read_text(encoding="utf-8")
    assert 'name="shape"' in html                # wide key or ordinary one


def test_the_dial_slot_uses_the_sdk_feedback_api():
    """The long strip is the dial area and a plugin owns one 126x140 slot
    of it, through setFeedbackLayout / setFeedback - the only sanctioned
    way onto that screen."""
    assert "setFeedbackLayout" in APP_JS and "setFeedback(" in APP_JS
    lib = (PLUGIN / "libs" / "js" / "ulanziApi.js").read_text(encoding="utf-8")
    assert "setFeedbackLayout(context, layout)" in lib, "the vendored SDK is too old for the dial"
    dial = next(a for a in MANIFEST["Actions"] if a["UUID"].endswith(".nowdial"))
    assert dial["Controllers"] == ["Encoder"]
    assert dial["Encoder"]["layout"] == "$UA1"
    html = (PLUGIN / dial["PropertyInspectorPath"]).read_text(encoding="utf-8")
    assert 'name="layout"' in html and "$UA2" in html
