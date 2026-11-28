"""Build the public site of this repository.

The site adds no text of its own beyond the landing page: every other page is one
of the Markdown documents of the repository, rendered, so that there is no second
copy to keep in step. The schema, the annotated example and the presets are
published beside the pages, at the address a tool can fetch them from.

    python tools/build_site.py [--output DIR] [--url URL]

--output  where the site is written (default: _site, which is replaced)
--url     where the site is published; gives the pages their canonical address
          and writes sitemap.xml

Needs markdown-it-py, linkify-it-py and PyYAML. Exits with 1 when a link between
two pages of the site, or to one of their headings, leads nowhere.
"""

from __future__ import annotations

import argparse
import html
import json
import posixpath
import re
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "site"
REPOSITORY = "https://github.com/cedricbonhomme/ai-policy"
BRANCH = "main"

# The Markdown documents the site renders: source, page, name in the menu.
DOCUMENTS = [
    ("README.md", "specification.html", "Specification"),
    ("writing-a-policy.md", "writing-a-policy.html", "Write a policy"),
    ("coverage.md", "coverage.html", "Coverage"),
    ("machine-readability.md", "machine-readability.html", "Machine-readability"),
]
PAGE_OF = {source: page for source, page, _ in DOCUMENTS}

# The files published as they are, for tools to fetch.
PUBLISHED = ["ai-policy.schema.yaml", "ai-policy.example.yaml", "ai-policy.yaml", "examples/*.yaml"]

# The landing page shows this preset, up to its "Not addressed" section, and the
# table of presets found under this heading of the guide.
SHOWN_PRESET = "examples/ai-disclosed.yaml"
PRESETS_SOURCE = "writing-a-policy.md"
PRESETS_HEADING = "## If you already know where you stand"

LANDING_TITLE = "ai-policy.yaml: a project's AI rules, in a file agents can read"
LANDING_DESCRIPTION = (
    "ai-policy.yaml is a small file a project keeps in its repository to declare what it "
    "permits in AI-assisted contributions, for coding agents, CI checks and aggregators to read."
)


def slug(text: str, used: dict[str, int]) -> str:
    """The anchor GitHub gives a heading, so that the links of the documents hold."""
    base = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
    count = used.get(base, 0)
    used[base] = count + 1
    return base if count == 0 else f"{base}-{count}"


def plain(inline: Token) -> str:
    """The text of a heading or a paragraph, without its markup."""
    return "".join(
        child.content if child.type in ("text", "code_inline") else " " if child.type == "softbreak" else ""
        for child in inline.children or []
    )


def target(href: str, source: str) -> str:
    """Where a link of a document leads on the site.

    A link to a rendered document becomes a link to its page; a link to any other
    file of the repository leads to the repository.
    """
    if re.match(r"[a-z][a-z0-9+.-]*:", href) or href.startswith(("#", "//")):
        return href
    path, _, fragment = href.partition("#")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    if resolved in PAGE_OF:
        return PAGE_OF[resolved] + (f"#{fragment}" if fragment else "")
    file = ROOT / resolved
    if resolved.startswith("..") or not file.exists():
        raise SystemExit(f"{source}: the link {href} leads to no file of the repository")
    kind = "tree" if file.is_dir() else "blob"
    return f"{REPOSITORY}/{kind}/{BRANCH}/{resolved}" + (f"#{fragment}" if fragment else "")


def highlight_yaml(text: str) -> str:
    """YAML as HTML, with its comments and its keys marked."""
    lines = []
    for line in text.splitlines():
        code, comment, quote = line, "", ""
        for index, character in enumerate(line):
            if quote:
                quote = "" if character == quote else quote
            elif character in "'\"":
                quote = character
            elif character == "#" and (index == 0 or line[index - 1] in " \t"):
                code, comment = line[:index], line[index:]
                break
        key = re.match(r"(\s*(?:- )?(?:\{ )?)([A-Za-z][\w-]*)(:)(?=\s|$)", code)
        if key:
            code = (
                html.escape(key[1])
                + f'<span class="k">{html.escape(key[2])}</span>'
                + html.escape(key[3] + code[key.end():])
            )
        else:
            code = html.escape(code)
        if comment:
            code += f'<span class="c">{html.escape(comment)}</span>'
        lines.append(code)
    return "\n".join(lines)


def fence(tokens, idx, options, env) -> str:
    token = tokens[idx]
    language = token.info.strip().split(" ")[0] if token.info.strip() else ""
    if language == "mermaid":
        # Drawn by GitHub, not by this site, which loads no script.
        drawn = f"{REPOSITORY}/blob/{BRANCH}/{env['source']}"
        return (
            '<figure class="diagram"><figcaption>Source of a diagram. '
            f'<a href="{drawn}">See it drawn on GitHub</a>.</figcaption>'
            f"<pre><code>{html.escape(token.content)}</code></pre></figure>\n"
        )
    if language in ("yaml", "yml"):
        return f'<pre><code class="yaml">{highlight_yaml(token.content)}\n</code></pre>\n'
    return f"<pre><code>{html.escape(token.content)}</code></pre>\n"


