"""只读查询活动原理图。所有检查均在项目指定的 CLI 会话内执行。"""

from m01 import query


METHODS = {
    "SCH_Document": "waitForAllDocsConsistent",
    "DMT_Schematic": "getCurrentSchematicAllSchematicPagesInfo",
    "SCH_Drc": "check",
}

CHECK = """
const settled = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 10000});
if (!settled.ok) throw new Error('原理图未激活或文档同步未完成');
async function currentPages() {
    const pages = await eda.dmt_Schematic.getCurrentSchematicAllSchematicPagesInfo();
    if (!Array.isArray(pages) || !pages.length) throw new Error('当前原理图无可验证图页');
    return pages.map(p => [p.parentSchematicUuid, p.uuid, p.name]).sort();
}
const before = await currentPages();
const violations = await eda.sch_Drc.check(true, false, true);
if (!Array.isArray(violations)) throw new Error('未收到原生详细检查结果');
const after = await currentPages();
if (JSON.stringify(before) !== JSON.stringify(after)) throw new Error('检查期间图页发生变化');
return {pages: after, violations};
"""


def native_check(client, session, schematic):
    bridge = query(client, "doctor")
    if bridge.get("connected") is not True or bridge.get("versionMatch") is not True:
        raise ValueError("请先复核 EDA 桥接与客户端版本")
    sessions = query(client, "session", "list")
    if not any(s.get("sessionId") == session and s.get("origin") == "cli"
               and s.get("status") == "alive" for s in sessions):
        raise ValueError("指定 CLI 会话未处于活动状态")
    for cls, method in METHODS.items():
        doc = query(client, "doc", "api", "--class-name", cls, "--method-name", method)
        if method not in doc.get("example", ""):
            raise ValueError(f"请复核本机 {cls}.{method} 签名")
        if cls == "SCH_Drc" and "check(true, false, true)" not in doc["example"]:
            raise ValueError("请复核本机详细检查接口的参数")
    result = query(client, "invoke", "--session", session, "--timeout", "25000", "--code", CHECK)
    expected = sorted([schematic["uuid"], p["uuid"], p["name"]] for p in schematic["pages"])
    if sorted(result["pages"]) != expected:
        raise ValueError("当前激活的原理图或图页集合与本次检查对象不符")
    return result["violations"]
