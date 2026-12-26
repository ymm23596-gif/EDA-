"""首板联合诊断。只分析已采集资料，不执行改板或上电。"""

import interactions as qa
import argparse
import json
import sys
from pathlib import Path

from m02 import ROOT, read_json
from m10 import digest, file_digest
from m11 import STATE, save_state
from m12_archive import replace_json
from m13_runtime import LOCAL, writer
from m17_sources import file_for, measurement, photo, project, require, safety, text

CASE = ROOT / "tests/case-17-m17-diagnosis"
TREES = {
    "点不亮": ["电源序列", "短路", "焊接"],
    "死机": ["时钟", "复位", "电源纹波", "看门狗"],
    "通信乱码": ["电平匹配", "终端", "波特率", "干扰"],
    "纹波爆表": ["环路", "去耦", "布局"],
}
ACTIONS = {
    "漏件": (
        "对照应装 BOM、装配记录和局部照片，确认非 DNP",
        "纠正装配清单并复核同批板",
    ),
    "虚焊": ("核对焊点显微记录及独立连通性报告", "修正焊接工艺并复核相邻焊点"),
    "设计硬伤": (
        "对照路径限值与同工况单变量改版记录，检查回流连续性",
        "按项目约束缩短关键路径、减少换层并复核参考面",
    ),
    "引脚配置错误": (
        "对照 M11 契约、M16 复用表与运行时寄存器回读",
        "纠正引脚映射并重新生成 BSP、复核固件版本",
    ),
}
SAFE = "上电与测量须遵守 S7。市电或高压板须执行专项安全程序。本工具仅复核已有资料。"


def ask(items):
    return {
        "complete": False,
        "missing": items,
        "question": "缺少或需补核 " + "、".join(items) + "。如何补齐？",
        "options": [
            "A ⭐ 一次补齐同一板号、同一版本的资料，避免误判",
            "B 补充其它角度板照或原始采集文件",
            "C 暂停诊断，保留现有资料",
            "D 其它____", qa.OPTION,
        ],
        "root_tags": [],
        "safety": SAFE,
    }


