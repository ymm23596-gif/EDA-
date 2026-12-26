"""M18 元件功能手册。输入是 M11 的内存快照或已有工程的同批只读快照。"""

import interactions as qa
import argparse
import json
import re
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from contextlib import contextmanager
from tempfile import mkdtemp
import time

from m02 import ROOT, read_json
from m10 import digest
from m18_facts import collect, grade
from m18_html import render

PRINT_HINT = "PDF 需用浏览器打印生成"


def ask(panel=False):
    if qa.mode.active():
        return False
    question = "BOM 与 Gerber 已导出，是否同时导出《元件功能手册》？"
    try:
        if panel:
            import tkinter as tk
            from tkinter import ttk

            try:
                root = tk.Tk()
            except tk.TclError:
                return ask(False)
            root.title("M18")
            reply = tk.StringVar(root, value="否")
            ttk.Label(root, text=question+"\n"+qa.WARNING, wraplength=360).pack(padx=18,pady=12)
            for value in ("否", "是", "随便"):
                ttk.Button(root, text=value, command=lambda v=value: (reply.set(v),root.quit())).pack(fill="x",padx=16,pady=3)
            root.protocol("WM_DELETE_WINDOW",root.quit)
            try:
                root.mainloop()
                return qa.resolve(reply.get(), "否", "手册为可选项，默认不附加") == "是"
            finally:
                root.destroy()
        if sys.stdin.isatty():
            print(question + " [y/N/随便] " + qa.WARNING + " ", file=sys.stderr, end="", flush=True)
            return qa.resolve(input().strip().lower(), "否", "手册为可选项，默认不附加") in ("y", "yes", "是")
        print(question + " 非交互环境默认否。", file=sys.stderr)
    except (EOFError, OSError, ImportError):
        pass
    return False


def enrich(parts, options, model=None):
    domains = {p["domain"][0] for p in parts.values()}
    signature = digest(parts)
    notes = options.get("notes", {}) if options.get("facts_digest") == signature else {}
    reason = "模型不可用或未提供同版解释"
    if model:
        try:
            notes = model(deepcopy(parts))
        except Exception as exc:
            reason = "模型不可用 · " + type(exc).__name__
            notes = {}
    offline = not isinstance(notes, dict) or not any(
        isinstance(notes.get(ref), dict) and notes[ref] for ref in parts
    )
    for ref, p in parts.items():
        pending = []
        cross = options.get("cross", {}).get(ref, [])
        if isinstance(cross, str):
            cross = [cross]
        if not isinstance(cross,list) or not all(isinstance(x,str) and x.strip() for x in cross):
            pending.append("跨域清单格式待确认")
            cross=[]
        for name in dict.fromkeys(cross):
            if name in domains and name != p["domain"][0]:
                p["cross"].append(name)
            else:
                pending.append("跨域名称未匹配 " + str(name))
        note = deepcopy(notes.get(ref, {})) if not offline else {}
        if isinstance(note, dict) and not isinstance(note.get("effect", ""), str):
            note = {}
            pending.append("说明中缺少可核对的断开影响")
        if not isinstance(note, dict):
            note = {}
        # 说明层不可改变位号归属、连接、重要性规则或输出拆改指令。
        if re.search(
            r"(?:建议|应当|请|直接|可以|可直接|务必|必须)?(?:删除|拆除|移除|去掉|焊掉|剪断|短接)|\b(?:delete|remove|desolder)\b",
            str(note),
            re.I,
        ):
            note = {}
            pending.append("说明含拆改措辞，需重新复核")
        if not offline:
            for key in ("easy", "pro"):
                entry = note.get(key, {})
                role = entry.get("role") if isinstance(entry, dict) else None
                if (
                    not isinstance(role, list)
                    or not 3 <= len(role) <= 5
                    or not all(isinstance(s, str) and s.strip() for s in role)
                ):
                    pending.append(key + " 作用说明缺失或句数不符")
                    note[key] = {}
                if not all(isinstance(note[key].get(k),str) and note[key][k].strip() for k in ("function", "debug", "test")):
                    pending.append(key + " 缺少不装影响")
            if not note["pro"].get("basis") or not note["pro"].get("page"):
                pending.append("缺少计算依据或手册页码")
            if note.get("replace") not in ("是", "否", "有条件") or not note.get("limits"):
                pending.append("替换型号及限制待核")
                note["replace"] = "待确认"
            if note.get("pending"):
                items = note["pending"]
                pending.extend(map(str, items if isinstance(items, list) else [items]))
        rating = grade(note, p["uncertain"] or pending)
        if not offline and rating == "待确认":
            pending.append("请核对接线、极性、外部负载、参数及断开影响")
        p.update(grade=rating, note=note, pending=pending)
    return offline, signature, reason if offline else ""


@contextmanager
def print_workspace(result):
    """独立缓存隔离浏览器延迟释放的文件，绝不把用户配置写进制造包。"""
    base = ROOT / ".local" / "m18-print"
    if not base.resolve().is_relative_to(ROOT):
        raise ValueError("打印缓存目录越界")
    base.mkdir(parents=True, exist_ok=True)
    work = Path(mkdtemp(dir=base))
    try:
        yield work
    finally:
        for delay in (0, 0.15, 0.4, 1, 2):
            if delay:
                time.sleep(delay)
            if not work.exists():
                break
            if work.is_symlink() or work.resolve().parent != base.resolve():
                result["cleanup"] = "打印缓存路径变化，未自动清理"
                break
            try:
                shutil.rmtree(work)
                break
            except OSError:
                continue
        else:
            result["cleanup"] = "打印缓存仍被占用，保留在 .local/m18-print/" + work.name


