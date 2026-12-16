"""M18 回归，无需浏览器、网络、EDA 和模型。"""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sample import BOM, NET, PAGES, sample

import m11
import m11_exports
import m18
from m18_facts import collect, grade, locations, net_map
from m18_html import WARNING, render


def invoke():
    # 直接测试生产适配器中的 JavaScript。缺网表时 BOM 仍应返回。
    code = """
    const __CLI__={args:{uuid:'board',method:'getBomFile',params:[],withNetlist:true}};
    let calls=0,boms=0;
    const eda={
      dmt_Pcb:{getCurrentPcbInfo:async()=>({uuid:'board'})},
      pcb_ManufactureData:{getBomFile:async()=>{boms++;return new Blob(['value'])}},
      pcb_Net:{getNetlist:async type=>{calls++;if(type!=='Protel2'||calls===2)throw Error('missing');return 'pins'}}
    };
    async function read(){SCRIPT}
    (async()=>console.log(JSON.stringify([await read(),await read(),calls,boms])))();
    """.replace("SCRIPT", m11_exports.READ)
    first, second, calls, boms = json.loads(
        subprocess.check_output(["node", "-e", code], encoding="utf8", timeout=12)
    )
    assert (
        first["netlist"] == "pins"
        and first["data"] == second["data"]
        and "missing" in second["reason"]
    )
    assert calls == boms == 2
    docs = [
        {"returns": {"type": "File"}},
        {"returns": {"type": "string"}, "params": [{"enumValues": {"PROTEL2": "Protel2"}}]},
        first,
    ]
    with patch("m11_exports.query", side_effect=docs) as q:
        capture = {}
        assert m11_exports.native_file("mock", "board", "bom", {}, capture=capture) == b"value"
        assert (
            q.call_count == 3
            and capture["netlist"] == "pins"
            and json.loads(q.call_args.args[-1])["withNetlist"]
        )


def test_release(folder):
    req = m11.read_json(m11.CASE / "request.json")
    a = sample()
    req.update(
        project=a["project"],
        selections=["bom", "gerber"],
        manual={k: v for k, v in a["manual"].items() if k != "enabled"},
    )
    record = []

    def fetch(key):
        record.append(key)
        return (
            BOM.encode() if key == "bom" else m11.checked_source(m11.CASE, req["native_files"][key])
        )

    def do(answer, data, selection=None):
        record.clear()

        def ask():
            assert record == ["bom", "gerber"]
            record.append("询问")
            return answer

        result = m11.publish(
            m11.fixture(),
            dict(req, selections=selection or req["selections"]),
            folder,
            "fixture",
            fetch,
            lambda: None,
            req["fixture_timestamp"],
            capture=data,
            ask_manual=ask,
        )
        assert record.count("bom") == 1 and record.count("gerber") <= 1
        return result

    assert "M18" not in do(True, {}, ["bom"]) and "询问" not in record
    assert "M18" not in do(False, dict(netlist=NET))
    with patch("m18.engines", return_value=[]):
        out = do(True, dict(netlist=NET))
    manual = out["M18"]
    assert manual["status"] == "双版本" and manual["pdf"] == m18.PRINT_HINT
    assert len(out["files"]) == 3 and manual["files"] == ["指示灯演示板-元件功能手册-v0.1.html"]
    path = ROOT / out["folder"] / manual["files"][0]
    text = path.read_text("utf8")
    assert all(
        s in text
        for s in (
            WARNING,
            "第 2 页 / 右上",
            "该页未设图框",
            "与 LED1 相邻",
            "1 → PC13 → J1.1",
            "入门版",
            "工程师版",
            "手册页码",
            "跨域",
            "可选",
            "待确认清单",
        )
    )
    assert text.count('data-primary="R14"') == 1 and text.count("<article ") == 3
    assert "<script" not in text
    path.write_text("改动", encoding="utf8")
    try:
        m11.verify(path.parent, out, m11.fixture())
    except ValueError:
        pass
    else:
        raise AssertionError("未拦截篡改")
    req["manual"]["attempt"] = 2
    skipped = do(True, {"reason": "网表不可读"})
    assert skipped["M18"]["reason"] == "网表不可读" and len(skipped["files"]) == 2