def analyze(state, case, base, kind):
    require(kind == case["data_kind"] and kind in ("fixture", "project"), "来源不符")
    require(all(isinstance(case.get(k),str) and case[k].strip() for k in ("sample","site","version")), "板号、测点和版本不能为空")
    gate = safety(state, case, kind)
    require(state["rigor_level"] in ("L1", "L2", "L3"), "级别不明")
    light = state["rigor_level"] == "L1"
    symptom = case["symptom"]
    require(symptom in TREES, "症状分类不支持")
    needed = ["engineering", "photo"] + ([] if light else ["wave"])
    missing = []
    data = {}
    labels = {
        "engineering": "同版工程与走线记录",
        "wave": "同测点波形或读数及工况",
        "photo": "清晰板照与标注",
    }
    for k in needed:
        try:
            item = case[k]
            require(
                item["sample"] == case["sample"] and item["version"] == case["version"],
                "板号或版本不符",
            )
            if k == "engineering":
                data[k] = project(state, case, base, kind)
            elif k == "wave":
                require(item["site"] == case["site"], "测点不符")
                data[k] = measurement(item, base)
            else:
                require(item["ref"] == case["site"].rsplit(".", 1)[0], "照片位号不符")
                data[k] = photo(item, base, kind)
        except (
            KeyError,
            TypeError,
            ValueError,
            OSError,
            IndexError,
            OverflowError,
        ) as e:
            missing.append(
                labels[k]
                + "（"
                + (str(e) if isinstance(e, ValueError) else "资料无效或不完整")
                + "）"
            )
    if missing:
        return ask(missing)
    photo_data = data["photo"]
    eng = data["engineering"]
    require(photo_data["burn"] == "正常", "存在烧痕或状态不明，暂停并返回 S7 重新评估")
    wave = data.get("wave")
    abnormal = wave is not None and not wave["inside"]
    pins = case.get("pin_check")
    if pins:
        require(
            pins["site"] == case["site"]
            and text(pins["basis"])
            and text(pins["expected"])
            and text(pins["actual"]),
            "引脚回读不完整",
        )
        data["pin_check"] = pins
    support = {
        "漏件": photo_data["presence"] == "异常"
        and case.get("must_fit") is True
        and text(case.get("bom_ref")),
        "虚焊": photo_data["solder"] == "异常" and photo_data["presence"] == "正常",
        "设计硬伤": bool(eng["risks"]),
        "引脚配置错误": bool(pins and pins["expected"] != pins["actual"]),
    }
    facts = {
        "漏件": f"装配存在性 {photo_data['presence']}，应装依据 {case.get('bom_ref', '待核')}",
        "虚焊": "焊点外观 " + photo_data["solder"] + "，照片不能单独证明接触质量",
        "设计硬伤": "；".join(eng["risks"])
        or "所查路径未发现明确越限，未排除其他设计问题",
        "引脚配置错误": f"{pins['basis']} 期望 {pins['expected']}，读回 {pins['actual']}"
        if pins
        else "缺少运行时引脚回读",
    }
    suspects = [k for k, v in support.items() if v]
    confirm = case.get("verification")
    root = None
    if confirm:
        label = confirm["cause"]
        require(
            label in ACTIONS
            and all(confirm[k] == case[k] for k in ("sample", "version", "site")),
            "复验记录错配",
        )
        require(
            all(text(confirm[k]) for k in ("change", "record", "reviewer")),
            "缺少对照复验记录",
        )
        if kind == "project":
            file_for(confirm, base)
        data["verification"] = confirm
        restored = (
            confirm["symptom_resolved"] is True and confirm["single_change"] is True
        )
        if not light:
            follow = measurement(confirm["after"], base)
            require(
                all(
                    wave[k] == follow[k]
                    for k in (
                        "sample",
                        "version",
                        "site",
                        "condition",
                        "metric",
                        "expected",
                        "unit",
                        "instrument",
                        "basis",
                    )
                )
                and wave.get("threshold") == follow.get("threshold"),
                "复验条件变化",
            )
            data["after"] = follow
            restored = restored and abnormal and follow["inside"]
        if (
            restored
            and support[label]
            and confirm["alternatives_excluded"] is True
            and photo_data["orientation"] == "正常"
            and len(suspects) == 1
        ):
            root = label
    compare = "L1 未采用波形，电气读数未验证"
    if wave:
        compare = (
            f"{wave['expected']} {wave['unit']}，记录 {wave['actual']} {wave['unit']}，"
            + ("范围内" if wave["inside"] else "越限")
        )
    hypotheses = []
    for label, (action, remedy) in ACTIONS.items():
        rank = "高" if label == root else "中" if support[label] else "证据不足"
        if root and label != root:
            rank = "低"
        hypotheses.append(
            {
                "cause": label,
                "likelihood": rank,
                "basis": facts[label],
                "action": action,
                "comparison": compare,
                "site": case["site"],
                "remedy": remedy,
            }
        )
    checks = ["电源", "时钟", "焊接"] if light else TREES[symptom]
    regression = [
        "复核同板号、同版本与 S7 记录",
        "按相同工况对照原始症状和测点",
        "复核焊接、器件方向和受影响接口",
        "记录结论、证据出处和剩余风险",
    ]
    if root == "设计硬伤":
        regression += [
            "入口 D 确认变更范围，锁定板框、孔位和接口",
            "重新核对原理图、PCB、BOM 与固件契约",
            "重跑 ERC/DRC 至零错误，复核 DFM 与同工况实测",
        ]
    result = {
        "data_kind": kind,
        "complete": bool(root),
        "input_id": digest(case),
        "sample": case["sample"],
        "version": case["version"],
        "symptom": symptom,
        "tree": checks,
        "site": case["site"],
        "net": case["net"],
        "safety": SAFE + (" 已记录异常停机，仅可离线排查，不得据此重新上电。" if gate.get("offline_only") else ""),
        "gate": gate["record"],
        "evidence": data,
        "hypotheses": hypotheses,
        "suspects": suspects,
        "root_tags": [root] if root else [],
        "confidence": ("中" if light else "高") if root else "低",
        "regression": regression,
    }
    if not root:
        result.update(
            question="现有证据尚不能定位根因，如何继续？",
            options=[
                "A ⭐ 补同工况单变量对照记录，区分并发原因",
                "B 补局部照片和读数",
                "C 暂停，保留候选",
                "D 其它____", qa.OPTION,
            ],
        )
    else:
        result["countermeasure"] = ACTIONS[root][1]
        result["handoff"] = {
            "blacklist": f"首板 {symptom} · {case['net']} · {root}，前置核查 {ACTIONS[root][0]}",
            "knowledge": f"{case['sample']} / {case['version']} / {case['site']} · {root} · {confirm['change']} · 复验 {confirm['record']}",
        }
    return result


