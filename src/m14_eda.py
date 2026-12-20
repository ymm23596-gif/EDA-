"""仅用原生 CLI 读写当前 PCB。更改前保存源码，首项回读通过后才继续。"""

import json
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from m01 import query
from m05_eda import check_session
from m10 import digest
from m11 import jsonfile
from m11_source import source_digest

GUARD = """
async function guard(){
 if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid!==a.uuid) throw Error("目标 PCB 已切换");
}
await guard();
"""
READ = "const value=await eda.sys_FileManager.getDocumentSource(); await guard(); return value;"
RESTORE = """
if (!await eda.sys_FileManager.setDocumentSource(a.source)) throw Error("还原失败");
await guard();
return true;
"""
WRITE = """
for(const op of a.ops) {
 await guard();
 if(op.kind==="move"){
  const api=eda.pcb_PrimitiveComponent;
  const p=(await api.getAll()).find(c=>c.getState_Designator()===op.ref);
  if(!p || p.getState_Layer()!==op.layer || p.getState_PrimitiveLock()) throw Error("器件层或锁不符");
  const id=p.getState_PrimitiveId();
  await api.modify(id,{x:op.x,y:op.y,rotation:op.rotation});
  const c=await api.get(id);
  if(c.getState_X()!==op.x || c.getState_Y()!==op.y ||
     c.getState_Rotation()!==op.rotation || c.getState_Designator()!==op.ref) throw Error("位置回读不符");
 } else if(op.kind==="reconnect"){
  const api=eda.pcb_PrimitiveLine;
  const line=p=>[p.getState_Net(),p.getState_Layer(),p.getState_StartX(),p.getState_StartY(),
                 p.getState_EndX(),p.getState_EndY(),p.getState_LineWidth()];
  const same=(a,b)=>a.every((v,i)=>typeof v==="number"?Math.abs(v-b[i])<1e-6:v===b[i]);
  const matches=(await api.getAll()).filter(p=>same(line(p),op.old));
  if(matches.length!==1 || matches[0].getState_PrimitiveLock()) throw Error("S12 原末段不唯一或已锁定");
  const id=matches[0].getState_PrimitiveId();
  const [net,layer,startX,startY,endX,endY]=op.args;
  await guard();
  await api.modify(id,{startX,startY,endX,endY});
  if(!same(line(await api.get(id)),op.args)) throw Error("S12 末段回读不符");
 } else if(op.kind==="silk"){
  const api=eda.pcb_PrimitiveString;
  const t=await api.get(op.id);
  if(!t || t.getState_PrimitiveLock() || t.getState_Text()!==op.text ||
      ![3,4].includes(t.getState_Layer())) throw Error("丝印目标不符");
  await api.modify(op.id,{x:op.x,y:op.y});
  const actual=await api.get(op.id);
  if(actual.getState_X()!==op.x || actual.getState_Y()!==op.y) throw Error("丝印回读不符");
 } else if(op.kind==="rebuild"){
  const filled=await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
  if(!Array.isArray(filled) || !filled.length) throw Error("覆铜重建无结果");
 } else {
  const via=op.kind==="via";
  const api=via?eda.pcb_PrimitiveVia:eda.pcb_PrimitiveLine;
  const primitive=await api.create(...op.args);
  const p=await api.get(primitive.getState_PrimitiveId());
  const row=via?[p.getState_Net(),p.getState_X(),p.getState_Y(),p.getState_HoleDiameter(),p.getState_Diameter()]:
   [p.getState_Net(),p.getState_Layer(),p.getState_StartX(),p.getState_StartY(),p.getState_EndX(),p.getState_EndY(),p.getState_LineWidth()];
  if(!row.every((v,i)=>typeof v==="number"?Math.abs(v-op.args[i])<1e-6:v===op.args[i])) throw Error("走线回读不符");
 }
}
await guard();
return a.ops.length;
"""


class Editor:
    def __init__(self, args, uuid, folder):
        self.args = args
        self.uuid = uuid
        self.folder = folder
        check_session(args.client, args.session, uuid)

    def invoke(self, code, **params):
        source = (
            "const a="
            + json.dumps(dict(params, uuid=self.uuid), allow_nan=False)
            + ";\n"
            + GUARD
            + code
        )
        with TemporaryDirectory(dir=self.folder) as temp:
            script = Path(temp) / "invoke.js"
            script.write_text(source, encoding="utf8")
            return query(
                self.args.client,
                "invoke",
                "--session",
                self.args.session,
                "--timeout",
                "25000",
                "--code-file",
                str(script),
            )

    def read(self):
        source = self.invoke(READ)
        if not isinstance(source, str) or not source:
            raise ValueError("无法备份当前 PCB")
        return source

    def apply(self, ops):
        if self.invoke(WRITE, ops=ops) != len(ops):
            raise ValueError("未取得逐项回读")

    def restore(self, source):
        if self.invoke(RESTORE, source=source) is not True or source_digest(self.read()) != source_digest(source):
            raise ValueError("回滚需人工复核")


