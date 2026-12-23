import argparse

from . import show, write

ap = argparse.ArgumentParser(prog="python -m app.preview")
ap.add_argument("--to", metavar="FILE", help="only write the page there")
ap.add_argument("--hosted", action="store_true", help="for a claude.ai page")
a = ap.parse_args()
print(write(a.to, a.hosted) if a.to else show())