def render(r):
    if "missing" in r:
        return r["question"] + "\n" + "\n".join(r["options"]) + "\n"
    e = r["evidence"]
    eng = e["engineering"]
    p = e["photo"]
    pads = "、".join(f"{site} ({x}, {y})" for site, (x, y) in eng["pads"].items())
    vias = "、".join(f"({x}, {y})" for x, y in eng["vias"]) or "无"
    lines = [
        "# 故障诊断报告",
        "",
        r["safety"],
        "",
        (
            "合成案例，未进行实板测量。"
            if r["data_kind"] == "fixture"
            else "依据工程读回、采集记录和人工板照标注。"
        ),
        f"样机 {r['sample']} · {r['version']} · S7 {r['gate']}",
        f"症状 {r['symptom']}，检查顺序 " + " → ".join(r["tree"]),
        "",
        "## 证据链",
        "",
        f"- 工程 {r['net']} · 焊盘坐标 {pads} mm。走线 {eng['length_mm']} mm，层 {eng['layers']}，过孔坐标 {vias}，参考面 {eng['plane']}。依据 {eng['basis']}。几何检查不能证明寄生参数或因果关系。",
        f"- 板照标注 {p['ref']}，焊接 {p['solder']}，方向 {p['orientation']}，烧痕 {p['burn']}，复核 {p['reviewer']}。",
    ]
    if "wave" in e:
        w = e["wave"]
        lines.append(
            f"- {w['instrument']} · {w['condition']} · {w.get('file', w.get('record'))} · 期望依据 {w['basis']}。"
        )
    else:
        lines.append("- L1 仅用工程与实物两源，波形未核验。")
    if "verification" in e:
        v = e["verification"]
        lines.append(
            f"- 对照记录 {v['record']}，变更 {v['change']}，复核 {v['reviewer']}。"
        )
    if "after" in e:
        lines.append(
            f"- 复验 {e['after']['actual']} {e['after']['unit']}，"
            + ("已回到期望范围。" if e["after"]["inside"] else "仍然越限。")
        )
    lines += ["", "## 根因排查", "", "可能性为证据支持程度，未做统计概率校准。", ""]
    for h in r["hypotheses"]:
        lines.extend(
            [
                f"### {h['cause']} · {h['likelihood']}",
                h["basis"],
                "",
                f"核查 {h['site']}，{h['action']}。节点期望与对照 {h['comparison']}。",
                "",
            ]
        )
    lines += [
        "## 结论",
        "",
        ("、".join(r["root_tags"]) or "未定位") + "，置信度" + r["confidence"] + "。",
        r.get("countermeasure", r.get("question")),
        *r.get("options", []),
        "",
        "## 回归清单",
        "",
        *["- [ ] " + v for v in r["regression"]],
    ]
    return "\n".join(lines) + "\n"


def eco(r):
    return (
        "\n".join(
            [
                "# ECO 变更申请 · 入口 D",
                "",
                f"基线 {r['sample']} / {r['version']} / {r['input_id']}",
                "状态为待选择，未修改工程。",
                f"范围 {r['net']} · {r['site']}，" + r["countermeasure"],
                "依据 " + "、".join(r["evidence"]["engineering"]["risks"]),
                "影响范围包括同网器件、回流路径、布局布线和相关时序。",
                "A ⭐ 原图定点优化，减少无关变动",
                "B 同工程保留原版并建立新版本",
                "C 暂缓变更",
                "D 其它____", qa.OPTION,
                "",
                "## 回归结果 · 待执行",
                *["- [ ] " + v for v in r["regression"]],
            ]
        )
        + "\n"
    )


