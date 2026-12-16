"""单文件手册，目录、打印版和校验均由同一组事实产生。"""

from collections import Counter, defaultdict
from html import escape
from html.parser import HTMLParser

from m18_facts import locations

CSS = """
*{box-sizing:border-box}body{margin:0;color:#142f43;background:#f1f5f7;font:15px/1.65 "Microsoft YaHei","Noto Sans CJK SC",sans-serif;overflow-wrap:anywhere}
nav{position:fixed;left:0;top:0;height:100vh;width:265px;overflow:auto;background:#102f43;color:white;padding:22px}
nav a{display:block;color:#e9fcff;text-decoration:none;padding:4px 0}nav a:hover,nav a:focus{color:#67e7cd;text-decoration:underline}
nav .l1{font-weight:bold;border-top:1px solid #426577;margin-top:10px;padding-top:12px}nav .l2{padding-left:13px;color:#80ddca}nav .l3{padding-left:27px}
main{margin-left:265px;max-width:1020px;padding:32px}header,section,article,aside{padding:22px 28px;margin:0 0 18px;background:white;border:1px solid #dae5ea}
header{border-top:5px solid #00776c}strong{font-size:26px}h1,h2,h3,p{margin:5px 0 10px}h1{font-size:25px}h2{font-size:20px}h3{font-size:17px}
a,small,b{color:#006b64}small{font-size:13px}em{color:#884917;font-style:normal}aside{border-left:4px solid #da963e}
table{border-collapse:collapse;width:100%;table-layout:fixed}td,th{padding:6px 9px;text-align:left;vertical-align:top;border-bottom:1px solid #dbe6e8}th{width:22%;background:#eff6f6}
.loc{font-size:13px;background:#f1f7f7;padding:9px 12px}summary{cursor:pointer}input{accent-color:#00776c}
#easy:checked~main .pro,#pro:checked~main .easy{display:none}input,label{position:relative;left:290px;top:14px;cursor:pointer}
@media(max-width:650px){nav{width:135px;padding:9px;font-size:12px}main{margin-left:135px;padding:22px 6px}section,article,header,aside{padding:9px}input,label{left:139px}}
@page{size:A4;margin:16mm 15mm;@bottom-center{content:counter(page);font-size:9pt}}
.mast,.brief{display:none}
h3{font-size:23px;color:#006b64}
.trail{font-size:12px;color:#466070;border-top:2px solid #008376;padding-top:8px}
.pro>p,.easy>p{margin:10px 0 3px;border-left:3px solid #008376;padding-left:8px}
nav .note{color:#ffcd86}
@media print{
.mast{display:block;padding:8mm 0 4mm;border-top:4pt solid #00776c}
.mast strong{font-size:21pt}
nav{font-size:11pt}nav .l1{border-top:1px solid #bdd7d6!important;padding-top:8pt!important}
header{display:none}
.large .long,.large .trail,.large .domain .loc,.large .index .loc{display:none}
.large .index h2,.large .index h3,.large .index small,.large .brief{display:inline;font-size:8pt;margin:0 4pt 0 0}
.large .index th,.large .index td{font-size:7.8pt;padding:0.2pt 2pt;line-height:1.12}
.large .domain{padding:0}
.large .domain h1{font-size:13pt;margin:0}
.large .domain small{font-size:9pt}
.large .index th{width:auto}
.large .domain .brief{display:block;margin:0 0 3pt}
.large .index .brief{display:inline}
.large .index .band{background:#e9f6f3;padding:2pt}
.large .index .band h2{font-size:10pt}
body{font-size:10pt;background:white;line-height:1.42}nav{position:static;color:#142f43;background:white;width:auto;height:auto;overflow:visible;padding:0;break-after:page}
nav a,nav .l2{color:#006b64;line-height:1.35;padding-top:1px;padding-bottom:1px}nav .l1{border:none;margin-top:6px}
main{margin:0;padding:0;max-width:none}header,section,article,aside{margin:0;padding:3mm 0;border:0}article,.large .domain{break-before:page}
.compact section .loc br{display:none}
.compact section .loc b:not(:first-child){margin-left:10pt}
.compact section p{margin:2pt 0}
.compact article{padding:1mm 0}
.compact article th,.compact article td{padding:1.5pt 4pt}
.compact .identity tr{display:inline}
.compact .identity th,.compact .identity td{display:inline-block;width:auto}
.compact .identity table,.compact .identity tbody{display:block}
.compact .identity{margin:3pt 0}
aside{break-inside:avoid;border-top:2pt solid #a66526}
.compact .domain,.compact .branch{padding:1mm 0;break-inside:avoid}
.compact .domain h1,.compact .branch h2{display:inline;font-size:11pt;margin-right:6pt}
.compact .loc{padding:3pt 5pt;margin:2pt 0;font-size:8.3pt}
.compact section+article{break-before:auto}
.compact article{break-inside:avoid}
.compact article+section{break-before:page}
article h3{display:inline;font-size:16pt;margin-right:12pt}
.trail{margin:0 0 3pt}
.large article .trail{display:block}
.large article{font-size:9.3pt;line-height:1.3}
.large article th,.large article td{padding:1.5pt 4pt}
.large .index h3,.large .index small{line-height:1.05;font-size:7.6pt}
.large .domain .index .brief{display:inline}
h1{font-size:16pt}h2,h3,strong{font-size:13pt}small,.loc{font-size:9pt}th,td{padding:2.1pt 5pt}tr{break-inside:avoid}
input,label{display:none}main .pro,main .easy{display:block!important}nav,header,section,article,aside{overflow:visible}
nav{display:block}body{display:block}nav .note{color:#884917}
}
"""
WARNING = "本手册仅为说明文档，不构成装配指令"
BOOKMARKS = "@media print{nav a::after{content:leader('.') target-counter(attr(href), page)}h1{bookmark-level:1}h2{bookmark-level:2}h3{bookmark-level:3}}"
BROWSER = "浏览器打印版保留内部跳转，无书签树。"


