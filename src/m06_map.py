"""将同版几何记录渲染为示意图，保留板框比例，不依赖 EDA 截图。"""

from html import escape

from m06_geometry import polygon


def render(layout, result):
    boundary = result["proposal"]["keepouts"]
    outer = polygon(boundary["outline"])
    x0, y0, x1, y1 = outer.bounds
    scale = min(1000/(x1-x0), 620/(y1-y0))

    def project(x, y):
        return 540 + (x-(x0+x1)/2)*scale, 410 - (y-(y0+y1)/2)*scale

    def points(coords):
        return " ".join("%.2f,%.2f" % project(x,y) for x,y in coords)

    def label(x, y, text, size=16, align="middle"):
        out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" '
                   f'text-anchor="{align}">{escape(str(text))}</text>')

    def shape(poly, fill, stroke, width=1):
        out.append(f'<polygon points="{points(poly.exterior.coords)}" fill="{fill}" '
                   f'stroke="{stroke}" stroke-width="{width}"/>')

    def dot(center, radius, color):
        x, y = project(*center)
        out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius:.2f}" '
                   f'fill="{color}" stroke="#213751"/>')

    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="800" '
           'viewBox="0 0 1080 800" font-family="Microsoft YaHei, sans-serif" fill="#18324a">',
           '<rect width="1080" height="800" fill="#f7f9fc"/>']
    kind = "合成案例" if result["data_kind"] == "fixture" else "工程复核"
    label(40, 49, f'M06   /   {kind}   ·   {result["revision"]}', 26, "start")
    label(1040, 49, f'{outer.area:g} mm²   ·   {len(layout["parts"])} 个器件', 18, "end")
    colors = ["#f9e6c9", "#f9d5cc", "#d6e7fc", "#ccebe3", "#e6defb"]
    for i, (name, coords) in enumerate(result["zone_map"].items()):
        zone = polygon(coords)
        shape(zone, colors[i % len(colors)], "#ffffff", 3)
        x, y = project(zone.centroid.x, zone.bounds[3])
        label(x, y+34, f'{name}   {result["metrics"]["zone_pct"][name]:.1f}%', 18)
    shape(outer, "none", "#243d53", 3)
    for area in boundary["areas"]:
        shape(polygon(area["polygon"]), "#ffb2a7", "#b4352e")
    for hole in layout["holes"]:
        dot(hole["center"], scale*hole["diameter_mm"]/2, "#ffffff")
    for mark in layout["marks"]:
        dot(mark, 5, "#27394a")
    for route in result["metrics"]["routes"].values():
        color = "#007a7b" if route["clear"] else "#b12c26"
        out.append(f'<polyline points="{points(route["points"])}" fill="none" '
                   f'stroke="{color}" stroke-width="3" stroke-dasharray="6 3"/>')
    for ref, part in layout["parts"].items():
        body = polygon(part["body"])
        shape(body, "#304761", "#172f42")
        if part["role"] == "antenna":
            x, y = project(body.centroid.x, polygon(part["keepout"]).bounds[3])
            label(x, y-8, ref, 14)
        else:
            x, y = project(body.centroid.x, body.bounds[1])
            label(x, y+19, ref, 14)
    for pad in layout["test_points"]:
        dot(pad["center"], scale*pad["diameter_mm"]/2, "#ffdd57")
    label(40, 764, "深蓝  器件     /     红框  局部禁布区     /     虚线  候选路径     /     黄色  测试点", 16, "start")
    label(1040, 764, "几何示意图  ·  待对照原生预览", 16, "end")
    return "\n".join(out + ["</svg>"])
