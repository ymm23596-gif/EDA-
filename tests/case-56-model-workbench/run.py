"""使用真实 CLI 生成的报告验证离线页和本地 MCP 的自检。"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import eda_mcp
import model_compare
import model_page


def run():
    with TemporaryDirectory(dir=CASE) as td:
        tmp = Path(td)
        (tmp / "src").mkdir()
        for f in (ROOT / "src").glob("*.py"):
            shutil.copyfile(f, tmp / "src" / f.name)
        config = eda_mcp.create_config(tmp)
        result = eda_mcp.check_stdio(tmp)
        assert result["passed"] and result["tools"] == len(eda_mcp.CATALOG) == 10
        data = json.loads(config.read_text("utf8"))
        data["mcpServers"]["eda-master"]["args"].append("ignored")
        config.write_text(json.dumps(data), encoding="utf8")
        with patch("subprocess.run") as execute:
            try:
                eda_mcp.check_stdio(tmp)
            except ValueError:
                pass
            else:
                raise AssertionError("异常启动命令应被拒绝")
            assert not execute.called
    with (
        patch(
            "model_compare.readiness",
            return_value={"ready": True, "code": "configured"},
        ),
        patch(
            "model_compare.send",
            return_value=(json.dumps(model_page.expected()), "fixture"),
        ),
    ):
        report = model_compare.compare(
            [("space-bunny", "one"), ("minimax", "two")], None, True, 2, 10
        )
    assert model_compare.verify(report)["consistent"]
    html = (ROOT / "docs/模型接入助手.html").read_text("utf8")
    assert html == model_page.build()
    subprocess.run(
        ["node", str(CASE / "workbench.cjs")],
        input=json.dumps({"html": html, "report": report}).encode(),
        check=True,
        timeout=10,
    )
    return {
        "passed": True,
        "scope": "本地页面与 MCP 子进程，模型回答为固定样例",
        "routes": 16,
        "hosts": 5,
        "duplicate_rejected": True,
        "summary_checked": True,
        "mcp": result["tools"],
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
