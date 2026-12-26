import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import subprocess
from unittest.mock import patch

import m11_source as ms

blob = "图纸·电容µF，芯片😀\r\n" * 3000


def mock(*args):
    spec = json.loads(args[-1])
    path = Path(spec["transfer"])
    assert not path.exists() and path.is_relative_to(ROOT / ".local")
    path.write_bytes(blob.encode())
    paths.append(path)
    return {"doc": spec["uuid"], "bytes": path.stat().st_size}


paths = []
for kind in ["sch", "pcb"]:
    script = (
        """
const __CLI__={args:{uuid:'u'}},get=async()=>({uuid:'u'});
const net={getNetlist:async fmt=>fmt==='Protel2'?'ok':'bad'};
const eda={pcb_Net:net,sch_Netlist:net,dmt_Pcb:{getCurrentPcbInfo:get},dmt_SelectControl:{getCurrentDocumentInfo:get}};
(async()=>{"""
        + ms.net_source(kind)
        + """
})().then(x=>{if(x!=='ok')process.exit(1)}).catch(()=>process.exit(1));
"""
    )
    subprocess.run(["node", "-"], input=script.encode(), check=True, timeout=20)
    with patch.object(ms, "query", side_effect=mock):
        assert ms.transfer("cli", "session", ms.net_source(kind), uuid="u") == blob
        assert not paths[-1].parent.exists()
    with patch.object(ms, "query", return_value="a\ufffd"):
        try:
            ms.transfer("cli", "session", ms.net_source(kind), uuid="u")
        except ValueError:
            pass
        else:
            raise AssertionError
js = (
    ms.TRANSFER
    + """
const __CLI__={args:{transfer:"out",uuid:"u"}};
const eda={sys_FileSystem:{existsPathInFileSystem:async()=>false,saveFileToFileSystem:async(p,b)=>b.size===30000}};
(async()=>{
 const receipt=await transmit("铜".repeat(10000));
 if(receipt.bytes!==30000||receipt.doc!=="u")throw Error("bad");
 if(await transmit("a".repeat(10000))!=="a".repeat(10000))throw Error("ascii");
})().catch(()=>process.exit(1));
"""
)
subprocess.run(["node", "-"], input=js.encode(), check=True, timeout=20)
print(json.dumps({"passed": True, "roundtrips": 2, "blocked": 2}))
