import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import interactions as qa
import task_mode as mode
import m02
import mounting
from m14_eda import transaction

plan = json.loads((ROOT / "tests/case-04-m04-schematic/plan.json").read_text("utf8"))
plan.update(data_kind="project")
for part in plan["parts"]:
    part.update(mount="贴片")
c = plan["example_context"]


def review():
    return m02.review(c, plan, m02.timestamp(plan["example_time"]))


with TemporaryDirectory(dir=ROOT) as folder, patch.object(mode, "ROOT", Path(folder)):
    assert not mode.active()
    assert review()["card"]["assembly"]["question"]
    assert qa.ask("测试", ["A", "B"], "A", "用于测试", read=lambda: "全自动模式") == "A"
    epoch = mode.ticket()
    assert (
        epoch and qa.ask("测试", ["A", "B"], "B", "用于测试", read=lambda: 1 / 0) == "B"
    )
    assert qa.resolve("A", "B", "优先明确选择") == "A"
    assert review()["review_ready"]
    plan["mounting"] = "插件"
    assert review()["issues"] and not review()["review_ready"]
    del plan["mounting"]

    class Editor:
        uuid = "test"
        value = 0

        def read(self):
            return self.value

        def apply(self, ops):
            self.value += len(ops)
            mode.switch("结束全自动模式")

        def restore(self, backup):
            self.value = backup

    editor = Editor()
    editor.folder = Path(folder)
    try:
        with transaction(editor, "test", [1, 2], epoch):
            raise AssertionError
    except ValueError as exc:
        assert "暂停" in str(exc)
    assert editor.value == 0 and not mode.active() and review()["questions"]
    assert qa.ask("测试", ["A", "B"], "B", "用于测试", read=lambda: "A") == "A"
    mode.switch("on")
    assert mode.ticket() != epoch
    mode.switch("end")
    assert not mode.active()
    mode.switch("on")
    (Path(folder) / ".eda-master/state.json").write_text(
        '{"task_id":"next"}', encoding="utf8"
    )
    assert not mode.active()
    for pkg, expected in [("DIP-8", "插件"), ("R0603", "贴片"), ("unknown", "待核对")]:
        assert mounting.classify(dict(code="X", package=pkg))[0] == expected
    plan["parts"][0].update(package="BGA-144")
    assert not review()["card"]["assembly"]["question"]
    assert mounting.evaluate(dict(plan, complexity="复杂"))["simple"] is False
print(
    json.dumps(
        {
            "中途开启和结束": "通过",
            "退出时中断批量并回滚试写": "模拟通过",
            "简单电路询问和复杂电路分流": "通过",
            "跨任务默认关闭": True,
        },
        ensure_ascii=False,
    )
)
