"""S12 只重接移动焊盘的单层直线末段，保持其余走线、层号、过孔不变。"""
from copy import deepcopy
from math import dist, isfinite


def need(ok, text):
    if not ok:
        raise ValueError("S12 " + text)


def candidates(a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    d = min(abs(dx),abs(dy))
    if not d or abs(abs(dx)-abs(dy)) < 1e-8:
        yield [a,b]
    else:
        x,y = (d if dx>0 else -d), (d if dy>0 else -d)
        yield [a,[a[0]+x,a[1]+y],b]
        yield [a,[b[0]-x,b[1]-y],b]


def reroute(base, moved):
    from shapely.geometry import box, Point, LineString
    routes = deepcopy(base["routes"])
    zone = box(*base["region"])
    clearance = base["clearance_mm"]
    need(isfinite(clearance) and clearance>0, "未确认线距")
    keepouts = [box(*r) for r in base["keepouts"]]
    changes = []
    for move in moved:
        net, old, new = move["net"], move["old_xy"], move["new_xy"]
        if old == new or net is None:
            continue
        need(net not in base["locked_nets"], net+" 为锁定网络")
        source = base["routes"][net]
        touched = [t for t in source["tracks"] if old in (t["a"],t["b"])]
        need(len(touched)==1 and not any(v["xy"]==old for v in source["vias"]),
             net+" 不是单一末段，请人工核对分支或孔")
        t = touched[0]
        need(not t.get("angle") and not t.get("locked") and t in routes[net]["tracks"],
             net+" 弧线、锁定或两端同时变化，暂停重布")
        target = t["b"] if t["a"]==old else t["a"]
        radius = t["width"]/2
        need(radius>0 and target!=new and zone.covers(LineString([old,target]).buffer(radius)),
             net+" 原走线超出授权区域")
        obstacles = list(keepouts)
        for other,route in routes.items():
            if other==net:
                continue
            for segment in route["tracks"]:
                if segment["layer"] == t["layer"]:
                    need(not segment.get("angle"), "同层含弧线，需人工复核几何")
                    obstacles.append(LineString([segment["a"],segment["b"]]).buffer(segment["width"]/2))
            obstacles += [Point(v["xy"]).buffer(v["pad_mm"]/2) for v in route["vias"]]
        segments = []
        for points in candidates(new,target):
            candidate = LineString(points).buffer(radius)
            if not zone.covers(candidate) or any(candidate.distance(o)<clearance for o in obstacles):
                continue
            segments = [dict(t,a=a,b=b) for a,b in zip(points,points[1:])]
            break
        need(segments, net+" 受限区域内无合规直线或 45° 接法")
        route = routes[net]["tracks"]
        index = route.index(t)
        route[index:index+1] = segments
        changes.append({"net":net, "old":t, "new":segments, "pin":move["ref"]+"."+move["new"],
                        "before_mm":dist(old,target), "after_mm":sum(dist(s["a"],s["b"]) for s in segments)})
    return routes, changes


def native_operations(editor, source, data, current):
    """M14 事务内只修改精确匹配的末段，额外折点仅增加一条线。"""
    from m01 import query
    from m07_eda import verify_geometry
    patch = source["S12"]
    need(data["routes"]==patch["routes"], "实际目标走线与已确认 ECO 不同")
    try:
        verify_geometry(current, source, data)
        return []
    except ValueError:
        verify_geometry(current, source, dict(data,routes=patch["original_routes"]))
    for cls, name, count in (("PCB_PrimitiveLine","modify",2),("PCB_PrimitiveLine","get",1),
                             ("PCB_PrimitiveLine","create",7),("IPCB_PrimitiveLine","getState_PrimitiveLock",0),
                             ("IPCB_PrimitiveLine","getState_PrimitiveId",0)):
        doc = query(editor.args.client,"doc","api","--class-name",cls,"--method-name",name)
        need(doc.get("returns") and sum(bool(p["required"]) for p in doc["params"])<=count<=len(doc["params"]),
             "需复核 "+cls+"."+name)
    c = data["registration"]
    scale = c["mm_per_unit"]

    def line(net,t):
        x,y = c["origin"]
        return [net,c["layer_ids"][t["layer"]-1],
                x+t["a"][0]/scale,y+c["y_sign"]*t["a"][1]/scale,
                x+t["b"][0]/scale,y+c["y_sign"]*t["b"][1]/scale,t["width"]/scale]

    ops = []
    for change in patch["changes"]:
        net = change["net"]
        head,*tail = change["new"]
        ops.append(dict(kind="reconnect",old=line(net,change["old"]),args=line(net,head)))
        ops.extend(dict(kind="line",args=line(net,t)) for t in tail)
    need(ops, "没有可重接的走线")
    return ops
