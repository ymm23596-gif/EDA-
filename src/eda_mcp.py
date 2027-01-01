"""EDA 智绘大师只读 MCP。使用每份本地仓库的独立令牌，只通过标准输入输出通信。"""

import argparse
import json
import os
import secrets
import sys
from pathlib import Path

import controller
from model_bench import challenge, grade
from model_tools import MODULES, ROOT, TOOLS, VERSION, obj, run_tool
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
    local=workspace(root)
    # 独立桌面运行时有自己的配置，不覆盖已有宿主的解释器或令牌。
    if Path(sys.executable).parent == local / "desktop/runtime":
        return local / "eda-mcp.desktop.json"
    return local / "eda-mcp.local.json"


def interpreter():
    # 双击启动时是 pythonw，stdio 服务需要与它同一环境的控制台解释器。
    exe = Path(sys.executable)
    return str(exe.with_name("python.exe") if exe.name.lower()=="pythonw.exe" else exe)


def create_config(root=ROOT):
    path = client_file(root)
    config = {
        "mcpServers": {
            "eda-master": {
                "command": interpreter(),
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
        if name=="engineering":
            from project_limits import schema
            props["limits"]=schema()
            props["baseline"]={"type":"object","required":["revision","checks"],
                "additionalProperties":False,"properties":dict(props)}
        if name == "module":
            props["code"]["enum"] = list(MODULES)
        if name == "workbench":
            from workbench import NAMES, input_schema
            props["tools"].update(items={"type":"string","enum":list(NAMES)},
                                  uniqueItems=True,minItems=1,maxItems=len(NAMES))
            props["data"].update(properties=input_schema(),
                                 additionalProperties=False,minProperties=1)
            props["baseline"]={"type":"object","properties":dict(props),"additionalProperties":False,"required":list(fields)}
            props["view"]={"type":"string","enum":["full","summary","attention","changes"]}
        if name == "wiring":
            props["parts"]["items"] = {"type": "object"}
        result.append(
            {
                "name": "eda_" + name,
                "description": description,
                "inputSchema": {
                    "type": "object",
                    "properties": props,
                    "required": list(fields),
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
    if name in ("engineering","workbench"):
        return run_tool(name,args)
    obj(args, CATALOG[name][1])
    if name == "module":
        from model_tools import task_module
        return task_module(args["code"])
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
            if len(text.encode("utf8")) > LIMIT:
                result={"isError":True,"content":[{"type":"text","text":"结果超过 512 KiB。请缩小检查范围，或用工作台 summary 查看摘要。"}]}
                return {**base,"result":result}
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


def check_stdio(root=ROOT):
    """使用当前程序和固定参数验证本地握手，绝不执行配置文件中的命令。"""
    import re
    import subprocess
    from pathlib import Path

    path = client_file(root)
    if plain(path).st_nlink != 1:
        raise ValueError("本机配置异常")
    row = controller.read_json(path)["mcpServers"]["eda-master"]
    args = ["-B", "-X", "utf8", str(root / "src/eda_mcp.py")]
    token = row["env"][KEY]
    if (
        Path(row["command"]).resolve() != Path(interpreter()).resolve()
        or row["args"] != args
        or not re.fullmatch("[0-9a-f]{64}", token)
    ):
        raise ValueError("请使用创建配置时的 Python 和仓库路径")
    calls = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOLS[0],
                "capabilities": {},
                "clientInfo": {"name": "eda-check", "version": VERSION},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {
            "id": 3,
            "method": "tools/call",
            "params": {"name": "eda_styles", "arguments": {}},
        },
    ]
    wire = "".join(json.dumps({"jsonrpc": "2.0", **c}) + "\n" for c in calls)
    env = {
        k: os.environ[k]
        for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "PATH", "LANG")
        if k in os.environ
    }
    env[KEY] = token
    proc = subprocess.run(
        [interpreter(), *args],
        input=wire.encode(),
        env=env,
        capture_output=True,
        timeout=15,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
        check=False,
        cwd=root,
    )
    if proc.returncode or token.encode() in proc.stdout + proc.stderr:
        raise ValueError("服务检查失败")
    rows = [controller.loads(line) for line in proc.stdout.splitlines()]
    if [r["id"] for r in rows] != [1, 2, 3]:
        raise ValueError("握手顺序异常")
    init, listed, called = [r["result"] for r in rows]
    if (
        init["protocolVersion"] != PROTOCOLS[0]
        or init["serverInfo"]["version"] != VERSION
        or listed["tools"] != schemas()
        or called["isError"]
        or controller.loads(called["content"][0]["text"]) != run_tool("styles", {})
    ):
        raise ValueError("协议、工具或读回不一致")
    return {
        "passed": True,
        "version": VERSION,
        "scope": "本机 MCP 子进程，未连接外部助手",
        "protocol": PROTOCOLS[0],
        "tools": len(CATALOG),
        "sample": "eda_styles",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--check", action="store_true", help="本机验证握手、列出工具并回读画法"
    )
    options.add_argument(
        "--config", action="store_true", help="首次生成本机配置，不显示令牌"
    )
    args = parser.parse_args()
    if args.check:
        import subprocess

        try:
            print(json.dumps(check_stdio(), ensure_ascii=False))
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            OSError,
            subprocess.SubprocessError,
        ):
            raise SystemExit(
                "本机握手检查失败，请核对配置、Python 路径和令牌。首次使用请先运行 --config。"
            ) from None
    elif args.config:
        try:
            create_config()
        except FileExistsError:
            raise SystemExit(f"已有 .local/{client_file(ROOT).name}，未覆盖")
        print(
            f"本机配置已写入 .local/{client_file(ROOT).name}，仅导入受信任的本地宿主，禁止上传或粘贴到对话。"
        )
    elif not authorized():
        raise SystemExit("请使用本机 MCP 配置启动，令牌无效")
    else:
        raise SystemExit(serve())