def markdown() -> MarkdownIt:
    reader = MarkdownIt("commonmark", {"html": False, "linkify": True}).enable(["table", "strikethrough", "linkify"])
    # Only what is written as an address becomes a link, as on GitHub.
    reader.linkify.set({"fuzzy_link": False, "fuzzy_email": False})
    reader.add_render_rule("fence", lambda self, tokens, idx, options, env: fence(tokens, idx, options, env))
    reader.add_render_rule("table_open", lambda self, tokens, idx, options, env: '<div class="table"><table>\n')
    reader.add_render_rule("table_close", lambda self, tokens, idx, options, env: "</table></div>\n")
    return reader


def render(text: str, source: str, anchors: bool = True) -> tuple[str, str, str, list[tuple[str, str]]]:
    """A document as HTML, with its title, its first paragraph and its sections."""
    reader = markdown()
    tokens = reader.parse(text)
    used: dict[str, int] = {}
    title = description = ""
    sections = []
    for index, token in enumerate(tokens):
        if token.type == "inline":
            for child in token.children or []:
                if child.type == "link_open":
                    child.attrSet("href", target(child.attrGet("href") or "", source))
        if token.type == "heading_open" and anchors:
            inline = tokens[index + 1]
            name = plain(inline)
            anchor = slug(name, used)
            token.attrSet("id", anchor)
            if token.tag == "h1" and not title:
                title = name
            elif token.tag == "h2":
                sections.append((anchor, name))
            if token.tag != "h1":
                link = Token("link_open", "a", 1)
                link.attrs = {"class": "anchor", "href": f"#{anchor}", "aria-label": f"Link to “{name}”"}
                mark = Token("text", "", 0)
                mark.content = "#"
                inline.children = (inline.children or []) + [link, mark, Token("link_close", "a", -1)]
        if token.type == "paragraph_open" and not description and title:
            description = " ".join(plain(tokens[index + 1]).split())
    if len(description) > 200:
        description = description[:200].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return reader.renderer.render(tokens, reader.options, {"source": source}), title, description, sections


def fill(template: str, values: dict[str, str]) -> str:
    """The template with each {{name}} replaced; a name without a value is an error."""

    def value(match: re.Match) -> str:
        if match[1] not in values:
            raise SystemExit(f"the template asks for {match[1]}, which the build does not give")
        return values[match[1]]

    return re.sub(r"\{\{(\w+)\}\}", value, template)


def page(shell: str, name: str, title: str, description: str, main: str, kind: str, url: str) -> str:
    current = ' aria-current="page"'
    menu = "".join(
        f'<a href="{target_page}"{current if target_page == name else ""}>{label}</a>'
        for _, target_page, label in DOCUMENTS[:3]
    )
    head = ""
    if url:
        address = url + "/" + ("" if name == "index.html" else name)
        head = f'<link rel="canonical" href="{html.escape(address)}">\n<meta property="og:url" content="{html.escape(address)}">'
        if name == "404.html":
            # The page is served at any address, so its links start from the root.
            head = f'<base href="{html.escape(url)}/">'
    return fill(
        shell,
        {
            "title": html.escape(title),
            "description": html.escape(description),
            "head": head,
            "menu": menu,
            "main": main,
            "kind": kind,
            "repository": REPOSITORY,
        },
    )


def document(body: str, sections: list[tuple[str, str]], source: str) -> str:
    contents = "".join(f'<li><a href="#{anchor}">{html.escape(name)}</a></li>' for anchor, name in sections)
    edit = f"{REPOSITORY}/blob/{BRANCH}/{source}"
    return (
        '<div class="wrap document">\n'
        + (
            f'<nav class="contents" aria-label="On this page"><p>On this page</p><ol>{contents}</ol></nav>\n'
            if sections
            else '<div class="contents"></div>\n'  # a document without sections keeps its column
        )
        +
        f'<main class="prose">\n{body}'
        f'<p class="source">This page is <a href="{edit}"><code>{source}</code></a> of the repository, rendered as it is.</p>\n'
        "</main>\n</div>"
    )


