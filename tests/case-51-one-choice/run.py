"""单题委托与分支选择，不启动客户端。"""

import io
import json
import sys
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import interactions as qa
import m12_review
import m17
import m18
import s9


def run():
    log = io.StringIO()
    choices = ["方案一", "方案二", "其它"]
    with redirect_stderr(log):
        for answer in [*qa.ALIASES, "3"]:
            assert (
                qa.ask("第一题", choices, "方案一", "符合当前约束", read=lambda: answer) == "方案一"
            )
            assert qa.ask("下一题", choices, "方案一", "符合当前约束", read=lambda: "2") == "方案二"
        assert qa.ask("手动", choices, "方案二", "条件变化", read=lambda: "4") == "其它"
        try:
            qa.ask("不能默认", choices, "方案一", "推荐", read=lambda: "")
        except ValueError:
            pass
        else:
            raise AssertionError("不能将未选视为委托")
        assert m12_review.decision("L2", "我不清楚") is True
        assert qa.WARNING in m12_review.decision("L2", None)
        with (
            patch.object(sys.stdin, "isatty", return_value=True),
            patch("builtins.input", return_value="我不知道"),
        ):
            assert not m18.ask()
        for opts in (m17.ask(["资料"])["options"], s9.RETRY, qa.options(qa.options(choices))):
            assert opts.count(qa.OPTION) == 1
    assert log.getvalue().count("已选择随便") == 6 and "最终成品可能不理想" in log.getvalue()
    return {
        "三种说法等效": True,
        "下一题重新选择": True,
        "空答不委托": True,
        "保留手册默认否": True,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
