"""文本清洗。

上传的文字最终会被前端塞进 DOM，所以这里先把"没法渲染的字符"处理掉：
去控制字符（保留换行）、压空行、掐首尾空白。长度上限交给调用方决定，
因为这个函数不该知道"祝福语多少字合适"——那是业务。
"""
from __future__ import annotations

import unicodedata

# 保留 \n；\t 换成空格；其它 Cc 控制字符直接删（\r 也在这里被吃掉）
_KEEP = {"\n"}


def strip_control(value: str) -> str:
    out = []
    for ch in value:
        if ch in _KEEP or ch == " ":
            out.append(ch)
        elif ch == "\t":
            out.append(" ")
        elif unicodedata.category(ch) != "Cc":
            out.append(ch)
    return "".join(out)


def clean(value: str | None) -> str:
    """规范化但**不判空**：空白串清完还是空，由上层决定算不算"有内容"。

    连续 3 个以上换行压成 2 个（留一个空行的呼吸感，又不让人用回车刷墙）。
    """
    text = strip_control(value or "").replace("\r", "").strip()
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text


def has_content(value: str | None) -> bool:
    return bool(clean(value))
