"""启动真实子进程，标准输入输出交换 MCP 消息，不需要模型账号。"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import eda_mcp
import model_page


def run():
    reqs = [
        ("tools/list", {}),
        (
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        ),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        ("ping", {}),
        ("tools/call", {"name": "eda_module", "arguments": {"code": "M04"}}),
        ("tools/call", {"name": "eda_bom", "arguments": {"csv": "位号,数量\nR1,1"}}),
        ("tools/call", {"name": "eda_styles"}),
        ("tools/call", {"name": "eda_module", "arguments": {"code": "../.env"}}),
        ("tools/call", {"name": "shell", "arguments": {"command": "write"}}),
        ("tools/call", {"name": "eda_sample"}),
        (
            "tools/call",
            {"name": "eda_grade", "arguments": {"answer": model_page.expected()}},
        ),
        (
            "tools/call",
            {
                "name": "eda_wiring",
                "arguments": {
                    "parts": [{"ref": "R1", "nets": {"1": "GND", "2": "VCC"}}],
                    "choice": "随便",
                    "rules": {},
                },
            },
        ),
        (
            "tools/call",
            {
                "name": "eda_pins",
                "arguments": {
                    "schematic": {"R1": {"1": "A"}},
                    "pcb": {"R1": {"1": "B"}},
                },
            },
        ),
        (
            "tools/call",
            {
                "name": "eda_impedance",
                "arguments": {
                    "model": "microstrip",
                    "dk": 4.2,
                    "width": 0.2,
                    "copper": 0.035,
                    "height": 0.15,
                    "mask": 3,
                },
            },
        ),
    ]
    job=json.loads((ROOT/"tests/case-72-m26-coverage/input.json").read_text("utf8"))
    reqs.append(("tools/call",{"name":"eda_engineering","arguments":job}))
    reqs.append(("tools/call",{"name":"eda_engineering","arguments":{"revision":"bad","checks":{"M00":{}}}}))
    bench=json.loads((ROOT/"tests/case-95-workbench/input.json").read_text("utf8"))
    reqs.append(("tools/call",{"name":"eda_workbench","arguments":bench}))
    reqs.append(("tools/call",{"name":"eda_workbench","arguments":dict(bench,tools=["M00"])}))
    full=json.loads((ROOT/"tests/case-100-catalog/input.json").read_text("utf8"))
    reqs.append(("tools/call",{"name":"eda_workbench","arguments":full}))
    upgraded=json.loads((ROOT/"tests/case-106-bench-review/input.json").read_text("utf8"))
    reqs.append(("tools/call",{"name":"eda_workbench","arguments":upgraded}))
    century=json.loads((ROOT/"tests/case-110-century/input.json").read_text("utf8"))
    reqs.append(("tools/call",{"name":"eda_workbench","arguments":century}))
    pair=ROOT/"tests/case-114-bench-compare"
    job=json.loads((pair/"input.json").read_text("utf8"))
    prior=json.loads((pair/"baseline.json").read_text("utf8"))
    for baseline in (prior,"baseline.json"):
        reqs.append(("tools/call",{"name":"eda_workbench","arguments":dict(job,baseline=baseline,view="summary")}))
    reqs.append(("tools/call",{"name":"eda_workbench","arguments":dict(job,baseline=prior,view="changes")}))
    limits=json.loads((ROOT/"tests/case-119-engineering-limits/input.json").read_text("utf8"))
    reqs.append(("tools/call",{"name":"eda_engineering","arguments":limits}))
    lines = (
        "\n".join(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": name,
                    "params": params,
                    **({} if i == 2 else {"id": i}),
                }
            )
            for i, (name, params) in enumerate(reqs)
        )
        + "\n"
    )
    with TemporaryDirectory(dir=CASE) as td:
        tmp = Path(td)
        (tmp / "src").mkdir()
        for f in (ROOT / "src").glob("*.py"):
            shutil.copyfile(f, tmp / "src" / f.name)
        (tmp / "modules").mkdir()
        shutil.copyfile(ROOT / "modules/M04.md", tmp / "modules/M04.md")
        config = eda_mcp.create_config(tmp)
        row = json.loads(config.read_text("utf8"))["mcpServers"]["eda-master"]

        def start(env):
            return subprocess.run(
                [row["command"], *row["args"]],
                input=lines,
                check=False,
                cwd=tmp,
                env=dict(os.environ, **env, PYTHONPATH=""),
                capture_output=True,
                text=True,
                encoding="utf8",
                timeout=25,
            )

        assert start({eda_mcp.KEY: "wrong"}).returncode != 0
        proc = start(row["env"])
        assert not proc.returncode, proc.stderr
        assert row["env"][eda_mcp.KEY] not in proc.stdout + proc.stderr
        rows = {m["id"]: m for m in map(json.loads, proc.stdout.splitlines())}
        assert len(rows) == len(reqs) - 1 and 2 not in rows and "error" in rows[0]
        assert rows[1]["result"]["protocolVersion"] == "2025-06-18"
        assert all(m["annotations"]["readOnlyHint"] for m in rows[3]["result"]["tools"])
        assert len(rows[3]["result"]["tools"]) == 10 and rows[4]["result"] == {}

        def content(i):
            return rows[i]["result"]["content"][0]["text"]

        assert "传统画法" in content(5) and json.loads(content(6))["count"] == 1
        assert "成品可能不理想" in content(7)
        assert all(rows[i]["result"]["isError"] for i in (8, 9))
        assert (
            content(10) == model_page.challenge() and json.loads(content(11))["passed"]
        )
        assert json.loads(content(15))["results"]["M26"]["values"]["covered_pct"] == 100
        assert rows[16]["result"]["isError"] and rows[18]["result"]["isError"]
        assert json.loads(content(17))["results"]["T02"]["max_kits"] == 3
        assert json.loads(content(19))["results"]["G17"]["span"]["rows"][0][2] == -1
        assert json.loads(content(19))["results"]["T16"]["ratios"]["rows"][2][1] == 10
        assert json.loads(content(20))["results"]["G06"]["buffer"]["rows"][0][-2] == 41206
        assert json.loads(content(20))["results"]["T14"]["extract"]["rows"][0][-1] == -3
        assert json.loads(content(21))["results"]["G24"]["conflicts"]["rows"][0][-1] == "共享擦除块"
        assert json.loads(content(21))["results"]["T20"]["skew"]["rows"][1][-1] == "时差超限"
        assert json.loads(content(22)) == json.loads((pair/"实际输出/结果.json").read_text("utf8"))
        assert rows[23]["result"]["isError"]
        assert json.loads(content(24))["row_changes"]["counts"]["changed"] == 34
        assert json.loads(content(25))["results"]["M26"]["values"]["covered_pct"] == 80
        assert json.loads(content(12))["style"] == "传统画法"
        assert (
            json.loads(content(13))["net_mismatch"] == 1
            and json.loads(content(14))["ohm"] > 0
        )
    html = model_page.build()
    assert html == (ROOT / "docs/模型接入助手.html").read_text("utf8")
    subprocess.run(
        ["node", str(CASE / "page.cjs")], input=html.encode(), check=True, timeout=10
    )
    return {
        "passed": True,
        "scope": "本地标准输入输出与离线网页，未连接外部宿主",
        "tools": 10,
        "unauthorized_rejected": True,
        "modules": len(eda_mcp.MODULES),
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
