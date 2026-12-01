"""The Makefile test groups (used by `make test-*` and the /verify agents) must cover every
test directory exactly once, so parallel verification never silently skips a test."""
import re
from common.run import REPO

def test_groups_cover_every_test_dir_once():
    mk = (REPO / "Makefile").read_text().replace("\\\n", " ")
    groups = {}
    for name in ("TEST_FAST", "TEST_MEM", "TEST_PIXEL", "TEST_SYSTEM", "TEST_CHIP"):
        m = re.search(rf"^{name}\s*:=\s*(.+)$", mk, re.M)
        assert m, name
        groups[name] = m.group(1).split()
    listed = [d for g in groups.values() for d in g]
    assert len(listed) == len(set(listed)), "a directory is in two groups"
    have = {f"tb/{p.parent.name}" for p in (REPO / "tb").glob("*/test_*.py")} | {"model/tests"}
    assert set(listed) == have, f"missing {sorted(have - set(listed))}, extra {sorted(set(listed) - have)}"
