"""Turn the model's Markdown into safe HTML.

Everything is escaped first, then a small set of Markdown is turned back into
tags: paragraphs, headings, bullet and numbered lists, bold, italics, code and
links. Links may only go to our own pages (/...) or to http(s) addresses.
"""
import html
import re

_LINK = re.compile(r"\[([^\]\n]{1,200})\]\(([^)\s]{1,500})\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])")
_CODE = re.compile(r"`([^`\n]+)`")
_BULLET = re.compile(r"^\s*[-*•]\s+(.*)$")
_NUMBER = re.compile(r"^\s*\d{1,2}[.)]\s+(.*)$")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*)$")


def _link(match):
    text, url = match.group(1), match.group(2)
    raw = html.unescape(url)
    if raw.startswith("/") and not raw.startswith("//"):
        return f'<a href="{url}">{text}</a>'
    if raw.startswith(("https://", "http://")):
        return f'<a href="{url}" target="_blank" rel="noopener nofollow">{text}</a>'
    return text


def _inline(text):
    codes = []

    def keep_code(match):
        codes.append(f"<code>{match.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = _CODE.sub(keep_code, text)
    text = _LINK.sub(_link, text)
    text = _BOLD.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", text)
    text = _ITALIC.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)


def to_html(markdown):
    lines = html.escape(markdown or "").replace("\r\n", "\n").split("\n")
    out, para, items, kind = [], [], [], None

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(_inline(line.strip()) for line in para) + "</p>")
            para.clear()

    def flush_list():
        nonlocal kind
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{kind}>")
            items.clear()
        kind = None

    for line in lines:
        bullet, number, heading = _BULLET.match(line), _NUMBER.match(line), _HEADING.match(line)
        if not line.strip():
            flush_para()
            flush_list()
        elif heading:
            flush_para()
            flush_list()
            out.append(f'<p class="ls-md-h"><strong>{_inline(heading.group(1).strip("* "))}</strong></p>')
        elif bullet or number:
            flush_para()
            wanted = "ul" if bullet else "ol"
            if kind and kind != wanted:
                flush_list()
            kind = wanted
            items.append((bullet or number).group(1).strip())
        elif items and line.startswith(("  ", "\t")):
            items[-1] += " " + line.strip()
        else:
            flush_list()
            para.append(line)
    flush_para()
    flush_list()
    return "".join(out)
