"""专业版读回核对。只接受此评审板的四层模板，禁止按可选信号层数量推算实际层数。"""

import json
from math import isclose
from stm32.persist import repair

MIL = 0.0254
TARGET = {1: 1.379, 361: 7.087, 15: 0.689, 362: 43.885, 16: 0.689, 363: 7.087, 2: 1.378}


def verify(stack):
    layers = stack["layers"]
    used = [l["layerId"] for l in layers if l["kind"] == "copper"]
    if used != [1, 15, 16, 2]:
        raise ValueError("实际铜层与目标不一致")
    sequence = [l["layerId"] for l in layers if l["layerId"] in TARGET]
    if sequence != list(TARGET) or any(
        not isclose(l["thickness"], TARGET[l["layerId"]], abs_tol=0.002)
        for l in layers
        if l["layerId"] in TARGET
    ):
        raise ValueError("介质或铜厚不一致，请核对重开后的物理叠层")
    mm = sum(l["thickness"] for l in layers) * MIL
    if not isclose(mm, 1.6, abs_tol=0.001):
        raise ValueError("含阻焊总厚度不一致")
    return round(mm, 4)


def reconcile(original, readback, uuid):
    """对专业版 4.1.148 仅启用内层、仍存两层物理参数的独立副本生成补丁。调用方负责关闭、备份、比较、经 CLI 保存及重开复检。"""

    def parse(row):
        return tuple(map(json.loads, row.rstrip("|").split("||", 1)))

    def check(text):
        docs = [
            v["uuid"]
            for h, v in (parse(s) for s in text.splitlines() if s.strip())
            if h["type"] == "DOCHEAD" and v["docType"] == "PCB"
        ]
        if not uuid or docs != [uuid]:
            raise ValueError("PCB 标识不一致")

    check(original)
    check(readback)
    desired = []
    active = []
    for row in readback.splitlines():
        h, v = parse(row)
        if h["type"] == "LAYER" and v["layerType"] == "SIGNAL" and v["use"]:
            active.append(v["layerId"])
        if h["type"] == "LAYER_PHYS":
            k = json.loads(h["id"])[1]
            if k in TARGET:
                v["thickness"] = TARGET[k]
                if k in (361, 363):
                    v["material"] = "PP"
                if k == 362:
                    v["material"] = "FR4"
        desired.append(
            "||".join(
                json.dumps(q, ensure_ascii=False, separators=(",", ":")) for q in (h, v)
            )
        )
    if sorted(active) != [15, 16]:
        raise ValueError("内层启用状态异常")
    result = repair(original, "|\n".join(desired))
    out = []
    in_pcb = False
    for row in result.splitlines(keepends=True):
        if row.startswith('{"type":"DOCHEAD"'):
            in_pcb = parse(row.strip())[1]["docType"] == "PCB"
        if in_pcb and row.startswith('{"type":"D3_ATTRIBUTE"'):
            row = row.replace('"boardColor":"blue"', '"boardColor":"green"')
        if (
            in_pcb
            and row.startswith('{"type":"LAYER_PHYS"')
            and json.loads(parse(row.strip())[0]["id"])[1] == 361
        ):
            row = row.replace('"material":"FR4"', '"material":"PP"')
        out.append(row)
    return "".join(out)
