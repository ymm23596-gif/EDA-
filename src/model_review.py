"""在本机核对设计数据。外发问题仅从白名单整数和固定指令构建。"""

import json

from model_tools import decode, run_tool


def review(kind, text):
    if kind == "bom":
        result = run_tool("bom", {"csv": text})
        metrics = {"独立位号数": result["count"]}
        scope = "本地已核对 BOM 的位号和数量。没有核对选型、实物或装配状态。"
    elif kind == "pins":
        result = run_tool("pins", decode(text))
        metrics = {
            "原理图独有端点数": result["schematic_only"],
            "PCB 独有端点数": result["pcb_only"],
            "同端点异网数": result["net_mismatch"],
        }
        scope = "本地已比对两份逐脚网表。未执行 ERC、DRC 或实物测试。"
    else:
        raise ValueError("仅接受 bom 或 pins")
    if not all(type(v) is int and v >= 0 for v in metrics.values()):
        raise ValueError("只允许发送非负整数统计")
    prompt = (
        scope
        + "\n"
        + json.dumps(metrics, ensure_ascii=False)
        + "\n只根据上述计数用中文解释问题，列出本地复核的优先顺序和仍未知的风险。不要猜测位号、连接或器件参数，不要求上传任何资料，不要声称通过工程检查。"
    )
    return {"kind": kind, "metrics": metrics, "prompt": prompt}
