"""No test file may fall between the PCs that share the tests on GitHub."""
import re
from pathlib import Path

import shares

ROOT = Path(__file__).resolve().parent.parent


def test_every_file_is_in_exactly_one_share():
    everything = sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))
    for count in (1, 2, 4, 7):
        got = shares.shares(count)
        assert len(got) == count and all(got)
        assert sorted(sum(got, [])) == everything


def test_the_build_runs_all_the_shares():
    text = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
    listed = [int(n) for n in re.search(r"share: \[([\d, ]+)\]", text)[1].split(",")]
    total = int(re.search(r"shares\.py \$\{\{ matrix\.share \}\} (\d+)", text)[1])
    needed = int(re.search(r'SHARES: "(\d+)"', text)[1])
    assert listed == list(range(1, total + 1)) and needed == total
