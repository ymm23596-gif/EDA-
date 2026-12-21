"""K22 局部合成数据及 M05 交接验证，不执行设备测试。"""
import json
from copy import deepcopy
from pathlib import Path
import sys

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import m05
from m06_geometry import polygon
import s5


def sample():
    pcb = m05.read_json(CASE.parent / "case-05-m05-stackup/pcb.json")
    sch = m05.read_json(CASE.parent / "case-05-m05-stackup/m04.json")
    sch["handoff"]["process"].update(board_type="rigid-flex", thickness_mm=0.9, layers=6)
    pcb["stack"]["layers"][2:2] = [
        dict(role="SIG", reference=4, copper_mm=0.012),
        dict(role="GND", continuous=True, copper_mm=0.012),
    ]
    pcb["stack"]["layers"][-1]["reference"] = 5
    pcb["stack"]["gaps_mm"] = [0.18, 0.135, 0.106, 0.135, 0.18]
    pcb["s5"] = dict(kind="rigid-flex", foil="RA", coverlay="PI+胶", layers=[3, 4],
                     thickness_mm=0.2, material_ref="模拟", stack_assembly_ref="模拟", impedance_ref="模拟",
                     flex_outline=[10, 0, 30, 20], prepreg="1080", prepreg_mil=3.5,
                     joints=[dict(line=[[x, 0], [x, 20]], transition_mm=3) for x in (10, 30)],
                     bends=[dict(dynamic=True, dynamic_radius_ref="模拟工况与板厂约定", dynamic_min_mm=2.0, radius_mm=2.4, axis_deg=90, outline=[16, 1, 24, 19])],
                     edge_stiffener_ref="模拟", transition_model_ref="模拟", panel_ref="模拟")
    layout = dict(parts={}, holes=[], marks=[[1, 1], [39, 1], [1, 19]],
                  s5=dict(mark_mm=1, inner="cross", outer="circle", alignment_um=-25,
                          mark_ref="模拟", alignment_ref="模拟"))
    routing = dict(routes={}, s5=dict(flex_impedance_ref="模拟", rigid_impedance_ref="模拟",
                                      transition_ref="模拟"))
    for y in (8, 10, 12):
        routing["routes"][str(y)] = dict(tracks=[dict(a=[8, y], b=[32, y], layer=3, width=0.2)],
                                        pads=[dict(ref="J1", pin=str(y), xy=[8, y], width=0.6)], vias=[])
    routing["routes"]["8"]["vias"] = [dict(xy=[11.27, 8], pad_mm=0.5, span=[3, 4], kind="buried")]
    finish = dict(pads={"J1."+str(y): dict(length_mm=1) for y in (8, 10, 12)},
                  copper=[dict(outline=[0, 0, 40, 20], voids=[[15, 0, 25, 20]])],
                  s5=dict.fromkeys("print_support_ref placement_support_ref reflow_support_ref no_pressure_ref".split(), "模拟"))
    return dict(sch=sch, pcb=pcb, layout=layout, routing=routing, finish=finish, release={})


def run(d):
    p = s5.plan(d["sch"]["handoff"], d["pcb"])
    s5.placement(p, d["layout"], polygon([0, 0, 40, 20]))
    s5.routing(p, d["routing"])
    s5.finish(p, d["finish"], d["routing"]["routes"])
    return p["min_radius_mm"], s5.verification(d["release"])


