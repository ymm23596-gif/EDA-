"""模型接入。仅走用户指定的一个平台，不扫描配置文件，不跨域跟随重定向。"""

import http.client
import json
import os
import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import controller


@dataclass(frozen=True)
class Provider:
    name: str
    key: str
    url: str
    protocol: str = "chat"


PROVIDERS = {
    "openai": Provider(
        "OpenAI / ChatGPT",
        "OPENAI_API_KEY",
        "https://api.openai.com/v1/responses",
        "responses",
    ),
    "claude": Provider(
        "Anthropic / Claude",
        "ANTHROPIC_API_KEY",
        "https://api.anthropic.com/v1/messages",
        "messages",
    ),
    "gemini": Provider(
        "Google / Gemini",
        "GEMINI_API_KEY",
        "https://generativelanguage.googleapis.com/v1beta/models/",
        "gemini",
    ),
    "deepseek": Provider(
        "DeepSeek", "DEEPSEEK_API_KEY", "https://api.deepseek.com/chat/completions"
    ),
    "kimi": Provider(
        "月之暗面 / Kimi",
        "MOONSHOT_API_KEY",
        "https://api.moonshot.cn/v1/chat/completions",
    ),
    "qwen": Provider(
        "阿里云 / 千问",
        "DASHSCOPE_API_KEY",
        "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
    ),
    "minimax": Provider(
        "MiniMax", "MINIMAX_API_KEY", "https://api.minimaxi.com/v1/chat/completions"
    ),
    "glm": Provider(
        "智谱 / GLM",
        "ZHIPUAI_API_KEY",
        "https://open.bigmodel.cn/api/paas/v4/chat/completions",
    ),
    "hunyuan": Provider(
        "腾讯 / 混元",
        "HUNYUAN_API_KEY",
        "https://api.hunyuan.cloud.tencent.com/v1/chat/completions",
    ),
    "doubao": Provider(
        "字节 / 豆包",
        "ARK_API_KEY",
        "https://ark.cn-beijing.volces.com/api/v3/chat/completions",
    ),
    "mimo": Provider(
        "小米 / MiMo", "MIMO_API_KEY", "https://api.xiaomimimo.com/v1/chat/completions"
    ),
    "step-5": Provider(
        "阶跃星辰 / Step 5",
        "STEP_API_KEY",
        "https://api.stepfun.com/v1/chat/completions",
    ),
    "space-bunny": Provider(
        "Space Bunny Alpha（独立第三方服务，归入 MiniMax）",
        "SPACE_BUNNY_API_KEY",
        "https://spacebunny.app/api/v1/chat/completions",
    ),
    "teleai": Provider(
        "中国电信 / 星辰 MaaS",
        "TELEAI_API_KEY",
        "https://api-maas.teleai.com.cn/v1/chat/completions",
    ),
    "ollama": Provider("本机 Ollama", "", "http://127.0.0.1:11434/v1/chat/completions"),
    "custom": Provider("兼容 Chat Completions 的自定义服务", "EDA_CUSTOM_KEY", ""),
}
LIMIT = 2_000_000


def identifier(v):
    if (
        not isinstance(v, str)
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._:/@+-]{0,159}", v)
        or ".." in v
    ):
        raise ValueError("请提供平台的模型 ID 或版本号")
    return v


class ModelError(ValueError):
    """可面向用户展示的错误，不包含远端原文、请求正文或令牌。"""

    def __init__(self, code, hint):
        super().__init__(hint)
        self.code = code


