"""M12 收尾、分级复盘、归档和参赛检查。"""

import argparse
import controller
import json
import re
import subprocess
import sys
from pathlib import Path

from m02 import ROOT, read_json
from m10 import digest, eligible
from m11 import STATE, TOPIC, fixture, lineage, live, save_state, verify
from m11_git import check_origin, git
from m12_archive import archive
from m12_review import decision, report, table

CASE = ROOT / "tests/case-12-m12-closeout"
SAMPLE = ROOT / "tests/case-11-m11-release/实际输出/v0.1-8b22e83f45b7/Manifest.json"


def inventory(root):
    modules = [*controller.MODULES, *controller.PACKS]
    result = {}
    for name in modules:
        p = root / "modules" / (name + ".md")
        content = p.read_text(encoding="utf8") if p.exists() else ""
        if "◆完成判据" not in content and not (name.startswith("S") and "◆触发" in content):
            result[name] = "待正文，收到后核对接口、门禁和异常路径"
        elif (
            not (entry := root / "src" / (name.lower() + ".py")).is_file()
            or not entry.read_text(encoding="utf8").strip()
        ):
            result[name] = "已收正文，核对实现入口"
        else:
            result[name] = "已有入口，需按实际工程复核"
    return result


def video_links(readme):
    section = re.search(r"(?ms)^## 演示视频[ \t]*\n(.*?)(?=^## |\Z)", readme)
    if not section:
        return []
    pattern = r"(?:\[(?:演示视频|观看演示|视频链接)\]\(|^(?:演示视频链接|视频链接)[：:]\s*)(https?://[^\s)\]<>]+)"
    return re.findall(pattern, section[1], re.M)


def public_repo(repo):
    """匿名核对 GitHub 所有者和仓库名。超时或限流表示尚未验证。"""
    try:
        response = subprocess.run(
            [
                "curl",
                "-q",
                "--silent",
                "--fail",
                "--max-time",
                "12",
                "https://api.github.com/repos/" + repo,
            ],
            capture_output=True,
            check=True,
            timeout=15,
        )
        data = controller.loads(response.stdout)
        return (
            data["full_name"].casefold() == repo.casefold()
            and data["private"] is False
            and data["visibility"] == "public"
        )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return None


def remote_matches(root, url):
    check_origin(url)
    try:
        result = subprocess.run(
            [
                "git",
                "ls-remote",
                "--exit-code",
                git("remote", "get-url", "--push", "origin"),
                "refs/heads/main",
            ],
            cwd=root,
            capture_output=True,
            check=True,
            timeout=25,
            encoding="utf8",
        )
        return result.stdout.split() == [git("rev-parse", "HEAD"), "refs/heads/main"]
    except (OSError, subprocess.SubprocessError):
        return None


def case_materials(folder):
    files = ("输入说明.md", "预期结果.md", "run.py", "实际输出/结果.json")
    if not all((folder / f).is_file() and (folder / f).stat().st_size for f in files):
        return False
    try:
        report = read_json(folder / files[-1])
    except (OSError, ValueError):
        return False
    return isinstance(report, dict) and bool(report)


def audit(root, online=False):
    readme_file = root / "README.md"
    readme = readme_file.read_text(encoding="utf8") if readme_file.is_file() else ""
    cases = [p.name for p in sorted((root / "tests").glob("case-*")) if case_materials(p)]
    links = video_links(readme)
    modules = inventory(root)
    folders = sorted(p.name for p in (root / "tests").glob("case-*") if p.is_dir())
    history = git("log", "--reverse", "--format=%h %cs %s").splitlines()
    commits = {}
    for line in history:
        match = re.match(r"([a-f0-9]+) (\S+) (M\d\d|S\d{1,2})·", line)
        if match:
            commits.setdefault(match[3], []).append(match[1] + " " + match[2])
    regression = controller.regression_status(root)
    import component_index
    try:
        plan=component_index.plan(root)
        mapping={"parts":len(plan["parts"]),"unmapped":sorted(set(folders)-set(plan["cases"]))}
    except (OSError,ValueError) as exc:
        mapping={"parts":0,"issue":str(exc)}
    checks = {
        "100 项与案例联查":mapping["parts"]==100 and not mapping["unmapped"],
        "同版全量回归": regression["passed"],
        "主控双入口": controller.master_ok(root),
        "主控与各模块案例覆盖": not controller.coverage(cases),
        "README 与完整话题": TOPIC in readme,
        "目标验收表": (root / "docs/验收表.md").is_file(),
        "三例以上": len(cases) >= 3,
        "拍摄脚本": (root / "docs/视频脚本.md").is_file(),
        "演示视频链接": bool(links),
        "逐模块提交": {"M00", *modules} <= commits.keys(),
        "模块正文与程序入口": all(v.startswith("已有入口") for v in modules.values()),
        "案例材料完整": bool(cases) and cases == folders,
        "仓库匿名访问": None,
        "远端与本地一致": None,
    }
    if online:
        url = read_json(root / ".eda-master/state.json")["repo_url"]
        if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", url):
            raise ValueError("仓库地址无效")
        checks["仓库匿名访问"] = public_repo(url.removeprefix("https://github.com/"))
        checks["远端与本地一致"] = remote_matches(root, url)
    return {
        "checks": checks,
        "regression": regression,
        "cases": cases,
        "component_scope":mapping,
        "coverage_gaps": controller.coverage(cases),
        "commits": commits,
        "video": links,
        "competition_ready": all(checks.values()),
        "modules": modules,
        "incomplete_cases": sorted(set(folders) - set(cases)),
    }


