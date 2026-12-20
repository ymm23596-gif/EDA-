"""EDA 智绘大师的模型与宿主入口。无参数只显示帮助，默认不联网。"""

import argparse
import json
import sys
import time

from model_api import PROVIDERS, endpoint, send
from model_bench import challenge, receipt
from model_tools import MODULES, answer, decode, prompt, run_tool


def provider_id(name):
    value = name.lower()
    return {
        "chatgpt": "openai",
        "anthropic": "claude",
        "千问": "qwen",
        "混元": "hunyuan",
        "智谱清言": "glm",
        "豆包": "doubao",
        "stepfun": "step-5",
        "step5": "step-5",
        "spacebunny": "space-bunny",
        "小米": "mimo",
    }.get(value, value)


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def stdin():
    text = sys.stdin.read(500001)
    if len(text) > 500000:
        raise ValueError("输入超过 50 万字符")
    return text.lstrip("\ufeff")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subs = parser.add_subparsers(dest="command")
    subs.add_parser("list", help="列出平台和密钥变量名")
    subs.add_parser("sample", help="向任意对话助手出示这组公开样例")
    subs.add_parser("accept", help="从标准输入核对宿主的 JSON 方案")
    subs.add_parser("local", help="从标准输入接收工具名和参数，仅在内存中执行")
    for name in ("prompt", "ask", "bench", "grade"):
        p = subs.add_parser(
            name,
            help={
                "prompt": "生成助手提示",
                "ask": "发送脱敏问题",
                "bench": "运行公开 API 样例",
                "grade": "核对宿主样例回答",
            }[name],
            allow_abbrev=False,
        )
        if name in ("prompt", "ask"):
            p.add_argument("module", choices=MODULES)
            p.add_argument("question", nargs="?", help="省略则从标准输入读取")
        if name != "prompt":
            p.add_argument(
                "--provider", type=provider_id, choices=PROVIDERS, required=True
            )
            p.add_argument(
                "--model", required=True, help="实际模型 ID，宿主填写模型版本"
            )
            if name == "grade":
                p.add_argument("--host", required=True)
            else:
                p.add_argument("--base", help="仅 custom，含 API 版本的基址")
                p.add_argument(
                    "--send",
                    action="store_true",
                    help="将预览的公开题或脱敏问题发送给指定服务",
                )
    a = parser.parse_args()
    cmd = a.command
    if cmd is None:
        parser.print_help()
    elif cmd == "list":
        emit(
            {
                k: {
                    "平台": v.name,
                    "环境变量": v.key or "无需",
                    "地址": v.url or "由 --base 指定",
                }
                for k, v in PROVIDERS.items()
            }
        )
    elif cmd == "sample":
        print(challenge())
    elif cmd == "accept":
        emit(answer(stdin()))
    elif cmd == "local":
        data = decode(stdin())
        if not isinstance(data, dict) or set(data) != {"tool", "arguments"}:
            raise ValueError("需要 tool 和 arguments")
        emit(run_tool(data["tool"], data["arguments"]))
    elif cmd == "grade":
        result = receipt(stdin(), a.provider, a.model, host=a.host)
        emit(result)
        return 0 if result["passed"] else 1
    else:
        msg = challenge() if cmd == "bench" else prompt(a.module, a.question or stdin())
        if cmd == "prompt":
            print(msg)
            return 0
        url = endpoint(a.provider, a.model, a.base)
        if not a.send:
            emit(
                {
                    "status": "仅预览，确认内容已脱敏后加 --send",
                    "to": url,
                    "model": a.model,
                    "prompt": msg,
                }
            )
            return 0
        started = time.monotonic()
        text, reported = send(a.provider, a.model, msg, a.base)
        ms = round((time.monotonic() - started) * 1000)
        try:
            if cmd == "bench":
                result = receipt(text, a.provider, a.model, reported, elapsed=ms)
                emit(result)
                return 0 if result["passed"] else 1
            emit(
                {
                    "provider": a.provider,
                    "requested": a.model,
                    "reported": reported,
                    "elapsed_ms": ms,
                    **answer(text),
                }
            )
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
            RecursionError,
        ):
            raise ValueError(
                "模型返回内容未通过结构或工具校验，未执行写入。请检查模型是否支持按题输出 JSON"
            ) from None
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ) as exc:
        print(
            "未完成。"
            + (str(exc) if isinstance(exc, ValueError) else "输入无效或本地环境异常"),
            file=sys.stderr,
        )
        raise SystemExit(2)