@contextmanager
def transaction(editor, stage, ops, epoch=None):
    import task_mode
    if editor is None:
        yield
        return
    previous = editor.read()
    backup = editor.folder / (stage + "-" + digest(previous) + ".backup.json")
    jsonfile(backup, {"uuid": editor.uuid, "source": previous})
    try:
        if ops:
            task_mode.check(epoch)
            editor.apply(ops[:1])
            if len(ops) > 1:
                task_mode.check(epoch)
                editor.apply(ops[1:])
        yield
    except BaseException as exc:
        # CLI 超时不会终止编辑器中的脚本，必须先隔离仍可能在执行的写入。
        if isinstance(exc, subprocess.TimeoutExpired) or (
            isinstance(exc, subprocess.CalledProcessError)
            and "TIMEOUT" in str(exc.output).upper()
        ):
            raise RuntimeError(
                "CLI 执行状态未知，停止写入，核实会话后用备份恢复"
            ) from exc
        current = editor.read()
        if isinstance(current, (str, bytes)) and isinstance(previous, (str, bytes)):
            changed = source_digest(current) != source_digest(previous)
        else:
            changed = current != previous
        if changed:
            editor.restore(previous)
        raise


def operations(editor, stage, data, upstream):
    if stage == "geometry":
        from m06_eda import positions

        old = positions(editor.args.client, editor.args.session, editor.uuid)
        if upstream["handoff"]["M06"].get("S12") and old!=data["native_positions"]:
            raise ValueError("S12 原布局位置已变化，禁止全板移动")
        ops = []
        for ref, (x, y, layer, rotation) in data["native_positions"].items():
            if old[ref] != [x, y, layer, rotation]:
                ops.append(
                    {
                        "kind": "move",
                        "ref": ref,
                        "x": x,
                        "y": y,
                        "layer": layer,
                        "rotation": rotation,
                    }
                )
        return ops
    if stage == "build":
        if (
            not data["events"]
            or data["events"][0].get("step") != "teardrops"
            or not data["events"][0].get("ok")
        ):
            raise ValueError("需先在 PCB 完成泪滴并取得同版记录")
        return [
            {
                "kind": "silk",
                "id": item["id"],
                "x": item["x"],
                "y": item["y"],
                "text": item["text"],
            }
            for item in data.get("silk_moves", [])
        ] + [{"kind": "rebuild"}]
    from m07_eda import snapshot, verify_geometry

    base = upstream["handoff"]["M07"]
    current = snapshot(editor.args.client, editor.args.session, base)
    if base.get("S12"):
        from s12_routes import native_operations
        return native_operations(editor,base,data,current)
    cfg = data["registration"]
    layers = cfg["layer_ids"]
    raw = current["data"]
    if raw["vias"] or any(t[1] in layers for t in raw["lines"] + raw["arcs"]):
        verify_geometry(current, base, data)
        return []
    scale = cfg["mm_per_unit"]
    if (
        scale <= 0
        or cfg["y_sign"] not in (-1, 1)
        or cfg["angle_sign"] not in (-1, 1)
        or not cfg["ref"]
        or len(layers) != len(base["stack"]["layers"])
    ):
        raise ValueError("配准不完整")

    def point(xy):
        return [
            cfg["origin"][0] + xy[0] / scale,
            cfg["origin"][1] + cfg["y_sign"] * xy[1] / scale,
        ]

    ops = []
    for net in data["order"]:
        route = data["routes"][net]
        for t in route["tracks"]:
            if t.get("angle") or not 1 <= t["layer"] <= len(layers):
                raise ValueError("弧线或层号须在 EDA 先复核")
            ops.append(
                {
                    "kind": "line",
                    "args": [
                        net,
                        layers[t["layer"] - 1],
                        *point(t["a"]),
                        *point(t["b"]),
                        t["width"] / scale,
                    ],
                }
            )
        for via in route["vias"]:
            if via["native_type"] != 0:
                raise ValueError("特殊过孔须人工接力")
            ops.append(
                {
                    "kind": "via",
                    "args": [
                        net,
                        *point(via["xy"]),
                        via["drill_mm"] / scale,
                        via["pad_mm"] / scale,
                    ],
                }
            )
    return ops
