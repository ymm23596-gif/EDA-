"""验证活动板身份及 CLI 数据来源。"""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import s13_source as s13
from m10 import file_digest
from m11_source import ACTIVE
from m17_sources import verify_source

SCRIPT = """
const __CLI__={args:{project:"A",uuid:"board"}};
const out=[];
(async()=>{
 for(const mode of ["ok","other","changed","empty"]){
  let read=false;
  const eda={
   dmt_Pcb:{getCurrentPcbInfo:async()=>({uuid:"board",parentProjectUuid:mode==="other"?"B":"A"})},
   dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:mode==="changed"&&read?"switched":"board"})},
   sys_FileManager:{getDocumentSource:async()=>{read=true;return mode==="empty"?"":"文档源"}}
  };
  try {out.push(await (async()=>{SCRIPT})())}
  catch(e){out.push(read?"rejected_after":"rejected_before")}
 }
 console.log(JSON.stringify(out))
})();
"""


def run():
    guards = json.loads(
        subprocess.check_output(
            ["node", "-e", SCRIPT.replace("SCRIPT", ACTIVE)], encoding="utf8", timeout=10
        )
    )
    assert guards == ["文档源", "rejected_before", "rejected_after", "rejected_after"]
    rejected = []

    def block(name, fn):
        try:
            fn()
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError(name)

    source = dict(
        project="A", pcb="board", version="v1", origin="sample", reuse_basis="demo", file="ignored"
    )
    rows = s13.read_json(ROOT / "tests/case-30-s13-reuse/Snapshot.json")["rows"]

    def query(_, cmd, *args):
        return {"returns": {"type": "test"}, "params": []} if cmd == "doc" else rows

    with (
        patch.object(s13, "query", query),
        patch.object(s13, "check_session"),
        patch.object(s13, "active_source", side_effect=[b"v1", b"v1", b"v1", b"v2"]),
    ):
        snap = s13.capture(source, "S")
        block("读回期间改版", lambda: s13.capture(source, "S"))
    identity = s13.verify_capture(snap)
    assert "file" not in identity
    block("快照被改动", lambda: s13.verify_capture(dict(snap, rows=rows + rows)))
    sha = identity["source_sha256"]
    review = dict(
        data_kind="project",
        pcb_uuid="board",
        review_ready=True,
        finish_digest="finish",
        handoff={"M11": {"sources": {"board": sha}}},
    )
    root = ROOT / ".eda-master/local"
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as tmp:
        base = Path(tmp)
        path = base / "Snapshot.json"
        path.write_text(json.dumps(snap), encoding="utf8")
        evidence = dict(
            source_sha256=sha,
            capture=dict(file=path.name, sha256=file_digest(path)),
            project_uuid="A",
            version="v1",
        )
        verify_source(review, evidence, "board", "finish", base)
        verify_source(None, evidence, "board", "finish", base)
        block("已封存的板版本不符", lambda: verify_source(review, evidence, "board", "older", base))
        block(
            "跨工程快照",
            lambda: verify_source(None, dict(evidence, project_uuid="B"), "board", "finish", base),
        )
        block(
            "旧文件摘要",
            lambda: verify_source(None, dict(file="legacy", sha256=sha), "board", "finish", base),
        )
    return {
        "来源": "模拟 CLI 与 Node，未操作真实板",
        "活动文档保护": guards,
        "拒绝": rejected,
        "同版封存与离线快照": True,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