def example_state():
    p = ROOT / "tests/case-14-m14-authoring"
    state = read_json(p / "upstream.json")
    state["routing"] = read_json(p / "实际输出/wires/output.json")
    state["finishing"] = read_json(p / "实际输出/build/output.json")["finishing"]
    state["module_results"] = {"S7": read_json(CASE / "gate.json")}
    return state


def emit(r, folder):
    folder.mkdir(parents=True, exist_ok=True)
    outputs = {"Report.md": render(r)}
    if r["root_tags"] == ["设计硬伤"]:
        outputs["ECO.md"] = eco(r)
    for name, body in outputs.items():
        (folder / name).write_text(body, encoding="utf8", newline="\n")
    replace_json(folder / "Diagnosis.json", r)
    return {k: r[k] for k in ("complete", "root_tags")} | {
        "folder": folder.relative_to(ROOT).as_posix(),
        "files": {
            name: file_digest(folder / name) for name in [*outputs, "Diagnosis.json"]
        },
    }


def archive_record(state, manifest):
    rec = state["module_results"]["M17"]
    folder = (ROOT / rec["folder"]).resolve()
    require(
        folder.is_relative_to((ROOT / ".eda-master/local/m17").resolve())
        and rec["complete"] is True,
        "诊断未完成",
    )
    for name, sha in rec["files"].items():
        path = (folder / name).resolve()
        require(path.parent == folder and file_digest(path) == sha, "诊断文件已变化")
    case = read_json(file_for(rec["input"], ROOT / "projects"))
    current = analyze(state, case, ROOT / "projects", "project")
    require(
        current["complete"]
        and current["version"] == manifest["version"]
        and current == read_json(folder / "Diagnosis.json"),
        "工程、证据或诊断版本已变化",
    )
    return current


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("record", type=Path, nargs="?")
    p.add_argument("--example", action="store_true")
    args = p.parse_args()
    require(bool(args.record) != args.example, "选择工程记录或 --example")
    if args.example:
        state = example_state()
        case = read_json(CASE / "case.json")
        result = analyze(state, case, CASE, "fixture")
        out = CASE / "实际输出"
        replace_json(out / "state.json", {"module_results": {"M17": emit(result, out)}})
    else:
        base = ROOT / "projects"
        src = args.record.resolve()
        require(src.is_relative_to(base.resolve()), "资料须位于 projects 内")
        state = read_json(STATE)
        case = read_json(src)
        safety(state, case, "project")
        if (state.get("release") or {}).get("status") == "已导出":
            from m12 import released

            manifest = released(state, False)
            require(case["version"] == manifest["version"], "与 M11 样机基线不符")
        result = analyze(state, case, base, "project")
        folder = ROOT / ".eda-master/local/m17" / digest(result)
        rec = emit(result, folder)
        rec["input"] = {
            "file": src.relative_to(base.resolve()).as_posix(),
            "sha256": file_digest(src),
        }
        updated = dict(
            state,
            module_results={**state.get("module_results",{}), "M17": rec},
            triggered_modules=sorted(set(state.get("triggered_modules", [])) | {"M17"}),
        )
        if state.get("closeout"):
            updated["prior_closeout"]=updated.pop("closeout")
            updated.pop("final_commit_ref",None)
            updated.update(stage="reopened",active_module="M17")
        save_state(state, updated)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k in ("complete", "question", "options", "root_tags", "confidence")
            },
            ensure_ascii=False,
        )
    )
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    LOCAL.mkdir(parents=True, exist_ok=True)
    try:
        with writer(LOCAL):
            sys.exit(main())
    except (ValueError, TypeError, KeyError, OSError, IndexError) as exc:
        print("M17 暂停", exc, file=sys.stderr)
        sys.exit(2)
