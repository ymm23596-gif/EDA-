"""原生检查结果的离线浏览器。只接收已提取的事实，不含 CLI 调用或文档源。"""

import json
from pathlib import Path

from native_checks import require
from review_copy import workspace, plain


def prepare(root, output):
    """报告目录不得覆盖已有输出，也不得写入输入工程目录。"""
    local = workspace(root)
    out = Path(output)
    if not out.is_absolute():
        out = root / out
    require(
        out.parent == local and out.name not in ("", ".", "..") and ":" not in out.name,
        "请指定 .local 直属的新目录，例如 .local/review01",
    )
    out.mkdir()
    plain(out)
    return out


def payload(title, summary, board, delta=None):
    routes = {
        k: {key: r[key] for key in ("lines", "vias", "arcs")} for k, r in board["routes"].items()
    }
    return {
        "schema": "eda-review/1",
        "title": title,
        "summary": summary,
        "delta": delta,
        "routes": routes,
        **{
            k: board[k]
            for k in (
                "anchors",
                "holes",
                "pins",
                "stack",
                "issues",
                "thickness_mm",
                "planes",
                "pad_rows",
            )
        },
        "values": {ref: value[-1] for ref, value in board["models"].items()},
    }


def render(data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # 网名、位号和值都是输入数据。避免结束 script 标签或产生 HTML 元素。
    raw = raw.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = Path(__file__).with_name("review.html").read_text("utf8")
    require(template.count("__REVIEW_DATA__") == 1, "检查页面模板标记缺失")
    return template.replace("__REVIEW_DATA__", raw)


def save(out, index, data):
    stem = f"Board-{index:02d}"
    with (out / (stem + ".json")).open("x", encoding="utf8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
    with (out / (stem + ".html")).open("x", encoding="utf8", newline="\n") as f:
        f.write(render(data))
