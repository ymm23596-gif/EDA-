"""S11 图示、抽取、交换文件和模拟编辑器回写回归。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0,str(ROOT/"src"))
from m02 import read_json
from m10 import digest
import s11
import s11_export as exchange
import s11_rules as rules

# 在 Node 中执行生产路径的同一段 JavaScript，替换 eda 接口，不连接编辑器。
ENGINE = """
const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
let current=input.current, saves=0;
const eda={
 dmt_SelectControl:{getCurrentDocumentInfo:async()=>({uuid:'demo'})},
 dmt_Pcb:{getCurrentPcbInfo:async()=>({uuid:'demo',parentProjectUuid:'project'})},
 pcb_Drc:{
  getCurrentRuleConfiguration:async()=>current,
  overwriteCurrentRuleConfiguration:async config=>{current={...current,config};return true;},
  check:async(strict,ui,verbose)=>strict&&!ui&&!verbose
 },
 pcb_Document:{save:async()=>++saves!==1||!input.fail}
};
(async()=>{
SCRIPT
})().then(result=>console.log(JSON.stringify({result,current,saves})));
"""


def run():
    spec, review = [read_json(CASE/k) for k in ("spec.json","review.json")]
    model = s11.validate(spec,review)
    pins = model["data"]["pins"]
    fp = model["footprint"]
    assert len(pins)==len(fp["pads"])==101 and len(fp["windows"])==16 and len(fp["vias"])==9
    assert pins["3"]["af"]=={"AF0":"UART3","AF1":"TIM3"}
    assert pins["3"]["default"]=="GPIO" and pins["3"]["remap"]=="MAP=1"
    for i, (side,first,last) in enumerate((("L",1,25),("B",26,50),("R",51,75),("T",76,100))):
        for number in range(first,last+1):
            p = pins[str(number)]
            assert (side,number-first)==(p["side"],p["index"])
            if p["group"]=="IO":
                assert p["name"]=="P"+str(number) and p["af"]["AF1"]=="TIM"+str(number)
    assert abs(fp["land"]["Zmax"]-16.70620192)<1e-7
    assert abs(fp["land"]["Gmin"]-13.78786797)<1e-7
    assert abs(fp["land"]["Xmax"]-.26273618)<1e-7
    exchange.export(model,CASE/"generated"/digest(model))
    expected = {n:p["name"] for n,p in pins.items()}
    types = {n:p["type"] for n,p in pins.items()}
    part = dict(mpn=model["mpn"],package=model["package"],category="MCU",needs_library=True,
                pins=dict(datasheet=expected,symbol=expected,pads=list(fp["pads"])))
    assert s11.required(part) and s11.required({"irregular_pad":True})
    rec = dict(datasheet_types=types,symbol_types=types,sources={"用户PDF":{"revision":"A"}},
               s11={k:str((CASE/f).relative_to(ROOT)) for k,f in (("spec","spec.json"),("review","review.json"))})
    info = s11.reconcile(part,rec,"fixture")
    blocked = []

    def reject(name, func):
        try:
            func()
        except (ValueError,KeyError,IndexError):
            blocked.append(name)
        else:
            raise AssertionError(name)

    reject("手册变化",lambda:s11.extract(dict(spec,sha256="0"*64)))
    reject("AF 漏列",lambda:s11.extract(dict(spec,af_columns=["AF0"])))
    reject("图示不清",lambda:s11.validate(spec,dict(review,unclear=["3"])))
    reject("热孔未填",lambda:s11.footprint(model["data"],dict(spec,thermal=dict(spec["thermal"],filled_capped=False))))
    changed=deepcopy(model)
    changed["symbol"]["IO"]["3"]["name"]="OTHER"
    reject("引脚改名",lambda:s11.crosscheck(changed))
    changed=deepcopy(model)
    changed["footprint"]["pads"].pop("101")
    reject("EP 缺失",lambda:s11.crosscheck(changed))
    sym,mod=exchange.symbol(model),exchange.footprint(model)
    reject("序列化后重号",lambda:exchange.audit(model,sym,mod.replace('(pad "2"', '(pad "1"')))
    reject("编辑器漏脚",lambda:s11.reconcile(dict(part,pins=dict(part["pins"],pads=list(pins)[:-1])),rec,"fixture"))
    source = dict(S11={"X":info},part_codes={"U1":"X"},pin_nets={"U1":{"101":"GND","3":"D+","4":"D-"}},
                  networks={"GND":{"kind":"ground"},"D+":{"pair":"D-"},"D-":{"pair":"D+"}})
    targets = {k:{"target_ohm":90} for k in ("D+","D-")}
    limits = s11.board_limits(source,targets)
    assert limits["U1"]["decouple_mm"]==1.6
    targets["D+"]["target_ohm"]=100
    reject("差分阻抗变化",lambda:s11.board_limits(source,targets))
    board = dict(source,S11=limits,parts={"U1":{"pads":{"101":[10,20]}}},native_positions={"U1":[0,0,1,90]})
    routes = {"GND":{"vias":[dict(xy=[10+v["x"],20+v["y"]],drill_mm=v["drill"],
                    pad_mm=v["diameter"],filled_capped=True) for v in fp["vias"]]}}
    s11.check_arrays(board,routes)
    routes["GND"]["vias"].pop()
    reject("热过孔漏布",lambda:s11.check_arrays(board,routes))
    poly = {"pins":{"1":{"side":"XY","index":0}},
            "dimensions":{"a":0,"b":1,"c":.6}}
    outline = {"1":[["a","a"],["b","a"],["b","c"],["c","b"],["a","b"]]}
    polygon = s11.footprint(poly,dict(spec,polygons=outline))
    assert len(polygon["pads"]["1"]["polygon"])==5
    assert "gr_poly" in exchange.footprint(dict(model,footprint=polygon))

    sch = dict(data_kind="project",review_ready=True,fingerprint="S",handoff={"proposal_id":"A","S11":{"X":info}})
    state = dict(schematic=sch,requirements_baseline=["TEST"],selection=dict(confirmed_id="A"))
    maps = [dict(code="X",key=k,path=["sim",k],unit=rules.UNITS[k],scope="TEST",drc_evidence="MOCK")
            for k in model["rules"]]
    req = dict(pcb_uuid="demo",project_uuid="project",pcb_file="mock",fingerprint="S",mappings=maps)
    current = {"uuid":"demo","rules":{"config":{"sim":dict.fromkeys(model["rules"],0),"unchanged":True}},
               "netRules":[]}
    original = deepcopy(current)
    reject("缺少原生字段", lambda:rules.target({"X":info},{},maps))
    reject("缺少映射", lambda:rules.target({"X":info},current["rules"]["config"],maps[:-1]))
    with TemporaryDirectory(dir=CASE) as temp:
        root = Path(temp)
        def snapshot(*args):
            return json.dumps(current["rules"],sort_keys=True).encode("utf8")

        def read(*args):
            return {"readback":deepcopy(current)}

        def cli(client,cmd,*args):
            if cmd=="doc":
                names={"overwriteCurrentRuleConfiguration":["ruleConfiguration"], "save":[],
                       "check":["strict","userInterface","includeVerboseError"]}[args[-1]]
                return {"params":[{"name":k} for k in names],"returns":{"type":"boolean"}}
            assert cmd=="invoke" and args[-2]=="--code-file"
            script = Path(args[-1]).read_text(encoding="utf8")
            proc = subprocess.run(["node","-e",ENGINE.replace("SCRIPT",script)],check=True,
                input=json.dumps(dict(current=current["rules"],fail=fail)),encoding="utf8",capture_output=True,timeout=10)
            output = json.loads(proc.stdout)
            current["rules"] = output["current"]
            assert output["saves"] == (2 if fail else 1)
            return output["result"]

        with patch.object(rules,"active_source",snapshot),patch.object(rules,"readback",read),patch("m01.query",cli):
            token = rules.process(state,req,"S")["approval"]
            reject("确认失效",lambda:rules.process(state,req,"S","wrong",folder=root))
            fail=True
            reject("保存失败恢复",lambda:rules.process(state,req,"S",token,folder=root/"fail"))
            assert current==original
            fail=False
            receipt = rules.process(state,req,"S",token,folder=root/"ok")
            assert receipt["verified"] and receipt["drc_passed"]
            assert (root/"ok"/token/"before.source").is_file() and receipt["source_sha256"]
            assert current["rules"]["config"]==dict(sim=model["rules"],unchanged=True)
            current["rules"]["config"]["sim"]["diff_ohm"]=99
            reject("DRC 规则漂移",lambda:rules.verify(sch,"demo",receipt,read()))
    return {"来源":"虚构 PDF 与 Node 模拟编辑器，未写入真实工程",
            "三方数量":[len(pins),sum(map(len,model["symbol"].values())),len(fp["pads"])],
            "钢网开窗":len(fp["windows"]),"热过孔":len(fp["vias"]),"IPC尺寸":fp["land"],
            "原生写回模拟":receipt["verified"],"失败拦截":blocked}


if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
