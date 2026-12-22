"""Build offline README pages from the project root. Requires markdown-it-py."""
from html import escape
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent
MD = MarkdownIt("commonmark", {"html": False}).enable("table")
STYLE = """
body{margin:auto;padding:24px clamp(16px,5%,60px) 72px;max-width:940px;color:#182c33;
font:16px/1.8 system-ui,sans-serif;overflow-wrap:anywhere}
nav{display:flex;flex-wrap:wrap;gap:4px 22px;font-size:14px;border-bottom:1px solid #cbdadb;padding-bottom:12px}
a{color:#006e63;text-underline-offset:3px}a:hover{color:#954815}
h1,h2,h3{line-height:1.4}h1{font-size:28px}h2{margin-top:36px;font-size:21px}
code,pre{background:#f2f5f6;font-size:14px}code{padding:2px 3px}pre{padding:14px;overflow:auto}
pre code{padding:0}table{display:block;overflow-x:auto;border-collapse:collapse}
td,th{padding:7px 12px;text-align:left;border:1px solid #d8e1e3}th{background:#f2f5f6;white-space:nowrap}
section{display:none}section:target{display:block}section:target~article{display:none}
section pre{white-space:pre-wrap;tab-size:4}
"""


def render(source, docs):
    text = source.read_text(encoding="utf-8")
    # The Markdown fallback points to this very page.
    lines = text.splitlines()
    if len(lines) > 4 and lines[2].startswith("[浏览器版 README]"):
        del lines[2:6]
    tokens = MD.parse("\n".join(lines))
    previews = {}
    for block in tokens:
        for token in block.children or ():
            if token.type != "link_open":
                continue
            url = urlsplit(token.attrGet("href"))
            if url.scheme or url.netloc or not url.path:
                continue
            target = (source.parent / unquote(url.path)).resolve()
            if not target.is_relative_to(ROOT) or not target.is_file():
                raise ValueError(f"{source}: invalid local link {url.path}")
            if target.suffix == ".md":
                docs.add(target)
                token.attrSet("href", url.path[:-3] + ".html")
            elif target.suffix != ".html":
                if target.suffix not in {".sql", ".json", ".py", ".tsv", ".txt"}:
                    raise ValueError(f"Unsupported preview: {target}")
                key = previews.setdefault(target, f"file-{len(previews)}")
                token.attrSet("href", "#" + key)
                token.attrSet("title", str(target.relative_to(ROOT)))

    title = escape(lines[0].lstrip("# "))
    base = "../" * len(source.parent.relative_to(ROOT).parts)
    page = [f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title>',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            f'<style>{STYLE}</style><body><nav>']
    for path, name in [("README.html","项目首页"), ("scale160/README.html","160 人实验"),
                       ("analysis/README.html","计算方法"), ("attribution/README.html","归因"),
                       ("outputs/scale160/index.html","趋势看板")]:
        page.append(f'<a href="{base}{path}">{name}</a>')
    page.append("</nav>")
    # file: pages cannot reliably fetch adjacent files, so embed escaped text.
    for target, key in previews.items():
        label = escape(str(target.relative_to(ROOT)))
        content = escape(target.read_text(encoding="utf-8-sig"))
        page.append(f'<section id="{key}"><p><a href="#">返回文档</a></p>'
                    f'<h2>{label}</h2><pre>{content}</pre></section>')
    page.append("<article>" + MD.renderer.render(tokens, MD.options, {}) + "</article></body></html>")
    return "\n".join(page)


def main():
    docs = {ROOT/"README.md", ROOT/"attribution/tree/README.md"}
    pages = {}
    while docs:
        source = docs.pop()
        if source not in pages:
            pages[source] = render(source, docs)
    for source, page in pages.items():
        source.with_suffix(".html").write_text(page, encoding="utf-8")
    print(f"Built {len(pages)} offline pages.")


if __name__ == "__main__":
    main()