def e(s):
    return escape(str(s))


def table(rows):
    return (
        "<table>"
        + "".join(
            f"<tr><th>{e(label)}</th><td>{e(value or '待确认')}</td></tr>" for label, value in rows
        )
        + "</table>"
    )


def loc(parts):
    return (
        '<p class="loc">'
        + "<br>".join(f"<b>{k}</b>　{e(v)}" for k, v in locations(parts).items())
        + "</p>"
    )


def detail(p, offline):
    ref = p["ref"]
    b = p["bom"]
    body = table(
        [
            ("位号", ref),
            ("型号", b["model"]),
            ("封装", b["package"]),
            ("BOM 行数量", b["qty"]),
            ("该行位号", b["label"]),
        ]
    )
    body = '<div class="identity">' + body + "</div>"
    if offline:
        return body
    notes = p["note"]
    peers = [
        f"{pin} → {net} → " + ("、".join(f"{r}.{n}" for r, n in others) or "对端待确认")
        for pin, net, others in p["links"]
    ]
    effect = notes.get("effect") or "待确认"
    if p["grade"] == "可选":
        effect += "（" + str(notes.get("feature")) + "，本产品不要求此功能）"
    body += table(
        [
            ("所属支路", p["path"]),
            ("引脚与网络", "；".join(peers)),
            ("重要性", p["grade"] + " · " + effect),
        ]
    )
    for key, label in (("easy", "入门版"), ("pro", "工程师版")):
        d = notes.get(key, {})
        fields = [
            ("本板作用", " ".join(d.get("role", []))),
            ("不装 · 功能", d.get("function")),
            ("不装 · 调试", d.get("debug")),
            ("不装 · 量产测试", d.get("test")),
        ]
        if key == "pro":
            fields.extend([("计算依据", d.get("basis")), ("手册页码", d.get("page"))])
        body += f'<div class="{key}"><p><b>{label}</b></p>' + table(fields) + "</div>"
    return body + table(
        [
            ("可替换", notes.get("replace")),
            ("型号与注意事项", notes.get("limits")),
            ("证据", "网表 " + "、".join(f"{ref}.{pin} = {net}" for pin, net, _ in p["links"])),
            ("待确认", "；".join(p["pending"]) or "无已知待确认项"),
        ]
    )


class Inspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.refs = []
        self.headings = {}
        self.current = None
        self.primary = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            name = a["id"]
            self.ids[name] = self.ids.get(name, 0) + 1
            if tag in ("h1", "h2", "h3"):
                self.current = name
                self.headings[name] = ""
        if "data-primary" in a:
            self.primary.append(a["data-primary"])
        if tag == "a":
            self.refs.append(a["href"][1:])

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3"):
            self.current = None

    def handle_data(self, value):
        if self.current:
            self.headings[self.current] += value


