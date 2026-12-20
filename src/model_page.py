"""从公开模块生成自包含的离线接入页，不读取本机设置或工程。"""

import json
import re

from model_bench import challenge, expected
from model_tools import MODULES, ROOT, VERSION, module_text


def build():
    modules = {}
    for code in MODULES:
        s = module_text(code)
        title = re.search(r"【[^·\n]*·\s*([^】（\n]+)", s)
        modules[code] = {
            "title": title[1].strip() if title else "主控与工作流程",
            "body": s,
        }
    data = json.dumps(
        {"modules": modules, "sample": challenge(), "expected": expected()},
        ensure_ascii=False,
    ).replace("<", r"\u003c")
    return (
        (ROOT / "src/model_page.html")
        .read_text(encoding="utf8")
        .replace("{{VERSION}}", VERSION)
        .replace("{{DATA}}", data)
    )


if __name__ == "__main__":
    (ROOT / "docs/模型接入助手.html").write_text(build(), encoding="utf8", newline="\n")
