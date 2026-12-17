import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import m11_source
from m09_eda import DRC_DETAIL
from m18_facts import net_map


def run():
    raw = "PROTEL NETLIST 2.0\r\n(\r\nDATA\r\nJ-A-1 HDR-1 Passive\r\nU1-2 TEST-A-2 Input\r\n)\n(\nGND\nU1-3\n)"
    assert net_map(raw) == {"J-A": {"1": "DATA"}, "U1": {"2": "DATA", "3": "GND"}}
    for suffix in ("U1-2 DEMO-2 Input", "bad", "-1"):
        try:
            net_map(raw + "\n(\nERR\n" + suffix + "\n)")
        except ValueError:
            continue
        raise AssertionError(suffix)
    js = (
        DRC_DETAIL
        + """
const a={errorType:'Connection Error'}, b={ruleName:'Common'};
const group={count:2,list:[{count:2,list:[a,b]}]};
const result=drcDetails([group,a]);
if(result.length!==3||result[1]!==b||drcDetails([]).length!==0)throw Error('detail');
for(const entry of [null,{}, {list:[]}, {...group,count:1},{list:'wrong'}]){
 let stop=false;
 try{drcDetails([entry])}catch{stop=true}
 if(!stop)throw Error('expected failure');
}
"""
    )
    subprocess.run(["node", "-e", js], check=True, timeout=10)
    for same in (False, True):
        with patch.object(m11_source, "query", return_value="source") as query:
            check = m11_source.sources("mock", "P", "P" if same else "S", "b", [dict(uuid="a")])
            assert len(check) == 2
            assert [json.loads(c.args[-1])["allowed"] for c in query.call_args_list] == (
                [["b", "a"]] * 2 if same else [["b"], ["a"]]
            )
    from m11_source import source_digest
    from m11_exports import checked_data
    import io
    from zipfile import ZipFile

    source = '{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"U","client":"A","updateTime":123,"version":"123"}|\nDATA'
    second = source.replace('"A"', '"B"').replace("123", "234")
    assert source_digest(source) == source_digest(second.encode())
    for old, new in [("DATA", "EDIT"), ('"U"', '"X"'), ("PCB", "SCH_PAGE"), ('"123"', '"999"')]:
        assert source_digest(source) != source_digest(source.replace(old, new))
    for name in ("PCB下单必读.txt", "../PCB下单必读.txt", "未确认.GTL"):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr("copper.GTL", "%FSLAX45Y45*%\n%MOMM*%\nM02*")
            archive.writestr("holes.DRL", "M48\nMETRIC,LZ\nM30")
            archive.writestr(name, "test")
        try:
            checked_data("gerber", stream.getvalue())
        except ValueError:
            assert name != "PCB下单必读.txt"
        else:
            assert name == "PCB下单必读.txt"
    return {
        "动态头部复核": True,
        "原生包与异常路径复核": True,
        "来源": "合成结构与模拟会话",
        "端点数": 3,
        "无效网表拦截": 3,
        "展开后明细": 3,
        "异常分组拦截": 5,
        "单窗口与分窗口": True,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
