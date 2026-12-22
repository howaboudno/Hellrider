"""CLI device lister (Phase 0 acceptance): all WASAPI endpoints by name."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sounddevice as sd  # noqa: E402
from app.engine import devices  # noqa: E402


def main():
    print("Host APIs:", ", ".join(a["name"] for a in sd.query_hostapis()))
    print()
    print(f"{'idx':>4} {'in':>3} {'out':>4} {'rate':>7}  name  (WASAPI only)")
    print("-" * 76)
    for d in devices.list_devices():
        print(f"{d['index']:>4} {d['max_input_channels']:>3} "
              f"{d['max_output_channels']:>4} {d['default_samplerate']:>7.0f}  {d['name']}")
    print()
    for kind in ("capture", "broadcast", "monitor"):
        r = devices.resolve(kind, None)
        print(f"auto {kind:>9}: {r['name'] if r else '--- not found (setup required) ---'}")


if __name__ == "__main__":
    main()
