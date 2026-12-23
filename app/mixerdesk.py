"""The Mixer page's rows: one per program, in groups, each in its own place.

Windows knows sessions, and they come and go: a program that restarts, plays
to another device or falls silent gets a new one. The desk keeps a row per
program from the moment it is first heard until Hellrider ends. A closed one
stays where it is, marked as not running. A new one goes to the bottom of its
group. The order and the groups the user chose are in data/mixer.json.
"""

GROUPS = ("Games", "Chat", "Music", "Browser", "Other")
KNOWN = {
    "Chat": ("discord", "discordptb", "discordcanary", "vesktop", "ts3client_win64", "teamspeak", "mumble", "teams", "ms-teams", "slack",
             "telegram", "whatsapp", "whatsapp.root", "signal", "element", "zoom", "skype", "guilded", "webex"),
    "Music": ("hellrider-music", "youtube-music-desktop-app", "youtube music", "spotify", "tidal", "applemusic", "itunes", "deezer",
              "amazon music", "foobar2000", "musicbee", "winamp", "aimp", "plexamp", "qobuz"),
    "Browser": ("chrome", "firefox", "msedge", "brave", "opera", "opera_gx", "vivaldi", "zen", "librewolf", "waterfox", "arc", "chromium", "floorp"),
    "Games": ("steam", "steamwebhelper", "epicgameslauncher", "battle.net", "riotclientservices", "leagueclientux", "galaxyclient", "valorant-win64-shipping"),
}
BY_NAME = {exe: group for group, names in KNOWN.items() for exe in names}
GAME_FOLDERS = ("\\steamapps\\common\\", "\\epic games\\", "\\riot games\\", "\\xboxgames\\", "\\gog galaxy\\games\\", "\\gog games\\",
                "\\ea games\\", "\\ubisoft game launcher\\games\\", "\\battle.net\\", "\\rockstar games\\", "\\curseforge\\minecraft\\")
KEEP = 300                       # programs remembered in the order


def guess(exe: str, path: str = "") -> str:
    """The group of a program nobody has put anywhere."""
    name, path = exe.lower().removesuffix(".exe"), path.lower().replace("/", "\\")
    if name in BY_NAME:
        return BY_NAME[name]
    if name.endswith(("-shipping", "-win64", "-win32")) or any(f in path for f in GAME_FOLDERS):
        return "Games"
    return "Other"


class Desk:
    def __init__(self, groups: dict | None = None, order: list | None = None):
        self.groups = {str(k): v for k, v in (groups if isinstance(groups, dict) else {}).items() if v in GROUPS}    # chosen by the user
        self.order = [str(x) for x in (order if isinstance(order, list) else [])][-KEEP:]
        self.apps: dict[str, dict] = {}
        self._shares: dict[str, dict] = {}       # group -> {"set": volumes as the slider left them, "share": each one's part of it}

    def group_of(self, exe: str, path: str = "") -> str:
        return self.groups.get(exe) or guess(exe, path)

    def update(self, sessions: list[dict]) -> bool:
        """The sessions of this moment. -> True: there is something new to keep."""
        now: dict[str, list] = {}
        for s in sessions:
            now.setdefault(s["exe"], []).append(s)
        for exe, a in self.apps.items():
            if exe not in now:
                a.update(running=False, active=False, peak=0.0, pids=[], recording=None)
        new = False
        for exe, mine in now.items():
            top = next((s for s in mine if s["active"] and s["volume"] is not None), None) or next((s for s in mine if s["volume"] is not None), mine[0])
            if exe not in self.order:
                self.order.append(exe)
                del self.order[:-KEEP]
                new = True
            self.apps[exe] = {**{k: v for k, v in top.items() if k not in ("pid", "path", "pinned")}, "pids": [s["pid"] for s in mine], "running": True,
                              "active": any(s["active"] for s in mine), "peak": max(s["peak"] for s in mine),
                              "recording": next((s["recording"] for s in mine if s["recording"]), None),
                              "group": self.group_of(exe, top.get("path") or "")}
        return new

    def move(self, exe: str, group: str) -> None:
        if group not in GROUPS:
            raise ValueError("there is no such group")
        self.groups[exe] = group
        if exe in self.apps:
            self.apps[exe]["group"] = group
        if exe in self.order:                    # at the bottom of its new group
            self.order.remove(exe)
            self.order.append(exe)

    def snapshot(self) -> list[dict]:
        place = {exe: i for i, exe in enumerate(self.order)}
        return sorted(self.apps.values(), key=lambda a: place.get(a["exe"], KEEP))

    def share_out(self, group: str, volume: int) -> dict:
        """The group's slider: {exe: volume}. The loudest one gets `volume`, the
        others keep their part of it, also after a trip to zero."""
        mine = {a["exe"]: a["volume"] for a in self.apps.values() if a["group"] == group and a["running"] and a["volume"] is not None}
        was = self._shares.get(group)
        if was is None or was["set"] != mine:    # something was moved by itself since: its own part counts from here
            top = max(mine.values(), default=0)
            was = {"share": {exe: v / top if top else 1.0 for exe, v in mine.items()}}
        out = {exe: round(volume * was["share"][exe]) for exe in mine}
        self._shares[group] = {"set": out, "share": was["share"]}
        for exe, v in out.items():               # until Windows tells the same
            self.apps[exe]["volume"] = v
        return out
