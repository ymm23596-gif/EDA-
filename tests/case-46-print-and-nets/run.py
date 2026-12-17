import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import client_audit as ca
import m18


def run():
    left = {"U1": {"1": "5V", "2": "3V3", "3": "GND"}}
    right = {"U1": {"1": "5V", "2": "GND", "4": "3V3"}}
    assert not any(ca.compare_pins(left, left).values())
    diff = ca.compare_pins(left, right)
    assert diff == dict(schematic_only=1, pcb_only=1, net_mismatch=1)
    one = ({"U1": [0, 0, 1, 90], "C1": [1, 2, 1, 0]}, left)
    two = ({"U1": [1, 0, 2, 90], "C2": [1, 2, 1, 0]}, right)
    assert not any(ca.compare_boards(one, one).values())
    assert ca.compare_boards(one, two) == dict(
        refs_removed=1, refs_added=1, moved=1, layer_or_rotation=1,
        pins_removed=1, pins_added=1, net_changed=1,
    )
    remove = m18.shutil.rmtree
    attempts = []

    def locked(path):
        attempts.append(1)
        if len(attempts) < 3:
            raise PermissionError("busy")
        remove(path)

    result = {}
    with patch.object(m18.shutil, "rmtree", locked), patch.object(m18.time, "sleep"):
        with m18.print_workspace(result) as work:
            assert work.parent == ROOT / ".local" / "m18-print"
            (work / "profile").touch()
        assert not work.exists() and len(attempts) == 3 and not result
    with patch.object(m18.shutil, "rmtree", side_effect=PermissionError), patch.object(m18.time, "sleep"):
        with m18.print_workspace(result) as kept:
            pass
        assert kept.exists() and kept.name in result["cleanup"]
        kept.rmdir()
    return {"来源": "合成端点与模拟文件锁", "差异": diff, "释放尝试": len(attempts), "持续占用提示": True}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
