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


def endpoint(provider, model, base=None):
    spec = PROVIDERS[provider]
    model = identifier(model)
    if provider == "custom":
        if (
            not base
            or not re.fullmatch(
                r"https?://[a-zA-Z0-9.\-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~-]*)*", base
            )
            or ".." in base
        ):
            raise ValueError("自定义入口须为完整 API 基址，不能带账号、密钥、查询参数")
        u = urlsplit(base)
        if (
            not u.hostname
            or u.port == 0
            or (u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"))
        ):
            raise ValueError("仅本机可使用 HTTP，其它服务须使用 HTTPS")
        return base.rstrip("/") + "/chat/completions"
    if base is not None:
        raise ValueError("内置平台不允许改地址，其他区域请使用 custom 和独立凭据")
    if spec.protocol == "gemini":
        return (
            spec.url
            + quote(identifier(model.removeprefix("models/")), safe="")
            + ":generateContent"
        )
    return spec.url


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
        raise ValueError("接口没有返回可用结果")
    reported = data.get("model")
    if protocol == "responses":
        if data.get("status") != "completed":
            raise ValueError("模型响应未完成")
        text = "".join(
            p["text"]
            for o in data["output"]
            if o["type"] == "message"
            for p in o["content"]
            if p["type"] == "output_text"
        )
    elif protocol == "messages":
        if data.get("stop_reason") not in ("end_turn", "stop_sequence"):
            raise ValueError("模型未正常结束")
        text = "".join(p["text"] for p in data["content"] if p["type"] == "text")
    elif protocol == "gemini":
        reported = data.get("modelVersion")
        candidate = data["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("模型未正常结束")
        text = "".join(
            p["text"] for p in candidate["content"]["parts"] if not p.get("thought")
        )
    else:
        choice = data["choices"][0]
        if choice.get("finish_reason") not in ("stop", "end_turn", None) or choice[
            "message"
        ].get("tool_calls"):
            raise ValueError("模型返回不完整或包含未请求的工具调用")
        text = choice["message"]["content"]
    if not isinstance(text, str) or not text.strip() or len(text) > 100000:
        raise ValueError("没有可用的文本答复")
    # 部分兼容服务把推理过程内联到 content。只保留正文。
    text = re.sub(r"^\s*<think>.*?</think>\s*", "", text, flags=re.DOTALL).strip()
    if not text or "<think>" in text or "</think>" in text:
        raise ValueError("缺少完整正文")
    return text, identifier(reported) if reported else None


def send(provider, model, prompt, base=None):
    spec = PROVIDERS[provider]
    url = urlsplit(endpoint(provider, model, base))
    key = os.environ.get(spec.key, "") if spec.key else ""
    if not key and spec.key and provider != "custom":
        raise ValueError(
            "尚未配置环境变量 " + spec.key + "，请在本机配置，勿将密钥发送到对话"
        )
    if key and not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ValueError("密钥含空格、换行或无效字符")
    headers, body = payload(spec, model, prompt, key)
    connection = (
        http.client.HTTPSConnection
        if url.scheme == "https"
        else http.client.HTTPConnection
    )
    conn = connection(url.hostname, url.port, timeout=90)
    try:
        conn.request("POST", url.path, body=body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            why = {
                401: "核对密钥与区域",
                403: "核对模型权限",
                404: "核对地址与模型 ID",
                429: "稍后重试",
            }.get(response.status, "未重定向或重试")
            raise ValueError(f"模型请求失败 HTTP {response.status}，{why}")
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT or (key and key.encode() in raw):
            raise ValueError("响应过大或包含凭据，已丢弃")
        try:
            return parse_reply(spec.protocol, controller.loads(raw))
        except (
            ValueError,
            TypeError,
            AttributeError,
            IndexError,
            KeyError,
            RecursionError,
        ):
            raise ValueError("接口响应格式不符、被截断或无可用正文") from None
    except (OSError, http.client.HTTPException):
        raise ValueError("连接中断，请核对服务地址、网络及证书，未自动重发") from None
    finally:
        conn.close()
