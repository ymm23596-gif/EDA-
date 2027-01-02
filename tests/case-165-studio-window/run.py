"""工作台窗口协议与静态资源。--gui 仅在 Windows 本机显式打开并测试本应用。"""

from pathlib import Path
import sys
import time
import json
import queue
import threading
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "src"))
import studio_transport as rpc
import workbench
import desktop_engine
from studio_actions import Actions
from build_studio import ensure


def basic():
    for arg in [
        {"id": True, "args": {}, "action": "init"},
        {"id": 2, "action": "pick", "path": "..", "args": {}},
    ]:
        try:
            rpc.envelope(rpc.encode(arg))
        except ValueError:
            pass
        else:
            raise AssertionError("无效消息")
    state = Actions()

    def call(cmd, args):
        return rpc.handle(
            state, rpc.encode({"id": 2, "action": cmd, "args": args}), lambda p: None
        )

    assert "error" in call("artwork", dict(chip="../../x", view="board"))
    assert "error" in call("pick", {"path": "x"})
    assert "error" in call("qa", {"eval": "1"})
    assert "error" in call("shell", {})
    assert "error" in call("appearance", {"light": 1, "collapsed": False})
    with TemporaryDirectory(dir=root) as name:
        pref = {"light": True, "collapsed": False}
        assert (
            rpc.appearance(pref, Path(name)) == rpc.appearance(root=Path(name)) == pref
        )
    assert len(call("init", {})["result"]["catalog"]) == 100
    for code in sorted(workbench.GROUPS | workbench.STANDALONE):
        sample = desktop_engine.example(code)
        report = call("review", {"text": json.dumps(sample)})["result"]
        assert report["display_tables"], code
        for data in report["display_tables"]:
            assert data["code"] == code and data["columns"], code
            assert all(len(r) == len(data["columns"]) for r in data["rows"]), code
    for name in ("studio.js", "board.js"):
        subprocess.run(
            ["node", "--check", root / "src/studio" / name], check=True, timeout=10
        )
    html = (root / "src/studio/index.html").read_text("utf8")
    assert "connect-src 'none'" in html
    assert 'src="http' not in html and 'href="http' not in html