def run():
    invoke()
    release = CASE / "实际输出/v0.1-19f63899ca4d"
    manifest = m11.read_json(release / "Manifest.json")
    m11.verify(release, manifest, m11.fixture())
    assert manifest["M18"]["facts_digest"] == sample()["manual"]["facts_digest"]
    from pypdf import PdfReader

    pdf = PdfReader(next(release.glob("*.pdf")))
    assert len(pdf.pages) == 4 and pdf.pages[0].get("/Annots")
    assert WARNING in pdf.pages[0].extract_text().replace(" ", "")
    assert len(pdf.outline) == 0
    for i, ref in enumerate(["J1", "R14", "LED1"], 1):
        text = pdf.pages[i].extract_text()
        assert ref in text and "入门版" in text and "工程师版" in text
    with (
        patch("m18.sys.stdin.isatty", return_value=True),
        patch("builtins.input", return_value=""),
        patch("m18.sys.stderr"),
    ):
        assert m18.ask() is False
    assert sample() == m11.read_json(CASE / "snapshot.json")
    altered = sample()
    altered["manual"]["pages"][1]["components"][0]["box"] = [10, 10, 20, 20]
    revised, _ = collect(BOM.encode(), NET, altered["manual"]["pages"])
    assert m18.enrich(revised, altered["manual"])[0]
    changed, _ = collect(BOM.encode(), NET, PAGES)

    def model(snapshot):
        snapshot["R14"]["path"] = "wrong"
        return sample()["manual"]["notes"]

    assert not m18.enrich(changed, {}, model)[0] and changed["R14"]["path"] != "wrong"
    assert changed["J1"]["grade"] == "待确认"
    assert changed["LED1"]["grade"] == "可选"
    from m18_html import branch_checks

    first = dict(ref="R1", links=[("1", "A", [("X", "1")])])
    other = dict(ref="R2", links=[("1", "B", [("Y", "1")])])
    assert branch_checks("断开", [first, other])
    for raw in ("", None, "(\nA\nR1-1", "(\nA\nR1-1\n)\n(\nB\nR1-1\n)"):
        try:
            net_map(raw)
        except ValueError:
            pass
        else:
            raise AssertionError(raw)
    facts, issues = collect(BOM.encode(), NET, PAGES)
    assert "跨页" in locations(list(facts.values()))["跨页"] and not issues
    known = dict(wiring=True, polarity=True, parameters=True, load=True, works=True)
    for effect in ("不供电", "不启动", "不通信", "无法下载"):
        assert grade(dict(known, effect=effect), False) == "关键"
    for effect in ("失去保护", "损失精度", "抗扰下降"):
        assert grade(dict(known, effect=effect), False) == "重要"
    optional = dict(known, feature="灯", required=False, effect="失去该功能")
    assert grade(optional, False) == "可选"
    for k in ("wiring", "polarity", "parameters", "load"):
        assert grade(dict(optional, **{k: False}), False) == "待确认"
    with TemporaryDirectory(dir=CASE) as tmp, patch("m18.engines", return_value=[]):
        dest = Path(tmp)
        test_release(dest / "m11")
        assert m18.export(dest, "测试", "1", BOM.encode(), "")["status"] == "跳过"
        assert m18.export(dest, "../越界", "1", BOM.encode(), NET)["status"] == "跳过"

        def down(_):
            raise TimeoutError()

        r = m18.export(dest, "测试", "1", BOM.encode(), NET, model=down)
        assert r["status"] == "离线版" and "位置未知" in r["pending"][0]
        body = (dest / r["files"][0]).read_text("utf8")
        assert "本板作用" not in body and "位置未知" in body
        merged = "位号\t型号\t封装\t数量\nR1,R2\t<script>\t0603\t2\n"
        parts, issues = collect(
            merged.encode("utf16"), {"R1": {"1": "Net1"}, "R2": {"1": "Net1"}}, []
        )
        m18.enrich(parts, {})
        body, _ = render("A", parts, issues, True, "weasyprint", "")
        assert "&lt;script&gt;" in body and "推断名" in body and "target-counter" in body
        assert parts["R1"]["bom"]["qty"] == "2"
        for count in (60, 61):
            rows = "Designator,Model,Footprint,Quantity\n" + "".join(
                f"R{i},10k,0603,1\n" for i in range(count)
            )
            pins = {f"R{i}": {"1": "Power", "2": "GND"} for i in range(count)}
            parts, issues = collect(rows.encode(), pins, [])
            note = sample()["manual"]["notes"]["R14"]
            m18.enrich(parts, {}, lambda _: {ref: dict(note, effect="不供电") for ref in parts})
            parts["R0"]["grade"] = "可选"
            parts["R1"]["grade"] = "待确认"
            html, _ = render("A", parts, issues, False, "browser", "")
            assert html.count("<article ") == (60 if count == 60 else 2)
            assert html.count("data-primary=") == count and ('class="index"' in html) == (count > 60)
        with (
            patch("m18.engines", return_value=["weasyprint", "browser"]),
            patch("m18.print_pdf", side_effect=OSError) as mock,
        ):
            fallback = m18.export(dest, "打印", "2", BOM.encode(), NET)
            assert mock.call_count == 2 and fallback["pdf"] == m18.PRINT_HINT
    return {
        "范围": "合成案例，未修改工程",
        "导出": "BOM 与 Gerber 后确认，默认否",
        "单次调用": "每份 BOM 同批读取一次网表",
        "分级": ["关键", "重要", "可选", "待确认"],
        "分页边界": [60, 61],
        "验证": [
            "位置优先",
            "跨域主归属",
            "无图框",
            "两版共用事实",
            "网表失败跳过",
            "模型离线降级",
            "浏览器失败保留 HTML",
            "发布混版拦截",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
