"""离线验证交付选择、封存、同版检查与失败恢复。"""

import base64
import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from git_case import check_git

from m11 import OPTIONS, checked_source, fixture, publish, read_json, verify
from m11_exports import checked_data, native_file


def run():
    s = fixture()
    r = read_json(CASE / "request.json")
    blocked = []

    def reject(label, action):
        try:
            action()
        except (ValueError, KeyError):
            blocked.append(label)
        else:
            raise AssertionError(label)

    with TemporaryDirectory(dir=CASE) as td:
        parent = Path(td) / "exports"

        def make(record=None, state=None, check=lambda: None):
            record = r if record is None else record

            def fetch(k):
                it = record["native_files"][k]
                if (it["revision"], it["finish_digest"]) != (
                    record["revision"],
                    record["finish_digest"],
                ):
                    raise ValueError("旧输入")
                return checked_source(CASE, it)

            return publish(
                state or s,
                record,
                parent,
                "fixture",
                fetch,
                check,
                r["fixture_timestamp"],
            )

        assert make(dict(r, selections=[]))["files"] == [] and not parent.exists()
        chosen = make()
        assert len(chosen["files"]) == 3 and make() == chosen
        all_result = make(dict(r, selections=list(OPTIONS)))
        assert len(all_result["files"]) == 13
        assert all_result["assembly_map"]["report"]["count"] == 1
        assert all(
            x["timestamp"] == chosen["timestamp"] and x["version"] == r["version"]
            for x in all_result["files"]
        )
        assert all(
            x["name"].isascii() and " " not in x["name"] for x in all_result["files"]
        )
        for field, value in [
            ("finish_digest", "old"),
            ("pcb_uuid", "other"),
            ("revision", "old"),
            ("data_kind", "project"),
            ("selections", ["unknown"]),
            ("version", "../bak"),
        ]:
            reject(field, lambda edited=dict(r, **{field: value}): make(edited))
        reject(
            "清零记录缺失",
            lambda: make(
                state=dict(s, drc_review=dict(s["drc_review"], confirmation=None))
            ),
        )
        reject(
            "无同版外壳",
            lambda: make(
                dict(r, selections=["shell"]), dict(s, enclosure={"complete": False})
            ),
        )
        reject("缺契约", lambda: make(dict(r, firmware_contract={})))
        reject("追溯缺项", lambda: make(dict(r, trace=[])))
        reject(
            "细间距喷锡",
            lambda: make(dict(r, process=dict(r["process"], finish="HASL"))),
        )
        reject(
            "出口含铅",
            lambda: make(dict(r, process=dict(r["process"], lead_free=False))),
        )
        stale = deepcopy(r)
        stale["native_files"]["bom"]["revision"] = "old"
        reject("混入旧 BOM", lambda: make(stale))
        reject("格式错误", lambda: checked_data("assembly", b"not pdf"))
        reject(
            "路径越界",
            lambda: checked_source(CASE, {"path": "README.md", "sha256": ""}),
        )

        def grade(level):
            state = deepcopy(s)
            state["rigor_level"] = state["finishing"]["handoff"]["M09"][
                "rigor_level"
            ] = level
            return state

        assert "firmware_contract" not in make(
            dict(r, selections=["bom", "gerber"], firmware_contract={}), grade("L1")
        )
        l3 = grade("L3")
        reject("L3 缺准备度", lambda: make(state=l3))
        complete = dict(
            r,
            factory={"pcb": "模拟板厂确认", "assembly": "模拟装配厂确认"},
            icd=[
                {
                    "connector": "J1",
                    "protocol": "UART",
                    "mechanical": "2.54 mm",
                    "revision": "A",
                }
            ],
        )
        assert make(complete, l3)["icd"] == complete["icd"]
        item = dict(r["native_files"]["assembly"], name="Custom.pdf")
        assert (
            len(make(dict(r, selections=["drawing"], other={"drawing": item}))["files"])
            == 1
        )
        dest = ROOT / chosen["folder"]
        reject(
            "设计修订后旧包失效",
            lambda: verify(dest, chosen, dict(s, layout={"revision": "changed"})),
        )
        (dest / chosen["files"][0]["name"]).write_bytes(b"changed")
        reject("产物被改动", lambda: verify(dest, chosen, s))
        calls = []

        def interrupt():
            if calls:
                raise ValueError("导出期间变化")
            calls.append(True)

        before = set(parent.iterdir())
        reject(
            "导出期间变化",
            lambda: make(dict(r, selections=["position"]), check=interrupt),
        )
        assert set(parent.iterdir()) == before
        raw = checked_source(CASE, r["native_files"]["bom"])
        with patch(
            "m11_exports.query",
            side_effect=[
                {"returns": {"type": "File | undefined"}},
                {"data": base64.b64encode(raw).decode(), "size": len(raw)},
            ],
        ) as query:
            assert native_file("mock", "pcb", "bom", r) == raw
            assert json.loads(query.call_args.args[-1])["params"] == ["Bom", "csv"]
        git_result = check_git(Path(td))
    return {
        "空选文件数": 0,
        "默认文件数": 3,
        "全选文件数": 13,
        "版本": r["version"],
        "标签": r["version"] + "-M11",
        "Git交付": git_result,
        "异常拦截": blocked,
        "其它与分级": "通过",
        "模拟原生BOM": "UTF-16LE 读回并转换为标准 CSV",
        "交付中断": "无半成品",
        "硬件验证": "待实际工程",
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
