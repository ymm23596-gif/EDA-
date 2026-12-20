"""单题决策。只返回本题的结果，不保存会话级自动选择开关。"""

import sys

ALIASES = ("随便", "我不知道", "我不清楚")
WARNING = "由 AI 根据现有约束决定，最终成品可能不理想。仅本题有效，下一题仍会询问。"
OPTION = "随便（我不知道 / 我不清楚）· " + WARNING


def delegated(answer):
    return isinstance(answer, str) and answer.strip() in (*ALIASES, OPTION)


def options(items):
    """保留现有选项的字母编号，把委托项放在其它之前。"""
    result = list(items)
    if OPTION not in result:
        i = next((i for i, value in enumerate(result) if "其它" in value), len(result))
        result.insert(i, OPTION)
    return result


def resolve(answer, pick, reason):
    if not delegated(answer):
        return answer
    print(f"已选择随便。{WARNING} 本次采用「{pick}」，{reason}。", file=sys.stderr)
    return pick


def decorate(question):
    key = "other_options" if "other_options" in question else "options"
    question[key] = options(question[key])
    question["delegated_pick"] = question.get("recommended") or question[key][0]
    return question


def ask(question, items, pick, reason, *, read=input):
    """对话层单题入口。每次都重新收集回答，允许自定义内容。"""
    if pick not in items or not reason.strip():
        raise ValueError("本题需提供可执行的推荐方案和依据")
    print(question, file=sys.stderr)
    for i, value in enumerate(options(items), 1):
        print(i, value, file=sys.stderr)
    reply = read().strip()
    if not reply:
        raise ValueError("未选择，等待用户决定")
    choices = options(items)
    if reply.isdecimal() and 1 <= int(reply) <= len(choices):
        reply = choices[int(reply) - 1]
    return resolve(reply, pick, reason)
