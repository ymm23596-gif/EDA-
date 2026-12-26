"""M16 BSP 生成、交叉编译及外部在环记录核对。"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from m02 import ROOT, read_json
from m10 import digest, file_digest
from m11 import STATE, save_state
from m12_archive import replace_json
from m13_runtime import LOCAL, writer
from m16_bsp import check, migration, resolve
from m16_codegen import code, compile_object, documents

CASE = ROOT / "tests/case-16-m16-bsp"


def verify_lab(model, files, lab):
    check(
        model["level"] != "L1" and lab["data_kind"] == "project", "不接受裁剪或模拟记录"
    )
    check(
        lab["contract_id"] == model["contract_id"] and lab["source_hashes"] == files,
        "在环输入已变化",
    )
    build, flash, readback = [lab[k] for k in ("build", "flash", "readback")]
    board = flash["board"]
    check(
        board.strip()
        and readback["board"] == board
        and readback["hardware"] == model["hardware"]
        and readback["firmware"] == model["firmware"],
        "目标板或固件版本不符",
    )
    evidence = {}
    for step, rec in zip(
        ("build", "flash", "readback"), (build, flash, readback), strict=True
    ):
        file = (ROOT / rec["log"]).resolve()
        check(
            file.is_relative_to((ROOT / "projects").resolve())
            and file.stat().st_size
            and file_digest(file) == rec["sha256"]
            and rec["tool"].strip(),
            "缺日志或摘要不符",
        )
        evidence[step] = rec
    image = (ROOT / build["image"]).resolve()
    check(
        image.is_relative_to((ROOT / "projects").resolve())
        and image.stat().st_size
        and file_digest(image)
        == build["image_sha256"]
        == flash["verified_sha256"]
        == readback["image_sha256"],
        "固件镜像不一致",
    )
    check(
        type(build["exit"]) is int and type(flash["exit"]) is int and build["exit"] == flash["exit"] == 0 and flash["verified"] is True,
        "编译或烧录失败",
    )
    check(readback["clock_hz"] == model["clock"]["hz"], "时钟频率不符")
    for pad in model["rows"]:
        pin = pad["selected"]
        if pin and "level" in pin:
            check(type(readback["levels"][pin["pad"]]) is int and readback["levels"][pin["pad"]] == int(pin["level"]), "启动电平不符")
    for name, dev in model["devices"].items():
        if dev["kind"] == "GPIO":
            for role, pin in dev["pins"].items():
                value = readback["levels"][pin["pad"]]
                check(
                    type(value) is int and value in (0, 1) and (role != "OUT" or value == dev["initial"]),
                    "GPIO 回读不符",
                )
        elif dev["kind"] == "ADC":
            test = readback["adc"][name]
            check(test["min"] <= test["value"] <= test["max"], "ADC 不在参考范围")
        else:
            pair = readback["loopback"][name]
            check(
                bool(bytes.fromhex(pair["tx"]))
                and bytes.fromhex(pair["tx"]) == bytes.fromhex(pair["rx"]),
                "通信回环不符",
            )
    return {"status": "外部在环记录核对通过，实测真实性待审阅", "records": evidence}


def generate(state, manifest, parent, old=None, build=False, lab=None):
    model = resolve(state, manifest)
    if manifest["data_kind"] == "project":
        from s7 import release, verify_sample
        release(state, model["hardware"], manifest["firmware_contract"])
        if lab is not None:
            verify_sample(state, lab["flash"]["board"], model["hardware"])
    changes = migration(old, model)
    files = {**code(model), **documents(model, changes)}
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    check(parent.resolve().is_relative_to(ROOT), "输出越界")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=local) as temp:
        draft = Path(temp) / "source"
        draft.mkdir()
        for name, text in files.items():
            (draft / name).write_text(text, encoding="utf8", newline="\n")
        hashes = {name: file_digest(draft / name) for name in files}
        key = digest([hashes, model, manifest.get("release_id")])
        folder = parent / key[:16]
        check(folder.resolve().parent == parent.resolve(), "生成目录越界")
        if folder.exists():
            check(
                all(
                    (folder / name).is_file() and file_digest(folder / name) == sha
                    for name, sha in hashes.items()
                ),
                "已生成的文件发生改动，保留现场",
            )
        else:
            draft.rename(folder)
        compilation = {"status": "未执行"}
        if build and model["level"] != "L1":
            work = Path(temp)
            for name in ("bsp.c", "bsp.h"):
                (work / name).write_bytes((folder / name).read_bytes())
            compilation = compile_object(work, model["cpu"])
    hil = {"flash": "未执行", "readback": "未执行", "status": "未验证"}
    if lab is not None:
        check(manifest["data_kind"] == "project", "样例不接受板端实测声明")
        hil = verify_lab(model, hashes, lab)
    return {
        "complete": True,
        "data_kind": manifest["data_kind"],
        "release_id": manifest.get("release_id"),
        "folder": folder.relative_to(ROOT).as_posix(),
        "files": hashes,
        "model": model,
        "migration": changes,
        "compile": compilation,
        "hil": hil,
        "next": "M12",
    }


def archive_record(state, manifest):
    rec = state["module_results"]["M16"]
    check(
        rec["complete"] is True
        and rec["release_id"] == manifest.get("release_id")
        and rec["model"] == resolve(state, manifest),
        "M16 已失效，须重生成",
    )
    folder = (ROOT / rec["folder"]).resolve()
    check(folder.is_relative_to((ROOT / "projects/firmware").resolve()), "固件目录异常")
    for name, sha in rec["files"].items():
        file = (folder / name).resolve()
        check(file.parent == folder and file_digest(file) == sha, "BSP 文件已变化")
    if "records" in rec["hil"]:
        from s7 import verify_sample
        verify_sample(state, rec["hil"]["records"]["flash"]["board"], rec["model"]["hardware"])
        lab = dict(
            rec["hil"]["records"],
            source_hashes=rec["files"],
            contract_id=rec["model"]["contract_id"],
            data_kind="project",
        )
        verify_lab(rec["model"], rec["files"], lab)
    return rec


def sync(state, manifest, build=False, lab=None):
    prev = state.get("module_results", {}).get("M16", {})
    old = prev.get("model")
    if old and old["contract_id"] == digest(manifest.get("firmware_contract")):
        old = prev.get("previous")
    result = generate(state, manifest, ROOT / "projects/firmware", old, build, lab)
    result["previous"] = old if result["model"]["level"] != "L1" else None
    state["module_results"] = {**state.get("module_results", {}), "M16": result}
    state["triggered_modules"] = sorted(
        set(state.get("triggered_modules", [])) | {"M16"}
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--example", action="store_true")
    parser.add_argument("--compile", action="store_true")
    parser.add_argument("--lab", type=Path)
    parser.add_argument(
        "--draft", type=Path, help="按需使用项目内的 M11 发布输入生成预览"
    )
    args = parser.parse_args()
    if args.example:
        check(not args.lab and not args.draft, "模拟案例禁止导入工程")
        out = CASE / "实际输出"
        prev = generate(**read_json(CASE / "old.json"), parent=out, build=args.compile)
        result = generate(
            **read_json(CASE / "current.json"),
            parent=out,
            old=prev["model"],
            build=args.compile,
        )
        replace_json(out / "state.json", {"old": prev, "current": result})
    else:
        from m12 import released

        state = read_json(STATE)
        if args.draft:
            check(
                not args.lab
                and args.draft.resolve().is_relative_to((ROOT / "projects").resolve()),
                "预览仅使用工程内 M11 输入，不接受实测",
            )
            manifest = read_json(args.draft)
            check(manifest["data_kind"] == "project", "工程与模拟输入不可混用")
            result = generate(
                state,
                manifest,
                ROOT / ".eda-master/local/m16/preview",
                build=args.compile,
            )
            replace_json(
                ROOT / result["folder"] / "Preview.json",
                dict(result, complete=False, next="M11"),
            )
            print("M11 契约预览，未放行", result["folder"], result["compile"]["status"])
            return
        manifest = released(state, False)
        updated = state.copy()
        if args.lab:
            check(args.lab.resolve().is_relative_to(ROOT), "记录须位于工程内")
        try:
            result = sync(
                updated,
                manifest,
                args.compile,
                read_json(args.lab) if args.lab else None,
            )
        except (
            ValueError,
            OSError,
            KeyError,
            TypeError,
            subprocess.SubprocessError,
        ) as exc:
            previous = state.get("module_results", {}).get("M16", {})
            failure = {
                "complete": False,
                "model": previous.get("model"),
                "previous": previous.get("previous"),
                "phase": "在环记录或编译核对" if args.lab else "生成与编译",
                "error": type(exc).__name__,
                "hil": {"status": "未验证"},
            }
            updated["module_results"] = {
                **state.get("module_results", {}),
                "M16": failure,
            }
            updated["triggered_modules"] = sorted(
                set(state.get("triggered_modules", [])) | {"M16"}
            )
            save_state(state, updated)
            raise
        save_state(state, updated)
    print(
        json.dumps(
            [result["folder"], result["compile"]["status"], result["hil"]["status"]],
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    LOCAL.mkdir(parents=True, exist_ok=True)
    try:
        with writer(LOCAL):
            main()
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print("M16", exc, file=sys.stderr)
        sys.exit(2)
