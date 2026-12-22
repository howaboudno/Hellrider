"""What Windows' "Uninstall" runs first: stop this Hellrider and take away what
starts it with Windows (a test version gives the logon task back). Python itself
runs from the folder that goes, so the setup program deletes that afterwards."""

import logging
import os
import sys

from . import main as app_main
from . import paths


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    sys.path.insert(0, str(paths.ROOT / "tools"))
    try:
        import apply_update
        os.chdir(paths.HOME)
        apply_update.stop_all(paths.HOME)
    except Exception as e:
        logging.warning("stopping: %s", e)
    try:
        app_main.apply_autostart(False)
    except Exception as e:
        logging.warning("autostart: %s", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