def main():
    d = sample()
    gate = m05.assess(d["sch"], d["pcb"])
    assert gate["review_ready"], gate["issues"]
    assert gate["handoff"]["M07"]["S5"]["min_radius_mm"] == [2.4]
    mins, evidence = run(d)
    assert mins == [2.4] and all(t["status"] == "待实测" for t in evidence.values())
    rejected = []

    def reject(path, val, reason):
        dup = deepcopy(d)
        obj = dup
        *keys, field = path.split(".")
        for key in keys:
            obj = obj[int(key) if isinstance(obj, list) else key]
        obj[field] = val
        try:
            run(dup)
        except ValueError as exc:
            assert reason in str(exc), (path, exc)
            rejected.append(str(exc))
        else:
            raise AssertionError(path)

    reject("pcb.s5", {}, "板型")
    reject("pcb.s5.foil", "ED", "压延铜")
    reject("pcb.s5.prepreg_mil", 3.6, "低流胶")
    reject("pcb.s5.layers", [1, 2], "居中")
    reject("pcb.s5.joints.0.transition_mm", 2.99, "过渡区")
    reject("pcb.s5.bends.0.radius_mm", 2.39, "半径")
    reject("pcb.s5.bends.0.dynamic_radius_ref", "", "dynamic_radius_ref")
    reject("pcb.s5.bends.0.dynamic_min_mm", 3, "半径")
    reject("pcb.stack.layers.2.copper_mm", 0.035, "厚铜")
    reject("pcb.s5.bends.0.outline", [1, 1, 24, 19], "超出")
    reject("layout.s5.alignment_um", 25.1, "对准")
    reject("layout.s5.inner", "circle", "标记")
    reject("layout.s5.mark_mm", 0.99, "标记")
    reject("layout.holes", [dict(center=[20, 10], diameter_mm=1)], "安装孔")
    reject("routing.routes.8.pads.0.xy", [15.8, 9], "焊盘")
    reject("routing.routes.8.vias.0.xy", [20, 9], "过孔")
    reject("routing.routes.8.vias.0.xy", [11.269, 9], "50 mil")
    reject("routing.routes.8.vias.0.kind", "PTH", "pth_exception")
    reject("routing.routes.8.vias.0.span", [1, 3], "埋孔")
    reject("routing.routes.8.tracks.0.b", [18, 18], "垂直")
    reject("routing.routes.8.tracks.0.width", 0.25, "线宽")
    reject("routing.routes.8.tracks.0.layer", 1, "未延伸")
    reject("routing.routes.8.tracks", [dict(a=[8, 7], b=[32, 7], layer=3, width=0.2)], "间距")
    reject("routing.routes.8.tracks", [dict(a=[12, 7], b=[12.2, 7], angle=90, layer=3, width=0.2)], "圆弧")
    reject("finish.copper.0.voids", [], "覆铜")
    reject("routing.routes.8.pads.0.xy", [16.5, 0.6], "焊盘轮廓")
    reject("finish.s5.no_pressure_ref", "", "no_pressure")
    test = dict(cycles=100000, passed=True, open=False, short=False, delamination=False, report_ref="模拟")
    reject("release.s5", {"flex_test": dict(test, cycles=99999)}, "挠曲")
    reject("release.s5", {"flex_test": dict(test, short=True)}, "挠曲")
    reject("release.s5", {"assembled_impedance": dict(passed=False, report_ref="模拟")}, "未通过")
    assert "待核验" in s5.verification({"s5": {"flex_test": test}})["flex_test"]["status"]

    pcb, source = d["pcb"], d["sch"]["handoff"]
    p = pcb["s5"]
    p.update(kind="FPC", layers=[1], joints=[], outer_dielectric_mm=0.188, return_path_ref="模拟",
             flex_outline=[0, 0, 40, 20])
    source["process"].update(board_type="FPC", layers=1, thickness_mm=0.2)
    pcb.update(stack=dict(layers=[dict(role="SIG", copper_mm=0.012)], gaps_mm=[]), vias=[])
    single = s5.plan(source, pcb)
    assert single["min_radius_mm"] == [2.0]
    issues = []
    m05.check_stack(pcb["stack"], source["process"], False, issues, single)
    m05.check_vias(pcb, source, issues, single)
    assert not issues, issues
    m05.check_stack(pcb["stack"], source["process"], True, issues, single)
    assert issues
    p["bends"][0].update(dynamic=False, radius_mm=1.6)
    assert s5.plan(source, pcb)["min_radius_mm"] == [1.6]
    reject("pcb.s5.bends.0.radius_mm", 1.59, "半径")
    p["layers"] = [1, 2, 3, 4]
    source["process"].update(layers=4)
    pcb["stack"]["layers"] *= 4
    p["bends"][0]["radius_mm"] = 4.8
    assert s5.plan(source, pcb)["min_radius_mm"] == [4.8]
    return dict(data_kind="fixture", M05="六层刚挠结合板交接通过", multilayer_mm=4.8, dynamic_mm=[2.0, mins[0]], static_single_mm=1.6,
                tests=evidence, rejected=rejected)


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
