"""app/shell/library.js in a real browser, on a page that answers like YouTube
Music: signed in or not, two pages of playlists, both kinds of continuation."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ui import BROWSER, app_url, cdp  # noqa: E402,F401

pytestmark = pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")
SCRIPT = (Path(__file__).resolve().parent.parent / "app" / "shell" / "library.js").read_text(encoding="utf-8")


def tile(pid, title, owned=False):
    menu = [{"menuNavigationItemRenderer": {"navigationEndpoint": {"playlistEditorEndpoint": {"playlistId": pid}}}}] if owned else []
    return {"musicTwoRowItemRenderer": {
        "title": {"runs": [{"text": title, "navigationEndpoint": {"browseEndpoint": {"browseId": "VL" + pid}}}]},
        "subtitle": {"runs": [{"text": "Cephean"}, {"text": " • "}, {"text": "17k views"}]},
        "thumbnailRenderer": {"musicThumbnailRenderer": {"thumbnail": {"thumbnails": [{"url": "https://i/x.jpg"}]}}},
        "menu": {"menuRenderer": {"items": menu}}}}


NEW = {"musicTwoRowItemRenderer": {"title": {"runs": [{"text": "New playlist"}]},
                                   "navigationEndpoint": {"createPlaylistEndpoint": {}}}}
PAGES = [
    {"contents": {"grid": {"gridRenderer": {"items": [NEW, tile("PLa", "Mine", True), tile("PLb", "Swamp")],
                                            "continuations": [{"nextContinuationData": {"continuation": "C1"}}]}}}},
    {"continuationContents": {"gridContinuation": {"items": [
        tile("PLc", "Dungeon"), {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": "C2"}}}}]}}},
    {"onResponseReceivedActions": [{"appendContinuationItemsAction": {"continuationItems": [tile("PLd", "Ice")]}}]},
]


def run(cdp, app_url, logged_in=True, status=200):
    return cdp.run(app_url + "/", """new Promise(async done => {
      const pages = %s, calls = []; let n = 0;
      window.chrome = window.chrome || {}; window.chrome.webview = { postMessage: m => done({ said: JSON.parse(m), calls }) };
      document.cookie = 'SAPISID=key/123; path=/';
      const cfg = { INNERTUBE_CONTEXT: { client: { clientName: 'WEB_REMIX' } }, LOGGED_IN: %s, SESSION_INDEX: 1, SIGNIN_URL: 'https://accounts.google.com/x' };
      window.ytcfg = { get: k => cfg[k] };
      window.fetch = async (url, o) => { calls.push([url, JSON.parse(o.body), o.headers.Authorization, o.headers['X-Goog-AuthUser']]); return { ok: %d === 200, status: %d, json: async () => pages[n++] }; };
      %s
    })""" % (json.dumps(PAGES), json.dumps(logged_in), status, status, SCRIPT))


def test_reads_every_page(cdp, app_url):  # noqa: F811
    out = run(cdp, app_url)
    assert out["said"]["signedIn"] is True
    assert [(p["id"], p["title"], p["owned"]) for p in out["said"]["playlists"]] == [
        ("PLa", "Mine", True), ("PLb", "Swamp", False), ("PLc", "Dungeon", False), ("PLd", "Ice", False)]
    calls = out["calls"]
    assert calls[0][1]["browseId"] == "FEmusic_liked_playlists" and calls[0][3] == "1"
    assert calls[0][2].startswith("SAPISIDHASH ") and "key/123" not in json.dumps(out)
    assert "continuation=C1" in calls[1][0] and calls[2][1]["continuation"] == "C2" and len(calls) == 3


def test_not_signed_in_and_refused(cdp, app_url):  # noqa: F811
    out = run(cdp, app_url, logged_in=False)
    assert out["said"] == {"signedIn": False, "signIn": "https://accounts.google.com/x"} and not out["calls"]
    assert "403" in run(cdp, app_url, status=403)["said"]["error"]