def print_pdf(source, target, engine, work):
    if engine == "weasyprint":
        exe = shutil.which("weasyprint")
        cmd = [exe] if exe else [sys.executable, "-B", "-m", "weasyprint"]
        cmd.extend([str(source), str(target)])
    else:
        cmd = [
            engine,
            "--headless",
            "--disable-gpu",
            "--disable-background-networking",
            "--disable-sync",
            "--no-first-run",
            "--no-default-browser-check",
            "--user-data-dir=" + str(work / "profile"),
            "--no-pdf-header-footer",
            "--print-to-pdf=" + str(target),
            source.as_uri(),
        ]
    subprocess.run(cmd, check=True, timeout=65, capture_output=True, cwd=work)
    from pypdf import PdfReader

    pdf = PdfReader(target)
    if not any(
        "/Dest" in a.get_object() or a.get_object().get("/A", {}).get("/S") == "/GoTo"
        for page in pdf.pages
        for a in page.get("/Annots", [])
    ):
        raise ValueError("未发现 PDF 内部跳转")
    if engine == "weasyprint" and not pdf.outline:
        raise ValueError("PDF 未生成书签")


def engines():
    yield "weasyprint"
    paths = [shutil.which(x) for x in ("msedge", "google-chrome", "chrome", "chromium")]
    import os
    for variable in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432","LOCALAPPDATA"):
        base=os.environ.get(variable)
        if base and Path(base).is_absolute():
            paths.extend(str(Path(base)/relative) for relative in
                         ("Microsoft/Edge/Application/msedge.exe","Google/Chrome/Application/chrome.exe"))
    yield from dict.fromkeys(p for p in paths if p and Path(p).is_file())


def export(folder, project, version, bom, netlist, options=None, *, stamp="", model=None):
    options = options or {}
    folder = folder.resolve()
    if not folder.is_relative_to(ROOT) or not folder.is_dir():
        raise ValueError("手册目录越界")
    if (
        not isinstance(version, str)
        or not isinstance(project, str)
        or not project.strip()
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', project)
        or not re.fullmatch(r"v?\d+(?:\.\d+)*", version)
    ):
        return {"status": "跳过", "reason": "请核对工程名和版本"}
    title = project + "-元件功能手册-v" + version.removeprefix("v")
    try:
        parts, issues = collect(bom, netlist, options.get("pages", []))
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, StopIteration) as exc:
        return {"status": "跳过", "reason": "网表或 BOM 读取失败 · " + str(exc)}
    offline, signature, reason = enrich(parts, options, model)
    result = dict(
        status="离线版" if offline else "双版本",
        reason=reason,
        facts_digest=signature,
        count=len(parts),
        files=[],
        pdf=PRINT_HINT,
        attempts=[],
    )
    with print_workspace(result) as root:
        pdf = None
        for i, engine in enumerate(engines()):
            mode = "weasyprint" if engine == "weasyprint" else "browser"
            work = root / str(i)
            work.mkdir()
            source = work / "manual.html"
            data, checks = render(title, parts, issues, offline, mode, stamp)
            source.write_text(data, encoding="utf8")
            try:
                print_pdf(source, work / "manual.pdf", engine, work)
            except Exception as exc:
                result["attempts"].append(mode + " · " + type(exc).__name__)
                continue
            pdf = work / "manual.pdf"
            result["pdf"] = (
                "WeasyPrint · 书签与目录页码"
                if mode == "weasyprint"
                else "浏览器打印 · 内部跳转，无书签树"
            )
            break
        if not pdf:
            data, checks = render(title, parts, issues, offline, "html", stamp)
        result["pending"] = checks
        html = root / "manual.html"
        html.write_text(data, encoding="utf8", newline="\n")
        files = {title + ".html": html}
        if pdf:
            files[title + ".pdf"] = pdf
        if any((folder / (title + ext)).exists() for ext in (".html", ".pdf")):
            raise ValueError("同版手册已存在，请核对后另存")
        for name, path in files.items():
            path.rename(folder / name)
            result["files"].append(name)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("snapshot", type=Path, help="同批导出快照 JSON，放在 BOM 和 Gerber 目录")
    parser.add_argument("--facts", action="store_true", help="仅输出同批事实和摘要，供本地模型使用")
    args = parser.parse_args()
    path = args.snapshot.resolve()
    if (
        not any(path.is_relative_to(ROOT / p) for p in ("tests", "projects", "exports"))
        or path.suffix.lower() != ".json"
    ):
        parser.error("仅接受仓库 tests、projects、exports 内的 JSON 快照")
    data = read_json(path)
    if args.facts:
        try:
            facts, issues = collect(
                data["bom"].encode("utf8"),
                data.get("netlist"),
                (data.get("manual") or {}).get("pages", []),
            )
        except (KeyError, ValueError, AttributeError, TypeError, IndexError, StopIteration) as exc:
            print("跳过，网表或 BOM 不可用 · " + str(exc), file=sys.stderr)
            return 2
        print(
            json.dumps(
                dict(facts_digest=digest(facts), parts=facts, pending=issues),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if (path.parent / "Manifest.json").exists():
        parser.error("不可向已封存的发布包追加文件，请从 M11 重新发布")
    result = export(
        path.parent,
        data["project"],
        data["version"],
        data["bom"].encode("utf8"),
        data.get("netlist"),
        data.get("manual"),
        stamp=data.get("timestamp", ""),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["status"] == "跳过" else 0


if __name__ == "__main__":
    sys.exit(main())
