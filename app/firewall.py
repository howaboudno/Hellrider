"""The hole older versions made in Windows' firewall for the phone (port 8787).
Hellrider only answers this PC now, so the rule lets nobody in, but it has no
business being there. Settings > System > Security takes it away; Windows asks
for an administrator."""

import logging
import os
import subprocess
import time

log = logging.getLogger("firewall")

RULE = "Hellrider"
ASK_S = 60.0


def exists() -> bool:
    if os.name != "nt":
        return False
    try:
        return subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE}"], capture_output=True,
                              timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("could not look: %s", e)
        return False


def remove() -> str | None:
    """An error, or None once it is gone."""
    if not exists():
        return None
    import ctypes
    if ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh.exe",
                                           f'advfirewall firewall delete rule name="{RULE}"', None, 0) <= 32:
        return "Windows did not get the administrator's yes, so the rule is still there"
    end = time.monotonic() + ASK_S
    while time.monotonic() < end:
        time.sleep(0.5)
        if not exists():
            log.info("removed the firewall rule")
            return None
    return "The rule is still there"
