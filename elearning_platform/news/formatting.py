"""A small, safe text format for articles.

Everything the author types is HTML-escaped first, then a few markers are
turned into HTML, so an article can never inject scripts:

    ## Heading            ### Smaller heading
    - item / * item       1. numbered item
    > quote               ---  (divider)
    **bold**  *italic*    [link text](https://…)
    ![caption](https://…image.jpg)   on its own line: an image
    Blank line = new paragraph. Bare https:// links become clickable.
"""
import re

from django.utils.html import escape
from django.utils.safestring import mark_safe

_URL = r"https?://[^\s<>()\"']+"
_IMAGE_LINE = re.compile(r"^!\[([^\]]*)\]\((" + _URL + r")\)$")
_LINK = re.compile(r"\[([^\]]+)\]\((" + _URL + r")\)")
_BARE = re.compile(r"(?<![\"=>])(" + _URL + r")")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)")


def _inline(text):
    text = escape(text)
    links = []

    def keep(match):
        links.append(f'<a href="{match.group(2)}" target="_blank" rel="noopener">{match.group(1)}</a>')
        return f"\x00{len(links) - 1}\x00"

    def keep_bare(match):
        links.append(f'<a href="{match.group(1)}" target="_blank" rel="noopener">{match.group(1)}</a>')
        return f"\x00{len(links) - 1}\x00"

    text = _LINK.sub(keep, text)
    text = _BARE.sub(keep_bare, text)
    text = _BOLD.sub(r"<strong>\1</strong>", text)
    text = _ITALIC.sub(r"<em>\1</em>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: links[int(m.group(1))], text)


def render_article(source):
    lines = (source or "").replace("\r\n", "\n").split("\n")
    out, para, items, list_tag = [], [], [], None

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(_inline(line) for line in para) + "</p>")
            para.clear()

    def flush_list():
        nonlocal list_tag
        if items:
            out.append(f"<{list_tag}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{list_tag}>")
            items.clear()
        list_tag = None

    for raw in lines:
        line = raw.strip()
        bullet = re.match(r"^[-*]\s+(.*)$", line)
        number = re.match(r"^\d+[.)]\s+(.*)$", line)
        if bullet or number:
            flush_para()
            tag = "ul" if bullet else "ol"
            if list_tag and list_tag != tag:
                flush_list()
            list_tag = tag
            items.append((bullet or number).group(1))
            continue
        flush_list()
        if not line:
            flush_para()
        elif line.startswith("### "):
            flush_para(); out.append(f"<h3>{_inline(line[4:])}</h3>")
        elif line.startswith("## ") or line.startswith("# "):
            flush_para(); out.append(f"<h2>{_inline(line.split(' ', 1)[1])}</h2>")
        elif line.startswith(">"):
            flush_para(); out.append(f"<blockquote>{_inline(line.lstrip('> '))}</blockquote>")
        elif line in ("---", "***"):
            flush_para(); out.append("<hr>")
        elif _IMAGE_LINE.match(line):
            flush_para()
            alt, url = _IMAGE_LINE.match(line).groups()
            caption = f"<figcaption>{escape(alt)}</figcaption>" if alt else ""
            out.append(f'<figure><img src="{escape(url)}" alt="{escape(alt)}" loading="lazy">{caption}</figure>')
        else:
            para.append(line)
    flush_para()
    flush_list()
    return mark_safe("\n".join(out))


def plain_text(source):
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", source or "")
    text = _LINK.sub(r"\1", text)
    text = re.sub(r"^\s*(#{1,3}|[-*]|\d+[.)]|>)\s*", "", text, flags=re.M)
    text = text.replace("**", "").replace("---", "")
    return " ".join(text.split())
