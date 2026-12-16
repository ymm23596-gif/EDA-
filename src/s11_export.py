"""S11 交换库。以顶视图和器件中心为基准，热过孔另交 PCB 阶段。"""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory



def quote(value):
    return json.dumps(value, ensure_ascii=False)


def symbol(model):
    name = model["mpn"]
    effects = "(effects (font (size 1.27 1.27)))"
    result = ['(kicad_symbol_lib (version 20211014) (generator eda_master)',
              f'  (symbol "{name}" (in_bom yes) (on_board yes)',
              f'    (property "Reference" "U" (id 0) (at 0 7.62 0) {effects})',
              f'    (property "Value" "{name}" (id 1) (at 0 5.08 0) {effects})']
    unit = 0
    for group, pins in model["symbol"].items():
        items = list(pins.items())
        for start in range(0, len(items), 32):
            unit += 1
            subset = items[start:start+32]
            width = max(15.24, max(len(p["name"]) for _,p in subset)*1.5+7.62)
            result.extend([f'    (symbol "{name}_{unit}_1"',
                f'      (rectangle (start 0 2.54) (end {width:g} {-2.54*len(subset):g})'
                ' (stroke (width 0.254) (type default)) (fill (type background)))',
                f'      (text "{group}" (at {width/2:g} 1.27 0) {effects})'])
            for i,(number,pin) in enumerate(subset):
                result.append(f'      (pin {pin["type"]} line (at -5.08 {-2.54*i:g} 0) (length 5.08)'
                              f' (name {quote(pin["name"])} {effects}) (number {quote(number)} {effects}))')
            result.append('    )')
    return "\n".join(result+['  )',')',''])


def footprint(model):
    name, data = model["mpn"], model["footprint"]
    lines = [f'(footprint "{name}" (version 20211014) (generator eda_master)',
             '  (layer "F.Cu") (attr smd)']
    for n,p in data["pads"].items():
        x,y,w,h = (p[k] for k in ("x","y","w","h"))
        layers = '"F.Cu" "F.Mask"' + ('' if p.get("thermal") else ' "F.Paste"')
        shape, extra = "rect", ""
        if "polygon" in p:
            shape = "custom"
            pts = " ".join(f"(xy {a-x:.7f} {b-y:.7f})" for a,b in p["polygon"])
            extra = (' (options (clearance outline) (anchor circle))'
                     f' (primitives (gr_poly (pts {pts}) (width 0) (fill yes)))')
        lines.append(f'  (pad {quote(n)} smd {shape} (at {x:.7f} {y:.7f}) (size {w:.7f} {h:.7f})'
                     f' (layers {layers}){extra})')
    for p in data["windows"]:
        x,y,w,h = (p[k] for k in ("x","y","w","h"))
        lines.append(f'  (fp_rect (start {x-w/2:.7f} {y-h/2:.7f}) (end {x+w/2:.7f} {y+h/2:.7f})'
                     ' (layer "F.Paste") (width 0) (fill solid))')
    return "\n".join(lines+[')',''])


def audit(model, sym, mod):
    from pyparsing import nested_expr, QuotedString
    parser = nested_expr(ignore_expr=QuotedString('"', esc_char="\\"))
    parts, body = [parser.parse_string(s, parse_all=True).as_list()[0] for s in (sym,mod)]
    def entries(block, key):
        return [v for v in block if isinstance(v,list) and v[0]==key]
    def field(block, key):
        return entries(block,key)[0][1]
    actual = {}
    for unit in entries(entries(parts,"symbol")[0],"symbol"):
        for p in entries(unit,"pin"):
            n = field(p,"number")
            if n in actual:
                raise ValueError("符号脚号重复")
            actual[n] = (field(p,"name"),p[1],field(unit,"text"))
    pins = model["data"]["pins"]
    pads = entries(body,"pad")
    if (set(actual) != set(pins) or Counter(p[1] for p in pads) != Counter(pins.keys())
            or len(entries(body,"fp_rect")) != len(model["footprint"]["windows"])):
        raise ValueError("导出后三方编号、数量或钢网窗口不符")
    for pad in pads:
        expected = model["footprint"]["pads"][pad[1]]
        dims = entries(pad,"at")[0][1:]+entries(pad,"size")[0][1:]
        if len(dims)!=4 or any(abs(float(v)-expected[k])>1e-7 for v,k in zip(dims,("x","y","w","h"))):
            raise ValueError("焊盘位置或尺寸不符")
    table = ["# S11 逐脚抽检表", "", "脚号 | 手册名 | 符号名 | 类型 | 功能框 | 焊盘号 | 默认 | AF | 重映射 | 来源",
             "---|---|---|---|---|---|---|---|---|---"]
    for n,p in pins.items():
        if actual[n] != (p["name"],p["type"],p["group"]):
            raise ValueError("导出名称、类型或分框不符 "+n)
        af = " / ".join(f"{k}={v}" for k,v in p["af"].items())
        table.append(" | ".join(v.replace("|","&#124;") for v in
            (n,p["name"],*actual[n],n,p["default"],af,p["remap"],p["source"])))
    return "\n".join(table)+"\n"


def export(model, folder):
    from s11 import crosscheck
    crosscheck(model)
    name = model["mpn"]
    sym, mod = symbol(model), footprint(model)
    table = audit(model,sym,mod)
    files = {name+".kicad_sym":sym, name+".kicad_mod":mod, "抽检表.md":table,
             "Library.json":json.dumps(model, ensure_ascii=False, indent=2, allow_nan=False)+"\n"}
    folder.parent.mkdir(parents=True, exist_ok=True)
    if folder.exists():
        if any((folder/key).read_text(encoding="utf8") != value for key,value in files.items()):
            raise ValueError("已生成的同版文件发生变化，保留现场")
        return
    with TemporaryDirectory(dir=folder.parent) as temp:
        path = Path(temp)/"verified"
        path.mkdir()
        for k,v in files.items():
            (path/k).write_text(v, encoding="utf8", newline="\n")
        path.rename(folder)