def inspection(data):
    lines = [
        "# 全盘自检与升级建议单",
        "按模块和专项包逐项检查正文、入口及待验证内容。",
        table(["模块", "建议"], data["modules"].items()),
        table(
            ["检查项", "状态"],
            [
                (k, {True: "通过", False: "待补", None: "未验证"}[v])
                for k, v in data["checks"].items()
            ],
        ),
        "全量回归 · " + data["regression"]["reason"],
        "案例缺失或重复 " + "、".join(data["coverage_gaps"]) if data.get("coverage_gaps") else "",
        "案例材料缺项为 " + "、".join(data["incomplete_cases"])
        if data.get("incomplete_cases")
        else "",
        "主控纪律需对照任务日志检查模块切换、提示和确认。CLI 断连时保留人工接力记录，重连后核对工程快照。状态看板需与未决风险和发布指纹对照。Git 记录应逐项核对远端提交与标签，视频须由本人录制并回填链接。建议逐项确认后再更新规则。",
    ]
    return "\n\n".join(filter(None, lines)) + "\n"


def released(state, example):
    review = state["drc_review"]
    if not eligible(review):
        raise ValueError("等待同版 M09 清零确认")
    if example:
        path = SAMPLE
    else:
        receipt = state["release"]
        if receipt["status"] == "未选任何产物" and not receipt["files"]:
            if receipt.get("design_digest") != lineage(state):
                raise ValueError("请按当前版本重新确认空选")
            return {
                "version": state["finishing"]["revision"],
                "data_kind": "project",
                "files": [],
            }
        if receipt["status"] != "已导出":
            raise ValueError("等待 M11 发布")
        from m11 import check_receipt
        manifest = check_receipt(ROOT, receipt, state)
    if example:
        manifest = read_json(path)
        verify(path.parent, manifest, state)
    else:
        if (
            git("rev-parse", "--short", "refs/tags/" + manifest["tag"]+"^{commit}")
            != receipt["baseline_commit"] or state.get("project_baseline_commit")!=receipt["baseline_commit"]
        ):
            raise ValueError("M11 发布基线不一致")
    return manifest


