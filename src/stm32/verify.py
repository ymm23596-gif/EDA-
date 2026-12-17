"""复核双板约束，输入只能是同一批客户端读回的 Protel2 文本。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from m18_facts import net_map
from client_audit import compare_pins
from design import circuit


def verify(chip, raw):
    parts = circuit(chip)["parts"]
    expected = {ref:{i:v for i,v in p["nets"].items() if v} for ref,p in parts.items()}
    actual = net_map(raw)
    diff = compare_pins(expected, actual)
    if any(diff.values()) or actual.keys() != expected.keys():
        raise ValueError(diff)
    return {"components":len(actual),"pins":sum(map(len,actual.values())),
            "net_count":len({net for row in actual.values() for net in row.values()}),
            "pin_differences":diff}


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("chip", choices=["C8T6","ZET6"])
    parser.add_argument("netlist", type=Path)
    args = parser.parse_args()
    print(verify(args.chip, args.netlist.read_text(encoding="utf-8-sig")))