def endpoint(provider, model, base=None):
    spec = PROVIDERS[provider]
    model = identifier(model)
    if provider == "custom":
        if (
            not isinstance(base, str)
            or not re.fullmatch(
                r"https?://[a-zA-Z0-9.\-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~-]*)*", base
            )
            or ".." in base
        ):
            raise ValueError(
                "请填写服务基址或完整的对话接口地址，不能带账号、密钥、查询参数"
            )
        u = urlsplit(base)
        if (
            not u.hostname
            or u.port == 0
            or (u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"))
        ):
            raise ValueError("仅本机可使用 HTTP，其它服务须使用 HTTPS")
        url = base.rstrip("/")
        if url.endswith("/chat/completions"):
            return url
        return url + "/chat/completions"
    if base is not None:
        raise ValueError("内置平台不允许改地址，其他区域请使用 custom 和独立凭据")
    if spec.protocol == "gemini":
        return (
            spec.url
            + quote(identifier(model.removeprefix("models/")), safe="")
            + ":generateContent"
        )
    return spec.url


def credential(provider, base=None, *, session=None):
    spec = PROVIDERS[provider]
    key = os.environ.get(spec.key, "") if spec.key else ""
    if session is not None:
        # 桌面输入只授权这一地址的一次调用，不改动进程环境。
        target, key = session
        if (not spec.key or target != endpoint(provider, "check", base)
                or not isinstance(key, str) or not key):
            raise ModelError("key_scope", "请在选定平台和地址后重新填写本次密钥")
    if not key and spec.key and provider != "custom":
        raise ModelError(
            "missing_key", "请在本机配置环境变量 " + spec.key + "，勿把密钥发到对话中"
        )
    if key and not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ModelError("invalid_key", "密钥含空格、换行或无效字符")
    if key and provider == "custom" and session is None:
        bound = os.getenv("EDA_CUSTOM_BASE")
        if not bound or endpoint(provider, "check", bound) != endpoint(
            provider, "check", base
        ):
            raise ModelError(
                "key_scope",
                "自定义密钥仅可发往 EDA_CUSTOM_BASE 指定的地址。无鉴权的本地服务请清除 EDA_CUSTOM_KEY",
            )
    return key


def readiness(provider, base=None):
    try:
        if provider == "custom" and not base:
            return {
                "ready": False,
                "code": "missing_base",
                "hint": "请用 --base 指定地址",
            }
        endpoint(provider, "check", base)
        credential(provider, base)
        return {"ready": True, "code": "configured", "hint": "本机配置可用，尚未连接"}
    except ModelError as exc:
        return {"ready": False, "code": exc.code, "hint": str(exc)}
    except ValueError:
        return {
            "ready": False,
            "code": "address",
            "hint": "检查自定义地址或密钥绑定地址",
        }


def payload(spec, model, prompt, key):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    messages = [{"role": "user", "content": prompt}]
    if spec.protocol == "gemini":
        headers["x-goog-api-key"] = key
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
    elif spec.protocol == "messages":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        body = {"model": model, "messages": messages, "max_tokens": 4096}
    else:
        if key:
            headers["Authorization"] = "Bearer " + key
        if spec.protocol == "responses":
            body = {"model": model, "input": prompt, "store": False}
        else:
            body = {"model": model, "messages": messages, "stream": False}
    return headers, json.dumps(body, ensure_ascii=False).encode()


def parse_reply(protocol, data):
    if not isinstance(data, dict) or data.get("error"):
        raise ModelError("rejected", "平台返回错误，请检查模型权限、额度和请求参数")
    reported = data.get("model")

    def complete(valid):
        if not valid:
            raise ModelError(
                "incomplete", "答复中断、被拒绝或包含额外的工具调用，请核对模型输出设置"
            )

    def blocks(items, kind):
        complete(
            isinstance(items, list)
            and all(
                p["type"] in (kind, "thinking", "redacted_thinking", "reasoning")
                for p in items
            )
        )
        return "".join(p["text"] for p in items if p["type"] == kind)

    if protocol == "responses":
        complete(data.get("status") == "completed")
        parts = []
        for output in data["output"]:
            if output["type"] == "reasoning":
                continue
            complete(
                output["type"] == "message"
                and output.get("status", "completed") == "completed"
            )
            parts.append(blocks(output["content"], "output_text"))
        text = "".join(parts)
    elif protocol == "messages":
        complete(data.get("stop_reason") in ("end_turn", "stop_sequence"))
        text = blocks(data["content"], "text")
    elif protocol == "gemini":
        reported = data.get("modelVersion")
        complete(len(data["candidates"]) == 1)
        candidate = data["candidates"][0]
        complete(candidate.get("finishReason") == "STOP")
        parts = candidate["content"]["parts"]
        complete(all("functionCall" not in p for p in parts))
        text = "".join(p["text"] for p in parts if not p.get("thought"))
    else:
        complete(len(data["choices"]) == 1)
        choice = data["choices"][0]
        message = choice["message"]
        complete(
            choice.get("finish_reason") in ("stop", "end_turn")
            and not any(
                message.get(key) for key in ("tool_calls", "function_call", "refusal")
            )
        )
        content = message["content"]
        text = blocks(content, "text") if isinstance(content, list) else content
    if not isinstance(text, str) or len(text) > 100000:
        raise ModelError("format", "没有可用的文本答复")
    text = text.lstrip("\ufeff").strip()
    while text.startswith("<think>") and "</think>" in text:
        text = text.partition("</think>")[2].strip()
    if not text or "<think>" in text or "</think>" in text:
        raise ModelError("format", "缺少完整正文")
    return text, identifier(reported) if reported else None


def send(provider, model, prompt, base=None, *, timeout=90, session=None):
    spec = PROVIDERS[provider]
    url = urlsplit(endpoint(provider, model, base))
    key = credential(provider, base, session=session)
    headers, body = payload(spec, model, prompt, key)
    connection = (
        http.client.HTTPSConnection
        if url.scheme == "https"
        else http.client.HTTPConnection
    )
    conn = connection(url.hostname, url.port, timeout=timeout)
    try:
        conn.request("POST", url.path, body=body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            why = {
                400: "核对请求参数",
                401: "核对密钥与区域",
                403: "核对模型权限",
                404: "核对地址与模型 ID",
                429: "触发限流，请稍后再试",
            }.get(response.status, "未重定向或重试")
            raise ModelError(
                "http_" + str(response.status),
                f"模型请求失败 HTTP {response.status}，{why}",
            )
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ModelError("size", "响应过大，已丢弃")
        try:
            text, reported = parse_reply(spec.protocol, controller.loads(raw))
            if key and (key.encode() in raw or key in text or key in (reported or "")):
                raise ModelError("secret", "响应中含凭据，已丢弃")
            return text, reported
        except ModelError:
            raise
        except (
            ValueError,
            TypeError,
            AttributeError,
            IndexError,
            KeyError,
            RecursionError,
        ):
            raise ModelError("format", "接口响应格式不符或无可用正文") from None
    except TimeoutError:
        raise ModelError("timeout", "连接或读取超时，未自动重发") from None
    except (OSError, http.client.HTTPException):
        raise ModelError(
            "connection", "连接中断，请核对服务地址、网络及证书，未自动重发"
        ) from None
    finally:
        conn.close()