def finalize(state):
    from repo_guard import before_commit
    check_origin(state["repo_url"])
    if git("branch", "--show-current") != "main":
        raise ValueError("请核对主分支")
    summary = state["closeout"]
    paths = [".eda-master/state.json", summary["report"], summary["evaluation"]]
    if "inspection" in summary:
        paths.append(summary["inspection"])
    identity = ["-c", "user.name=Codex", "-c", "user.email=codex@localhost.invalid"]
    git("add", "--", *paths)
    if git("diff", "--cached", "--name-only", "--", *paths):
        before_commit(ROOT, paths)
        git(
            *identity,
            "commit",
            "--only",
            "-m",
            "M12·收尾复盘·归档工程记录",
            "--",
            *paths,
        )
    if not summary.get("baseline_commit"):
        baseline = git("rev-parse", "--short", "HEAD")
        updated = dict(
            state,
            final_commit_ref=":/^M12·基线登记·" + baseline,
            stage="任务完结归档",
            closeout=dict(summary, baseline_commit=baseline),
        )
        save_state(state, updated)
        git("add", "--", paths[0])
        before_commit(ROOT, paths[:1])
        git(
            *identity,
            "commit",
            "--only",
            "-m",
            "M12·基线登记·" + baseline,
            "--",
            paths[0],
        )
    check_origin(state["repo_url"])
    git("push", "origin", "main")
    check_origin(state["repo_url"])
    if git("ls-remote", "--exit-code", "origin", "refs/heads/main").split()[0] != git(
        "rev-parse", "HEAD"
    ):
        raise ValueError("未核实远端收尾提交")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("record", nargs="?", type=Path)
    parser.add_argument("--example", action="store_true")
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--finalize", action="store_true")
    parser.add_argument("--session")
    parser.add_argument("--schematic-session")
    args = parser.parse_args()
    if args.audit:
        print(inspection(audit(ROOT, args.online)))
        return
    if args.example and args.finalize:
        parser.error("合成案例禁止发布")
    state = fixture() if args.example else read_json(STATE)
    if not eligible(state["drc_review"]):
        print("等待实际工程完成 M09 与 M11")
        return
    from s10 import guard as margin_guard
    margin = None if args.example else margin_guard(state)
    from s12 import release as variant_release
    variant = variant_release(state)
    from s13 import guard as check_transfer
    transfer = check_transfer(state)
    manifest = released(state, args.example)
    if args.finalize:
        if (not state.get("closeout") or state["closeout"]["design_digest"] != lineage(state)
                or state["closeout"].get("release_digest") != digest(state["release"])):
            raise ValueError("归档后工程已变化")
        live(state, args.session, args.schematic_session)
        finalize(state)
        import task_mode
        task_mode.switch("end")
        print(inspection(audit(ROOT, True)))
        return
    record = (
        read_json(args.record or CASE / "request.json")
        if args.record or args.example
        else {}
    )
    if not args.example:
        from postflight import process, summary_text
        post = process(state,record.get("postflight") or {},session=args.session,schematic_session=args.schematic_session)
        if post["status"]!="选择已记录":
            print(json.dumps(post,ensure_ascii=False,indent=2))
            return
        if not record:
            print(summary_text(post))
    action = decision(state["rigor_level"], record.get("choice"))
    if isinstance(action, str):
        print(action)
        return
    if not record:
        raise ValueError("请提供结论与未决风险记录")
    if (
        record["data_kind"] != manifest["data_kind"]
        or record["version"] != manifest["version"]
    ):
        raise ValueError("复盘输入与交付范围或版本不符")
    if margin:
        record["triggered"] = sorted(set(record.get("triggered", [])) | {"S10"})
        record.setdefault("matrix", {})["S10"] = {
            "scenario": "M09 后跨手册审查", "before": 0, "after": len(margin["checks"]),
            "unit": "本轮已核对约束行", "unmet": margin["findings"]}
    libraries = state.get("schematic", {}).get("handoff", {}).get("S11", {})
    if libraries:
        record["triggered"] = sorted(set(record.get("triggered", [])) | {"S11"})
        record.setdefault("matrix", {})["S11"] = {
            "scenario": "复杂器件建库与原生规则复核", "before": 0,
            "after": sum(len(lib["pins"]) for lib in libraries.values()),
            "unit": "三方核对脚数", "unmet": []}
    if variant:
        record["triggered"] = sorted(set(record.get("triggered", [])) | {"S12"})
        record.setdefault("matrix", {})["S12"] = {
            "scenario": variant["variant"]+" · "+variant["status"], "before": 0,
            "after": len(state["schematic"]["handoff"]["S12"]["pin_map"]),
            "unit": "对照引脚数", "unmet": ["实板验证另行核实"]}
    if transfer:
        record["triggered"] = sorted(set(record.get("triggered", [])) | {"S13"})
        record.setdefault("matrix", {})["S13"] = {
            "scenario": "跨板移植 · "+transfer["grade"], "before": 0,
            "after": len(state["schematic"]["handoff"]["S13"]["components"]),
            "unit": "移入器件数", "unmet": ["实板验证单独归档"]}
    if not args.example and post.get("simulate",{}).get("analysis")=="s14":
        sim=post["simulate"]
        record["triggered"]=sorted(set(record.get("triggered",[]))|{"S14"})
        record.setdefault("matrix",{})["S14"]={
            "scenario":"直流多工况 · "+sim["status"],"before":1,
            "after":len(sim["scenarios"]),"unit":"工况数",
            "unmet":sim["issues"]+sim["fault_observations"]+sim["incomplete"]}
    result = report(state, record, manifest)
    if transfer:
        result["report"] += f"\n## S13 子系统移植\n\n参考级。回归记录 {transfer['binding']}。\n"
    if variant:
        from s12 import report as variant_report
        key = variant["variant"]
        result["report"] += "\n"+variant_report({key:state["schematic"]["handoff"]["S12"]},{key:variant})
    if margin:
        result["report"] += f"\n## S10 安全裕量审查\n\n已复核 {len(margin['checks'])} 项，审查记录 {margin['digest']}。\n"
    if record.get("stable") or record.get("approve_upgrade") or state.get("s9"):
        from s9 import evaluation
        ga = evaluation(state)
        if ga:
            result["evolution"]["evaluation"]["S9"] = ga
            result["report"] += "\n## S9 多模型任务评测\n\n" + table(
                ["任务", "厂商", "GA", "模型", "状态", "切换合规率", "调用成功率", "ERC", "DRC", "人工干预", "估算 token"],
                [[r[k] if r[k] is not None else "无数据" for k in
                  ("id", "vendor", "agent", "model", "status", "compliance", "success_rate",
                   "erc_rounds", "drc_rounds", "interventions", "tokens")] for r in ga])
    supply = manifest.get("production", {}).get("S8")
    if supply:
        result["report"] += ("\n## S8 供应链审核\n\n" + supply["phase"]
                             + ("，首件资料已核对。" if supply["production_ready"] else "，不得据此放量产。")
                             + f"已登记 {len(supply['rules'])} 条 8D 规则。\n")
    if manifest.get("S7"):
        result["report"] += "\n## S7 产品安全\n\n" + manifest["S7"]["mode"] + "。实际安全能力与认证需独立核验。\n"
    topics = state["drc_review"]["handoff"].get("S6")
    if topics:
        result["S6"] = topics
        result["report"] += ("\n## S6 应用专题\n\n" + "、".join(topics["plan"]["active"])
                             + "。预算及几何检查基于输入数据，手册、受控标准和实测证据须独立核实。\n")
    if state["drc_review"]["handoff"].get("S5"):
        from s5 import verification
        tests = manifest.get("production", {}).get("S5", {}).get("tests") or verification({})
        result["S5"] = tests
        result["report"] += ("\n## S5 柔性板验证\n\n挠曲寿命" + tests["flex_test"]["status"]
                             + "，组装后阻抗" + tests["assembled_impedance"]["status"]
                             + "。请核对同版试验报告，DRC 无法证明这两项。\n")
    if not args.example and "M17" in state.get("triggered_modules", []):
        from m17 import archive_record as diagnosis_record
        diagnosis = diagnosis_record(state, manifest)
        result["diagnosis"] = diagnosis
        result["evolution"]["issues"].append(diagnosis["handoff"]["blacklist"])
        result["report"] += "\n## M17 首板诊断\n\n" + diagnosis["handoff"]["knowledge"] + "\n"
    if not args.example and "M16" in state.get("triggered_modules", []):
        from m16 import archive_record
        firmware = archive_record(state, manifest)
        result["firmware"] = firmware
        result["report"] += ("\n## M16 固件交接\n\n" + firmware["compile"]["status"]
                             + "。板端状态为" + firmware["hil"]["status"] + "。\n")
    if args.example:
        print(result["report"])
        return
    result["report"] += "\n## 设计完成后的可选检查\n\n"+summary_text(post)+"\n"
    live(state, args.session, args.schematic_session)
    data = audit(ROOT, args.online)
    if record.get("first_full_run", not state.get("closeout")):
        print(inspection(data))
        result["inspection"] = inspection(data)
    if state != read_json(STATE):
        raise ValueError("状态已变化，需重新读取")
    summary = archive(ROOT, state, record, result, manifest, data)
    folder = ROOT / "docs/报告" / ("M12-" + Path(summary["archive"]).name)
    folder.mkdir(exist_ok=True)
    for key, filename in (
        ("report", "Report.md"),
        ("evaluation", "Evaluation.json"),
        ("inspection", "Inspection.md"),
    ):
        if key == "inspection" and key not in result:
            continue
        path = folder / filename
        if key == "evaluation":
            path.write_text(
                json.dumps(result["evolution"], ensure_ascii=False, indent=2) + "\n",
                encoding="utf8",
            )
        else:
            path.write_text(result[key], encoding="utf8")
        summary[key] = path.relative_to(ROOT).as_posix()
    summary["design_digest"] = lineage(state)
    summary["release_digest"] = digest(state["release"])
    summary.update(
        status="工程记录已归档",
        competition_ready=data["competition_ready"],
        pending=[k for k, v in data["checks"].items() if not v],
    )
    save_state(
        state,
        dict(
            state,
            closeout=summary,
            stage="工程已归档，待 Git 收尾",
            active_module=None,
            active_special_packs=[],
        ),
    )
    print(result["report"])
    import task_mode
    task_mode.switch("end")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        from m13_runtime import write_session
        from contextlib import nullcontext
        with nullcontext() if "--audit" in sys.argv[1:] else write_session():
            main()
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit("M12：" + str(exc))
