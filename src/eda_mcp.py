"""EDA 智绘大师只读 MCP。使用每份本地仓库的独立令牌，只通过标准输入输出通信。"""

import argparse
import json
import os
import secrets
import sys

import controller
from model_bench import challenge, grade
from model_tools import MODULES, ROOT, TOOLS, VERSION, module_text, obj, run_tool
from review_copy import plain, workspace

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
LIMIT = 512 * 1024
KEY = "EDA_MCP_TOKEN"
CATALOG = {
    "module": (
        "查询指定模块的公开规范。M00 为规划纪律摘要，不读取工程",
        {"code": "string"},
    ),
    **TOOLS,
    "sample": ("取公开兼容性测试题，不包含答案", {}),
    "grade": ("用本地规则核对该题的答案，不证明模型身份", {"answer": "object"}),
}


def client_file(root):
    return workspace(root) / "eda-mcp.local.json"


def create_config(root=ROOT):
    path = client_file(root)
    config = {
        "mcpServers": {
            "eda-master": {
                "command": sys.executable,
                "args": ["-B", "-X", "utf8", str(root / "src/eda_mcp.py")],
                "env": {KEY: secrets.token_hex(32)},
            }
        }
    }
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w", encoding="utf8"
    ) as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    return path


def authorized(root=ROOT):
    path = client_file(root)
    try:
        if plain(path).st_nlink != 1:
            return False
        token = controller.read_json(path)["mcpServers"]["eda-master"]["env"][KEY]
        return (
            isinstance(token, str)
            and len(token) == 64
            and secrets.compare_digest(token, os.getenv(KEY, ""))
        )
    except (ValueError, TypeError, KeyError, OSError):
        return False


def schemas():
    result = []
    for name, (description, fields) in CATALOG.items():
        props = {k: {"type": v} for k, v in fields.items()}
        if name == "module":
            props["code"]["enum"] = list(MODULES)
        if name == "wiring":
            props["parts"]["items"] = {"type": "object"}
        result.append(
            {
                "name": "eda_" + name,
                "description": description,
                "inputSchema": {
                    "type": "object",
                    "properties": props,
                    "required": list(props),
                    "additionalProperties": False,
                },
                "annotations": {
                    "readOnlyHint": True,
                    "openWorldHint": False,
                    "destructiveHint": False,
                },
            }
        )
    return result


def call(name, args):
    if (
        not isinstance(name, str)
        or not name.startswith("eda_")
        or name[4:] not in CATALOG
    ):
        raise ValueError("未开放的工具")
    name = name[4:]
    obj(args, CATALOG[name][1])
    if name == "module":
        return module_text(args["code"])
    if name == "sample":
        return challenge()
    if name == "grade":
        return grade(json.dumps(args["answer"], ensure_ascii=False))
    return run_tool(name, args)


def dispatch(req, state):
    if (
        not isinstance(req, dict)
        or req.get("jsonrpc") != "2.0"
        or not isinstance(req.get("method"), str)
        or type(req.get("id", 0)) not in (str, int)
    ):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "无效请求"},
        }
    method = req["method"]
    params = req.get("params", {})
    if "id" not in req:
        if method == "notifications/initialized" and state.get("phase") == "starting":
            state["phase"] = "ready"
        return None
    base = {"jsonrpc": "2.0", "id": req["id"]}

    def error(code, message):
        return {**base, "error": {"code": code, "message": message}}

    if not isinstance(params, dict):
        return error(-32602, "参数无效")
    if method == "ping":
        result = {}
    elif method == "initialize" and not state:
        v = params.get("protocolVersion")
        if not isinstance(v, str):
            return error(-32602, "缺少协议版本")
        state["phase"] = "starting"
        result = {
            "protocolVersion": v if v in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "eda-master", "version": VERSION},
        }
    elif state.get("phase") != "ready":
        return error(-32002, "须先完成初始化")
    elif method == "tools/list":
        result = {"tools": schemas()}
    elif method == "tools/call":
        try:
            data = call(params.get("name"), params.get("arguments", {}))
            text = (
                data
                if isinstance(data, str)
                else json.dumps(data, ensure_ascii=False, allow_nan=False)
            )
            if len(text) > LIMIT:
                raise ValueError("结果过大")
            result = {"content": [{"type": "text", "text": text}], "isError": False}
        except (
            KeyError,
            TypeError,
            AttributeError,
            ValueError,
            OSError,
            OverflowError,
            RecursionError,
        ):
            result = {
                "isError": True,
                "content": [
                    {
                        "type": "text",
                        "text": "请核对工具名、字段类型、数量、位号和单位。未写工程。",
                    }
                ],
            }
    else:
        return error(-32601, "未开放的方法")
    return {**base, "result": result}


def serve():
    state = {}
    while True:
        line = sys.stdin.buffer.readline(LIMIT + 1)
        if not line:
            return 0
        if len(line) > LIMIT or not authorized():
            return 2
        try:
            response = dispatch(controller.loads(line), state)
        except (ValueError, RecursionError):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "JSON 无效"},
            }
        if response is not None:
            print(json.dumps(response, ensure_ascii=True, allow_nan=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--config", action="store_true", help="首次生成本机配置，不显示令牌"
    )
    if parser.parse_args().config:
        try:
            create_config()
        except FileExistsError:
            raise SystemExit("已有 .local/eda-mcp.local.json，未覆盖")
        print(
            "本机配置已写入 .local/eda-mcp.local.json，仅导入受信任的本地宿主，禁止上传或粘贴到对话。"
        )
    elif not authorized():
        raise SystemExit("请使用本机 MCP 配置启动，令牌无效")
    else:
        raise SystemExit(serve())
