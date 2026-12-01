"""ИИ көмекшінің жауабын қауіпсіз HTML-ге айналдыру (QLabel / QTextBrowser үшін).

Тек **қалың**, «- » тізім, «1. » нөмірлі тізім және абзацтар. Модельдің мәтіні алдымен толық
экрандалады (html.escape) — жауапта <script>, <img>, сілтеме т.б. болса да, ол жай мәтін болып көрінеді.
"""

from __future__ import annotations

import html
import re

_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_BULLET = re.compile(r"^[-*•]\s+(.*)$")
_NUMBERED = re.compile(r"^\d+[.)]\s+(.*)$")
_HEADING = re.compile(r"^#+\s*")


def _inline(text: str) -> str:
    escaped = html.escape(text, quote=True)
    escaped = _BOLD.sub(r"<b>\1</b>", escaped)
    return escaped.replace("**", "")


def to_html(text: str) -> str:
    """Markdown-тың шағын жиынын HTML-ге айналдырады."""
    out: list[str] = []
    list_tag: str | None = None
    for raw in (text or "").replace("\r", "").split("\n"):
        line = raw.strip()
        bullet, numbered = _BULLET.match(line), _NUMBERED.match(line)
        if bullet or numbered:
            tag = "ul" if bullet else "ol"
            if list_tag != tag:
                if list_tag:
                    out.append(f"</{list_tag}>")
                out.append(f'<{tag} style="margin:4px 0 4px -18px;">')
                list_tag = tag
            out.append(f'<li style="margin:2px 0;">{_inline((bullet or numbered).group(1))}</li>')
            continue
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = None
        if line:
            out.append(f'<p style="margin:0 0 6px 0;">{_inline(_HEADING.sub("", line))}</p>')
    if list_tag:
        out.append(f"</{list_tag}>")
    return "".join(out)


def plain(text: str) -> str:
    """Пайдаланушының өз сұрағы — тек экрандалған мәтін, жол ауысулары сақталады."""
    return html.escape(text or "").replace("\n", "<br>")