def gui():
    proc = subprocess.Popen(
        [str(ensure(root)), "--qa"],
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=rpc.host_environment(),
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    responses = queue.Queue()
    pending = Actions()

    def reader():
        for line in proc.stdout:
            responses.put(line)

    threading.Thread(target=reader, daemon=True).start()

    def send(value):
        proc.stdin.write(rpc.encode(value))
        proc.stdin.flush()

    seq = 10000

    def query(code=None, **kw):
        nonlocal seq
        seq += 1
        if code is not None:
            kw["eval"] = code
        send({"type": "qa", "id": seq, **kw})
        for _ in range(80):
            line = responses.get(timeout=18)
            result = json.loads(line)
            if result.get("id") == seq and "qa" in result:
                return result["qa"]
            send(rpc.handle(pending, line, send))
        raise AssertionError("窗口没有返回测试结果")

    def until(expr):
        for _ in range(48):
            if query(expr):
                return
            time.sleep(0.15)
        raise AssertionError(
            (expr, query('document.getElementById("toast").innerText.slice(0,60)'))
        )

    def capture(name):
        time.sleep(0.25)
        assert query(snapshot=name)
        assert query(
            "document.querySelector('main').scrollWidth<=document.querySelector('main').clientWidth+1"
        ), name
        assert query(
            "document.querySelector('aside').scrollWidth<=document.querySelector('aside').clientWidth+1"
        ), name

    try:
        until("document.body.dataset.ready==='true'")
        query('theme(false);document.body.classList.remove("collapsed");true')
        capture("home")
        query('useCalc("pins");compute();true')
        until("!busy&&document.querySelector('#calcResult td')?.innerText==='R1'")
        capture("pins")
        for k in ["impedance", "bom", "G04"]:
            query('useCalc("' + k + '");compute();true')
            until("!busy&&document.querySelector('#calcResult details')!==null")
            capture(k)
        query('go("board");true')
        until("!imageNode.hidden&&imageNode.naturalWidth>0")
        capture("board")
        assert query(
            'zoom(2);getComputedStyle(imageNode).transform.startsWith("matrix(2,")'
        )
        query('fit();document.querySelector("[data-view=mcu]").click();true')
        until("!imageNode.hidden&&imageNode.complete&&imageNode.naturalWidth>0")
        capture("mcu")
        query('document.querySelector("[data-view=board]").click();true')
        query('go("tools");true')
        until("document.querySelector('#spec h2')!==null")
        capture("tools")
        query('go("task");true')
        capture("task")
        query(
            'go("exchange");$("exchangeBrief").value="ESP32 本地协作演示";'
            '$("boardShape").value="矩形";$("boardCorner").value="指定半径";cornerOptions();'
            '$("cornerRadius").value="2";exchangeCreate();true'
        )
        until('modal.open&&!!$("yes")')
        query('$("yes").click();true')
        until('!busy&&exchangeCurrent?.status==="pending"')
        import file_exchange as fx

        job_id = query("exchangeCurrent.id")
        assert "圆角半径 2 mm" in fx.load(job_id)["task"]
        fx.progress(job_id, 1, 4, "M04", "图页读回")
        until('$("exchangeStep")?.innerText.includes("25%")')
        query('designExample("金字塔艺板");designBuild();true')
        until('modal.open&&!!$("yes")')
        query('$("yes").click();true')
        until('!busy&&!!lastDesign&&!!$("designResult").querySelector("img")')
        assert "Design.epro2" in query("lastDesign.files")
        fx.respond(
            job_id,
            {
                "evidence": {
                    "board": "ESP32",
                    "stage": "M01",
                    "summary": "仅测试文件交接",
                    "checks": [
                        {"item": "任务", "result": "已接收", "source": "request.json"}
                    ],
                    "risks": ["尚未绘制"],
                }
            },
        )
        query('document.querySelector("[data-act=exchangeReload]").click();true')
        until(
            '!busy&&exchangeCurrent?.status==="evidence"&&$("exchangeResult").innerText.includes("仅测试文件交接")'
        )
        capture("exchange")
        for view in ("board", "mcu", "power"):
            query(f'document.querySelector("[data-esp={view}]").click();true')
            until('!busy&&$("espImage")?.naturalWidth>500')
            assert query('exchangeCurrent.id') == job_id
        query('$("espImage").click();true')
        assert query('$("espImage").classList.contains("actual")')
        capture("esp32")
        query('document.querySelector("[data-act=exchangeReload]").click();true')
        until('!busy&&$("exchangeResult").innerText.includes("仅测试文件交接")')
        query('go("task");true')
        query(
            '$("brief").value="保留本地草稿";syncBrief("brief");$("reply").value="{";accept();true'
        )
        until('!busy&&$("taskResult").innerText.includes("操作未完成")')
        query('$("reply").value=json(app.demo);accept();true')
        until('!busy&&document.querySelector("[data-chip-proposal]")!==null')
        query('document.querySelector("[data-chip-proposal]").click();true')
        until('!busy&&boardTicket&&!$("boardRun").disabled')
        capture("plan")
        query('$("boardRun").click();true')
        until('modal.open&&document.activeElement.id==="no"')
        query('$("no").click();true')
        until("!busy&&!modal.open&&!!boardTicket")
        query('selectChip("ZET6");true')
        until(
            '!boardTicket&&$("boardRun").disabled&&!$("boardResult").innerText.includes("C8T6")'
        )
        query('go("models");true')
        assert query('val("modelBrief")==="保留本地草稿"')
        query('$("modelId").value="offline-demo";previewModel();true')
        until('!busy&&!!modelTicket&&!$("send").disabled')
        capture("models")
        query('$("send").click();true')
        until('modal.open&&document.activeElement.id==="no"')
        query('$("no").click();true')
        until("!modal.open&&!busy&&!!modelTicket")
        assert query(
            '$("modelBrief").value="修改需求";syncBrief("modelBrief");!modelTicket&&$("send").disabled'
        )
        assert query(
            'go("task");val("brief")==="修改需求"&&val("reply")===json(app.demo)'
        )
        query(
            'searchPalette();$("query").value="G04";$("query").dispatchEvent(new Event("input"));$("hits").firstElementChild.click();true'
        )
        until(
            'page==="tools"&&currentCode==="G04"&&$("spec").querySelector("h2")!==null'
        )
        query('go("home");theme(true);true')
        capture("light")
        query(width=960, height=640)
        time.sleep(0.2)
        query("theme(false);true")
        capture("compact")
        query('go("board");true')
        capture("compact-board")
    finally:
        proc.stdin.close()
        assert proc.wait(timeout=12) == 0


if __name__ == "__main__":
    basic()
    if "--gui" in sys.argv:
        with (
            TemporaryDirectory(dir=root / ".local") as tmp_exchange,
            patch("file_exchange.ROOT", Path(tmp_exchange)),
            patch("desktop_engine.request", side_effect=AssertionError("禁止联网")),
            patch("eda_native.execute", side_effect=AssertionError("禁止实际工程操作")),
        ):
            gui()
    print(json.dumps({"passed": True, "gui": "--gui" in sys.argv}))
