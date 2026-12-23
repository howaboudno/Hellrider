"""Windows' firewall. The rule older versions made for the phone (port 8787) is a
leftover that Settings > System > Security takes away. The one for the phones of
app/phones.py opens only their port, for this home network only, and only where
Windows calls the network private. Windows asks for an administrator each time."""

import logging
import os
import subprocess
import time

log = logging.getLogger("firewall")

RULE = "Hellrider"
ASK_S = 60.0


def phone_rule(port: int) -> str:
    return f"Hellrider phones {port}"


def exists(rule: str = RULE) -> bool:
    if os.name != "nt":
        return False
    try:
        return subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={rule}"], capture_output=True,
                              timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("could not look: %s", e)
        return False


def _ask(what: str, rule: str, there: bool) -> str | None:
    """Runs netsh as an administrator and waits until the rule is there, or gone."""
    import ctypes
    if ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh.exe", f"advfirewall firewall {what}", None, 0) <= 32:
        return "Windows did not get the administrator's yes, so nothing has changed in the firewall"
    end = time.monotonic() + ASK_S
    while time.monotonic() < end:
        time.sleep(0.5)
        if exists(rule) == there:
            log.info("%s the firewall rule %s", "made" if there else "removed", rule)
            return None
    return "The firewall rule could not be made" if there else "The rule is still there"


def remove(rule: str = RULE) -> str | None:
    """An error, or None once it is gone."""
    return _ask(f'delete rule name="{rule}"', rule, False) if exists(rule) else None


def let_phones_in(port: int) -> str | None:
    rule = phone_rule(port)
    if os.name != "nt" or os.environ.get("HELLRIDER_NO_AUDIO") or exists(rule):
        return None
    return _ask(f'add rule name="{rule}" dir=in action=allow protocol=TCP localport={int(port)} remoteip=localsubnet profile=private', rule, True)


def public_network() -> bool:
    """Windows calls this network public, and then keeps phones out whatever the rule says."""
    if os.name != "nt":
        return False
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-NetConnectionProfile).NetworkCategory"], capture_output=True,
                           text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        said = r.stdout.split()
        return bool(said) and all(x == "Public" for x in said)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("the kind of network: %s", e)
        return False