def branch_checks(name, items):
    # 支路可由器件和网络两侧交替遍历，不能用相同的章节名代替连通证据。
    nets = defaultdict(set)
    links = {}
    for p in items:
        ref = p["ref"]
        links[ref] = {net for _, net, others in p["links"] if others}
        for net in links[ref]:
            nets[net].add(ref)
    todo = [items[0]["ref"]]
    visited = set()
    while todo:
        ref = todo.pop()
        if ref in visited:
            continue
        visited.add(ref)
        for net in links[ref]:
            todo.extend(nets.pop(net, set()) - visited)
    if visited != set(links):
        return [name + " · 支路端点不连通，请复核 " + "、".join(sorted(set(links) - visited))]
    return []


def brief_loc(members):
    data = locations(members)
    # 汇总行保留四个定位字段，逐件坐标在紧随其后的位号行中。
    if len(members) > 1:
        data["器件级"] = "见各位号定位列" + (
            "，位置未知项待核" if "位置未知" in data["器件级"] else ""
        )
    return '<span class="brief">' + e(" · ".join(k + " " + v for k, v in data.items())) + "</span>"


def render(title, parts, issues, offline, engine, stamp):
    large = len(parts) > 60
    groups = defaultdict(lambda: defaultdict(list))
    ids = {ref: f"c{i}" for i, ref in enumerate(parts)}
    for p in parts.values():
        groups[p["domain"][0]][p["branch"][0]].append(p)
    nav = []
    body = []
    expected = {}
    missing = []
    branches_pending = []

    def heading(level, key, name, source, members):
        expected[key] = name
        if any("位置未知" in s for s in locations(members).values()):
            missing.append(name + " · 位置未知，请核对页码、方位、图框、跨页及器件位置")
        nav.append(f'<a class="l{level}" href="#{key}">{e(name)}</a>')
        return (
            f'<h{level} id="{key}">{e(name)}</h{level}><small>名称来源 · {e(source)}</small>'
            + loc(members)
        )

    for i, (domain, branches) in enumerate(groups.items()):
        members = [p for branch in branches.values() for p in branch]
        included = members + [p for p in parts.values() if domain in p["cross"]]
        body.append(
            '<section class="domain">'
            + heading(1, f"d{i}", domain, members[0]["domain"][1], included)
        )
        for p in parts.values():
            if domain in p["cross"]:
                body.append(
                    f'<p>跨域 · <a href="#{ids[p["ref"]]}">{e(p["ref"])}</a>　主模块 {e(p["domain"][0])}</p>'
                )
        specials = []
        if large:
            body.append(
                brief_loc(included)
                + '<table class="index"><colgroup><col style="width:18%"><col style="width:32%"><col style="width:50%"></colgroup>'
            )
        else:
            body.append("</section>")
        for j, (branch, items) in enumerate(branches.items()):
            branches_pending.extend(branch_checks(branch, items))
            title2 = heading(2, f"b{i}-{j}", branch, items[0]["branch"][1], items)
            if large:
                body.append(
                    '<tr><td class="band" colspan="3">' + title2 + brief_loc(items) + "</td></tr>"
                )
            else:
                body.append('<section class="branch">' + title2 + "</section>")
            for p in items:
                ref = p["ref"]
                single = not large or (
                    p["uncertain"] if offline else p["grade"] in ("待确认", "可选")
                )
                title3 = heading(3, ids[ref], ref, "网表" if p["links"] else "仅 BOM，待确认", [p])
                cross = (
                    "<p>跨域 · 主模块 " + e(domain) + "　另见 " + e("、".join(p["cross"])) + "</p>"
                    if p["cross"]
                    else ""
                )
                if large:
                    b = p["bom"]
                    summary = e(
                        " / ".join(
                            [b["model"], b["package"], "数量 " + b["qty"]]
                            + ([] if offline else [p["grade"]])
                        )
                    )
                    info = locations([p])
                    position = e(
                        " · ".join(
                            [
                                info["器件级"],
                                info["图框"],
                                "跨页"
                                if "（跨页）" in info["跨页"]
                                else "同页"
                                if "（同页）" in info["跨页"]
                                else "位置未知",
                            ]
                        )
                    )
                    if single:
                        body.append(
                            f'<tr><th><a href="#{ids[ref]}">{e(ref)} · 详页</a></th><td>{summary}</td><td>{position}</td></tr>'
                        )
                    else:
                        name, where = title3.split('<p class="loc">', 1)
                        body.append(
                            f'<tr data-primary="{e(ref)}"><th>{name}</th><td>{summary}</td><td>{position}</td></tr>'
                        )
                        body.append(
                            '<tr class="long"><td colspan="3"><p class="loc">'
                            + where
                            + cross
                            + detail(p, offline)
                            + "</td></tr>"
                        )
                        continue
                article = (
                    f'<article data-primary="{e(ref)}"><p class="trail">{e(domain)}　/　{e(branch)}</p>'
                    + title3
                    + cross
                    + detail(p, offline)
                    + "</article>"
                )
                (specials if large else body).append(article)
        if large:
            body.append("</table></section>")
            body.extend(specials)
    mode = (
        "离线版 · 仅列 BOM 归类与位置，无 AI 解释"
        if offline
        else "入门版与工程师版共用同一份网表。打印时包含两版。"
    )
    if large:
        mode = (
            "离线版 · 仅列 BOM 归类与位置。" if offline else "入门版与工程师版共用同一份网表。"
        ) + "打印时按域汇总，逐件说明见同名 HTML。"
    if stamp.endswith("合成案例"):
        mode = "合成案例 · 器件、手册和工况仅用于演示。" + mode
    notice = BROWSER if engine == "browser" else ""
    toggle = (
        ""
        if offline
        else '<input id="easy" type="radio" name="view" checked><label for="easy">入门版</label> <input id="pro" type="radio" name="view"><label for="pro">工程师版</label>'
    )
    glossary = "BOM 是元件清单，封装指器件外形和焊点布局。"
    if not offline:
        glossary += "引脚是器件接线端，网名标识相连的导线，对端是同一导线另一头的器件和接线端。箭头表示连接关系，不代表电流方向。可选仅为分级，最终由设计者决定。"
    intro = (
        '<nav><div class="mast"><strong>'
        + e(title)
        + "</strong><p>"
        + e(stamp)
        + " · "
        + str(len(parts))
        + " 个位号</p><p>"
        + mode
        + "</p><p>"
        + glossary
        + "</p></div><p>"
        + WARNING
        + '</p><p class="note">'
        + notice
        + '</p><b style="color:inherit">目录</b>'
        + "".join(nav)
        + '<a href="#pending">待确认清单</a></nav>'
    )
    start = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'
        + e(title)
        + "</title><style>"
        + CSS
        + (BOOKMARKS if engine == "weasyprint" else "")
        + "</style><body>"
        + intro
        + toggle
        + '<main class="'
        + ("large" if large else "compact")
        + '"><header><strong>'
        + e(title)
        + "</strong><p><em>"
        + WARNING
        + "</em></p><p>"
        + e(stamp)
        + " · "
        + str(len(parts))
        + " 个位号</p><p>"
        + mode
        + "</p><p>"
        + glossary
        + "</p></header>"
    )
    draft = start + "".join(body)
    parser = Inspector()
    parser.feed(draft)
    checks = missing + issues + branches_pending
    for key, name in expected.items():
        if parser.headings.get(key) != name:
            checks.append(name + " · 目录原词不一致")
    counts = Counter(parser.primary)
    for ref, p in parts.items():
        for site in p["sites"]:
            for key in ("domain", "branch"):
                if site[key] and site[key] != p[key][0]:
                    checks.append(ref + " · 原词不一致，原图为 " + site[key])
        if not any(peers for _, _, peers in p["links"]):
            checks.append(ref + " · 支路无可追溯端点")
        if counts[ref] != 1:
            checks.append(ref + " · 主模块归属异常")
        checks.extend(ref + " · " + msg for msg in p["pending"])
    checks = list(dict.fromkeys(checks))
    final = (
        draft
        + '<aside id="pending"><strong>待确认清单</strong>'
        + ("".join("<p>" + e(s) + "</p>" for s in checks) or "<p>未发现缺项</p>")
        + "</aside></main></body></html>"
    )
    parser = Inspector()
    parser.feed(final)
    if any(parser.ids.get(k) != 1 for k in parser.refs) or Counter(parser.primary) != Counter(
        parts.keys()
    ):
        raise ValueError("目录跳转或主归属校验失败")
    return final, checks