def presets() -> str:
    """The table of presets of the guide, for the landing page."""
    text = (ROOT / PRESETS_SOURCE).read_text(encoding="utf-8")
    if PRESETS_HEADING not in text:
        raise SystemExit(f"{PRESETS_SOURCE}: no heading “{PRESETS_HEADING}”, where the table of presets is read")
    section = text.split(PRESETS_HEADING, 1)[1].split("\n## ", 1)[0]
    table = [line for line in section.splitlines() if line.startswith("|")]
    if len(table) < 3:
        raise SystemExit(f"{PRESETS_SOURCE}: no table of presets under “{PRESETS_HEADING}”")
    return render("\n".join(table) + "\n", PRESETS_SOURCE, anchors=False)[0]


def shown_preset() -> str:
    lines = []
    for line in (ROOT / SHOWN_PRESET).read_text(encoding="utf-8").splitlines():
        if line.startswith("# ---"):
            break
        lines.append(line)
    return highlight_yaml("\n".join(lines).strip())


class Links(HTMLParser):
    """The anchors a page offers and the links it makes."""

    def __init__(self) -> None:
        super().__init__()
        self.anchors: set[str] = set()
        self.links: list[str] = []

    def handle_starttag(self, tag, attributes):
        values = dict(attributes)
        if values.get("id"):
            self.anchors.add(values["id"])
        for name in ("href", "src"):
            if values.get(name) and tag != "base":
                self.links.append(values[name])


def broken_links(output: Path) -> list[str]:
    """The links between the files of the site that lead nowhere."""
    pages = {}
    for file in sorted(output.glob("*.html")):
        pages[file.name] = Links()
        pages[file.name].feed(file.read_text(encoding="utf-8"))
    problems = []
    for name, found in pages.items():
        for link in found.links:
            if re.match(r"[a-z][a-z0-9+.-]*:", link) or link.startswith("//"):
                continue
            path, _, fragment = link.partition("#")
            path = path or name
            if path in ("./", "."):
                path = "index.html"
            if not (output / path).is_file():
                problems.append(f"{name}: {link} leads to no file of the site")
            elif fragment and path in pages and fragment not in pages[path].anchors:
                problems.append(f"{name}: {link} leads to no heading of {path}")
    return problems


def build(output: Path, url: str) -> int:
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    shell = (SOURCES / "page.html").read_text(encoding="utf-8")

    landing = fill(
        (SOURCES / "index.html").read_text(encoding="utf-8"),
        {
            "preset": shown_preset(),
            "preset_file": SHOWN_PRESET,
            "preset_source": f"{REPOSITORY}/blob/{BRANCH}/{SHOWN_PRESET}",
            "presets": presets(),
            "repository": REPOSITORY,
        },
    )
    (output / "index.html").write_text(
        page(shell, "index.html", LANDING_TITLE, LANDING_DESCRIPTION, landing, "home", url), encoding="utf-8"
    )

    for source, name, label in DOCUMENTS:
        body, title, description, sections = render((ROOT / source).read_text(encoding="utf-8"), source)
        (output / name).write_text(
            page(shell, name, f"{title} · ai-policy.yaml", description, document(body, sections, source), "reference", url),
            encoding="utf-8",
        )

    missing = (
        '<main class="wrap prose missing"><h1>No page at this address</h1>'
        '<p>The site is small: the <a href="./">overview</a>, the <a href="specification.html">specification</a>, '
        'the <a href="writing-a-policy.html">guide to writing a policy</a> and the '
        '<a href="coverage.html">coverage survey</a>.</p></main>'
    )
    (output / "404.html").write_text(
        page(shell, "404.html", "No page at this address · ai-policy.yaml", LANDING_DESCRIPTION, missing, "reference", url),
        encoding="utf-8",
    )

    for name in ("style.css", "theme.js", "favicon.svg"):
        shutil.copy(SOURCES / name, output / name)
    for pattern in PUBLISHED:
        for file in sorted(ROOT.glob(pattern)):
            copy = output / file.relative_to(ROOT)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(file, copy)
    # The schema as JSON too, for the tools that take a JSON Schema as JSON.
    schema = yaml.safe_load((ROOT / "ai-policy.schema.yaml").read_text(encoding="utf-8"))
    (output / "ai-policy.schema.json").write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if url:
        addresses = [url + "/"] + [f"{url}/{name}" for _, name, _ in DOCUMENTS]
        (output / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{html.escape(address)}</loc></url>\n" for address in addresses)
            + "</urlset>\n",
            encoding="utf-8",
        )
        (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {url}/sitemap.xml\n", encoding="utf-8")

    problems = broken_links(output)
    for problem in problems:
        print(problem)
    files = sum(1 for file in output.rglob("*") if file.is_file())
    print(f"{output}: {files} files" + (f", {len(problems)} broken links" if problems else ""))
    return 1 if problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the public site of this repository.")
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    parser.add_argument("--url", default="")
    arguments = parser.parse_args()
    return build(arguments.output, arguments.url.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
