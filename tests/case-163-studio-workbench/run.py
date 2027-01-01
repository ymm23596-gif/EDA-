"""对照桌面示例和 MCP 本地响应。加 --gui 可在有桌面的电脑验证真实控件。"""

from pathlib import Path
import sys
import time
import json
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import desktop_engine as engine
import eda_agent as agent
import eda_mcp
import workbench

codes = list(workbench.GROUPS | workbench.STANDALONE)
assert len(codes) == 40
for code in codes:
    sample = engine.example(code)
    args = sample["arguments"]
    result = agent.review(agent.pretty(sample))["local_result"]
    assert result == eda_mcp.call("eda_workbench", args)
    assert result["results"] and args["tools"] == [code]
assert len(agent.catalog()) == 100


def gui():
    import eda_desktop as ui

    root = ui.tk.Tk()
    root.withdraw()
    try:
        app = ui.Studio(root)

        def wait():
            end = time.monotonic() + 10
            while app.busy and time.monotonic() < end:
                root.update()
                time.sleep(0.02)
            assert not app.busy

        with patch.object(
            engine, "request", side_effect=AssertionError("unexpected request")
        ):
            app.sample()
            wait()
            assert '"net_mismatch": 0' in ui.read(app.output)
            app.show(1)
            app.key.set("placeholder")
            app.provider.set("custom")
            assert not app.key.get()
            app.key.set("different")
            app.base.set("http://127.0.0.1:12345/v1")
            assert not app.key.get()
            app.model.set("local-test")
            ui.put(app.task, "offline preview")
            app.preview_model()
            assert "127.0.0.1:12345/v1/chat/completions" in ui.read(app.output)
            assert "offline preview" in ui.read(app.output)
            with patch.object(ui.messagebox, "askokcancel", return_value=False):
                app.send()
                assert not app.busy
            app.show(3)
            app.filter.set("G04")
            ui.put(app.reply, "")
            app.load()
            wait()
            assert '"G04"' in ui.read(app.output)
            ui.put(app.reply, agent.pretty(agent.DEMO))
            app.accept()
            wait()
            assert app.proposal == agent.DEMO["arguments"]
            app.tabs.select(1)
            with patch.object(ui.native, "preview", return_value={"test": True}):
                app.use_proposal()
                assert app.tabs.index("current") == 0 and app.style.get() == "标签画法"
            app.show(4)
            assert ui.read(app.log)
    finally:
        root.destroy()


if "--gui" in sys.argv:
    gui()
print(json.dumps({"passed": True, "tools": len(codes), "gui": "--gui" in sys.argv}))
