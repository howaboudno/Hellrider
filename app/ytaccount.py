"""The user's own YouTube account: liking any song, and adding to playlists.

YouTube Music Desktop's companion server can do neither (it only likes the
song that plays), so these go to Google's official YouTube Data API. The user
makes a free "OAuth client" at Google once (the steps are in Settings > Music)
and signs in, in their own browser; Google hands back a key that can be taken
away at any time at myaccount.google.com/connections. Hellrider never sees the
password. The client and the key are kept in data/google.json, which no API
call returns and no backup or package contains.

A YouTube Music playlist is a YouTube playlist and a song is a video, so
nothing has to be translated. Free quota: 10 000 units a day; a like or an
addition costs 50.
"""

import base64
import hashlib
import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import storage

log = logging.getLogger("ytaccount")

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
SCOPE = "https://www.googleapis.com/auth/youtube"
SIGN_IN_WITHIN = 600.0       # s a started sign-in stays valid


class AccountError(Exception):
    pass


def _plain(reason: str, message: str) -> str:
    """Google's reason, for somebody who does not read API documentation."""
    return {
        "quotaExceeded": "Google's free limit for today is used up - it resets overnight",
        "accessNotConfigured": "The YouTube Data API is not switched on in your Google project yet (step 2)",
        "playlistNotFound": "That playlist cannot be edited from this account",
        "playlistItemsNotAccessible": "That playlist cannot be edited from this account",
        "playlistForbidden": "That playlist is not yours to edit",
        "videoNotFound": "That song is not available to this account",
        "videoRatingDisabled": "That song cannot be liked",
        "youtubeSignupRequired": "This Google account has no YouTube channel yet",
    }.get(reason) or message or reason or "Google said no"


