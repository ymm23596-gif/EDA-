import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import subprocess
from unittest.mock import patch

import m11_source as ms

head = '{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"board"}|\n'
blob = (head + "铜" * 3000000).encode("utf8")
assert len(blob) > 8388608
seen = []


def simulate(*args):
    spec = json.loads(args[-1])
    p = Path(spec["transfer"])
    assert p.is_relative_to(ROOT / ".local") and not p.exists()
    seen.append(p)
    p.write_bytes(blob if mode != "header" else blob.replace(b"board", b"badid"))
    return {
        "doc": "other" if mode == "switched" else "board",
        "bytes": len(blob) + (mode == "size"),
    }


for mode in ("ok", "switched", "size", "header"):
    with patch.object(ms, "query", side_effect=simulate):
        try:
            out = ms.transfer("mock", "s", ms.SOURCE, uuid="board", allowed=["board"])
        except ValueError:
            assert mode != "ok"
        else:
            assert mode == "ok" and out.encode("utf8") == blob
        assert not seen[-1].parent.exists()
js = (
    ms.TRANSFER
    + """
const __CLI__={args:{transfer:"stub",uuid:"board"}};
const eda={sys_FileSystem:{existsPathInFileSystem:async()=>false,saveFileToFileSystem:async(p,b)=>p==="stub"&&b.size===9000000}};
(async()=>{
 if(await transmit("abc")!=="abc")throw Error("small");
 const receipt=await transmit("铜".repeat(3000000));
 if(receipt.doc!=="board"||receipt.bytes!==9000000)throw Error("wrong receipt");
})().catch(()=>process.exit(1));
"""
)
subprocess.run(["node", "-"], input=js.encode("utf8"), check=True, timeout=20)
print(
    json.dumps(
        {
            "passed": True,
            "payload_bytes": len(blob),
            "mismatch_blocked": 3,
            "cleaned": len(seen),
        }
    )
)
