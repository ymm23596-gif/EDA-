import json
from pathlib import Path
import sys
import tempfile

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from m01 import KINDS, knowledge, status


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def expect_rejection(operation):
    try:
        operation()
    except ValueError:
        return
    raise RuntimeError("应拒绝的操作被接受")


def run():
    restored = status(ROOT)
    require(restored["handoff"] and "并发写工程" in restored["blacklist_seeds"], "恢复失败")
    with tempfile.TemporaryDirectory(dir=CASE) as directory:
        isolated = Path(directory)
        for kind in KINDS:
            require(knowledge(isolated, "list", kind) == [], "初始列表非空")
            item = knowledge(isolated, "add", kind, content="测试条目")["id"]
            knowledge(isolated, "edit", kind, item, "修订值")
            require(knowledge(isolated, "list", kind) == [{"id": item, "content": "修订值"}],
                    "持久化读回不一致")
            other = next(other for other in KINDS if other != kind)
            expect_rejection(lambda: knowledge(isolated, "delete", other, item))
            expect_rejection(lambda: knowledge(isolated, "edit", kind, item, " "))
            knowledge(isolated, "delete", kind, item)
            require(knowledge(isolated, "list", kind) == [], "删除后条目仍存在")
    return {"恢复现场": "通过", "黑名单种子": len(restored["blacklist_seeds"]),
            "三类条目增删改查": "通过", "跨类别操作与空文本拒绝": "通过"}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