class Account:
    def __init__(self, path, on_change=None):
        self._path = path
        self._on_change = on_change or (lambda: None)
        self._lock = threading.Lock()
        d = storage.load_json(path, {})
        d = d if isinstance(d, dict) else {}
        self._id = d.get("client_id") or ""
        self._secret = d.get("client_secret") or ""
        self._refresh = d.get("refresh_token") or ""
        self._access, self._access_until = "", 0.0
        self._pending: dict = {}            # state -> (verifier, redirect, started)
        self.error = ""

    def snapshot(self) -> dict:
        return {"configured": bool(self._id), "connected": bool(self._refresh), "error": self.error}

    def _save(self):
        storage.atomic_write_json(self._path, {"client_id": self._id, "client_secret": self._secret,
                                               "refresh_token": self._refresh})
        self._on_change()

    # ------------------------------------------------------------ signing in

    def configure(self, client_id: str, client_secret: str) -> str | None:
        client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
        if not client_id.endswith(".apps.googleusercontent.com"):
            return "That is not a client ID - it ends in .apps.googleusercontent.com"
        if not client_secret:
            return "The client secret is missing"
        if (client_id, client_secret) != (self._id, self._secret):
            self._refresh = self._access = ""
        self._id, self._secret, self.error = client_id, client_secret, ""
        self._save()
        return None

    def start(self, redirect: str) -> str:
        """The address to open in the browser."""
        if not self._id:
            raise AccountError("fill in the client ID and secret first")
        now = time.monotonic()
        self._pending = {k: v for k, v in self._pending.items() if now - v[2] < SIGN_IN_WITHIN}
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        self._pending[state] = (verifier, redirect, now)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return AUTH + "?" + urllib.parse.urlencode({
            "client_id": self._id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
            "access_type": "offline", "prompt": "consent", "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"})

    def finish(self, state: str, code: str, error: str = "") -> None:
        """Google sent the browser back."""
        verifier, redirect, started = self._pending.pop(state or "", (None, None, 0.0))
        if not verifier or time.monotonic() - started > SIGN_IN_WITHIN:
            raise AccountError("This sign-in has expired - press Sign in again")
        if error or not code:
            raise AccountError("Sign-in was cancelled" if error == "access_denied" else f"Google answered: {error}")
        r = self._token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                         "code_verifier": verifier})
        if not r.get("refresh_token"):
            raise AccountError("Google gave no lasting key - press Sign in again")
        self._refresh, self.error = r["refresh_token"], ""
        self._keep(r)
        self._save()
        log.info("signed in to YouTube for likes and playlists")

    def sign_out(self) -> None:
        key, self._refresh, self._access, self.error = self._refresh, "", "", ""
        self._save()
        if key:
            try:
                urllib.request.urlopen(urllib.request.Request(
                    REVOKE, data=urllib.parse.urlencode({"token": key}).encode()), timeout=6).close()
            except Exception as e:
                log.info("revoking the key: %s", type(e).__name__)

    def _keep(self, r: dict) -> None:
        self._access = r.get("access_token") or ""
        self._access_until = time.monotonic() + float(r.get("expires_in") or 0) - 60

    def _token(self, form: dict) -> dict:
        form = {"client_id": self._id, "client_secret": self._secret, **form}
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    TOKEN, data=urllib.parse.urlencode(form).encode()), timeout=10) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                d = json.loads(e.read())
            except ValueError:
                d = {}
            if d.get("error") == "invalid_grant":
                raise AccountError("The sign-in has run out - sign in again in Settings > Music") from None
            if d.get("error") == "invalid_client":
                raise AccountError("Google does not know that client ID and secret") from None
            raise AccountError(d.get("error_description") or f"Google answered {e.code}") from None
        except OSError as e:
            raise AccountError(f"Google is not reachable ({type(e).__name__})") from None

    def _key(self) -> str:
        with self._lock:
            if not self._refresh:
                raise AccountError("not signed in")
            if not self._access or time.monotonic() > self._access_until:
                try:
                    self._keep(self._token({"grant_type": "refresh_token", "refresh_token": self._refresh}))
                except AccountError as e:
                    if "run out" in str(e):
                        self._refresh, self.error = "", str(e)
                        self._save()
                    raise
            return self._access

    # ------------------------------------------------------------ the API

    def _api(self, method: str, path: str, params: dict, body: dict | None = None) -> dict:
        req = urllib.request.Request(f"{API}/{path}?{urllib.parse.urlencode(params)}", method=method,
                                     data=json.dumps(body).encode() if body is not None else
                                     (b"" if method == "POST" else None))
        req.add_header("Authorization", "Bearer " + self._key())
        if body is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            try:
                d = json.loads(e.read()).get("error") or {}
            except ValueError:
                d = {}
            if e.code == 401:
                self._access = ""
            reason = ((d.get("errors") or [{}])[0]).get("reason", "")
            log.info("%s %s: %s %s", method, path, e.code, reason)
            raise AccountError(_plain(reason, d.get("message", ""))) from None
        except OSError as e:
            raise AccountError(f"Google is not reachable ({type(e).__name__})") from None

    def rate(self, video_id: str, like: bool) -> None:
        self._api("POST", "videos/rate", {"id": video_id, "rating": "like" if like else "none"})

    def liked(self, ids: list[str]) -> dict[str, bool]:
        out = {}
        for i in range(0, len(ids), 50):
            r = self._api("GET", "videos/getRating", {"id": ",".join(ids[i:i + 50])})
            out.update({x["videoId"]: x.get("rating") == "like" for x in r.get("items") or []})
        return out

    def add(self, playlist_id: str, video_id: str) -> None:
        if playlist_id in ("LM", "LL"):                # "Liked music" takes likes, not additions
            return self.rate(video_id, True)
        self._api("POST", "playlistItems", {"part": "snippet"}, {"snippet": {
            "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}})

    def create(self, title: str) -> str:
        return self._api("POST", "playlists", {"part": "snippet,status"}, {
            "snippet": {"title": title[:150]}, "status": {"privacyStatus": "private"}})["id"]

    def tracks(self, playlist_id: str, limit: int = 200) -> list[dict]:
        """The songs of a playlist of this account (private ones included)."""
        out, page = [], ""
        while len(out) < limit:
            r = self._api("GET", "playlistItems", {"part": "snippet", "maxResults": 50,
                                                   "playlistId": "LL" if playlist_id == "LM" else playlist_id,
                                                   **({"pageToken": page} if page else {})})
            for it in r.get("items") or []:
                sn = it.get("snippet") or {}
                vid = (sn.get("resourceId") or {}).get("videoId")
                th = sn.get("thumbnails") or {}
                if vid and th:                          # no pictures: deleted or private
                    out.append({"type": "song", "videoId": vid, "title": sn.get("title") or "",
                                "subtitle": (sn.get("videoOwnerChannelTitle") or "").removesuffix(" - Topic"),
                                "thumb": (th.get("medium") or th.get("default") or {}).get("url")})
            page = r.get("nextPageToken")
            if not page:
                break
        return out[:limit]
