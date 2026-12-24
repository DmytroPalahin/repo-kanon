"""Build the site of the rules: one page for each rule, and the list of all of them.

    python3 tools/rule_pages.py [--out dist/site] [--url https://dmytropalahin.github.io/repo-kanon]

Everything comes from skills/repo-kanon/references/*.md, so nothing is written twice. The renderer
knows the Markdown that the rules use: paragraphs, tables, fenced code with backticks, links, code,
bold and italic with stars. It stops at a list, a quote, a heading, a fence of tildes, an image, a
link by reference, an address between < and >, and a link it cannot read: a page never shows half
a table. It does not see an italic made with underscores or a bare address: they stay as written.
No page asks another site for a file.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import html
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "repo-kanon"
STATIC = ROOT / "docs" / "site"
SOURCE = "https://github.com/DmytroPalahin/repo-kanon"
URL = "https://dmytropalahin.github.io/repo-kanon"
ACTION = f"{SOURCE}#-on-every-pull-request"

# in the order of a report
SECTIONS = {
    "structure": "Structure",
    "quality": "Quality",
    "tests": "Tests",
    "docs": "Documents",
    "workflow": "Workflow",
    "ci": "CI/CD",
    "security": "Security",
    "github-settings": "GitHub settings",
}
PROFILES = {
    "starter": "every profile",
    "core": "core and strict",
    "strict": "strict only",
}
LEVELS = {
    "must": "a real risk: fix it first",
    "should": "expected of a repository that others work on",
    "nice": "good to have",
}
FIELDS = {"Why": "Why it matters", "Check": "What it checks", "Fix": "How to fix it"}

RULE = re.compile(
    r"^## (?P<id>[A-Z]+-\d{2}) · (?P<title>.+)\n\n"
    r"- \*\*Level:\*\* (?P<level>\w+)(?: \((?P<strict>\w+) in strict\))?"
    r" · \*\*Profile:\*\* (?P<profile>\w+)"
    r"(?: · \*\*Applies:\*\* (?P<applies>.+))?\n",
    flags=re.MULTILINE,
)
# a page of this site says so in its head: the build replaces a folder of its own only
MARK = '<meta name="generator" content="repo-kanon tools/rule_pages.py">'
# Markdown that the pages do not know, left in the words between what they know
UNKNOWN = re.compile(r"\]\(|\]\[|<https?:")
ALIGN = {(True, True): "mid", (False, True): "end"}
FIELD = re.compile(r"^- \*\*(?P<name>[A-Z][\w -]*):\*\* ?(?P<text>.*)$")
RULE_ID = re.compile(r"\b[A-Z]{2,4}-\d{2}\b")
INLINE = re.compile(
    r"(?P<ticks>`+)(?P<code>.+?)(?P=ticks)"
    r"|\[(?P<label>(?:[^\]`]|`[^`]*`)+)\]\((?P<href>[^)\s]+)\)"
    r"|\*\*(?P<bold>.+?)\*\*"
    r"|(?<![\w*])\*(?P<italic>[^*\s][^*]*?)\*(?!\w)"
)


@dataclass(frozen=True)
class Rule:
    """One rule, as its section of the references gives it."""

    rule_id: str
    title: str
    level: str
    strict_level: str
    profile: str
    applies: str
    section: str
    line: int
    fields: tuple[tuple[str, str], ...]

    @property
    def path(self) -> str:
        """The address of its page, under the root of the site."""
        return f"rules/{self.rule_id}/"


class Pages:
    """The pages of the site, built from the rules."""

    def __init__(self, rules: list[Rule], url: str) -> None:
        self.rules = rules
        self.url = url.rstrip("/")
        self.ids = {rule.rule_id for rule in rules}

    # ---- Markdown

    def inline(self, text: str, own: str = "") -> str:
        """Code, links, bold and italic; a rule that is named becomes a link to its page."""
        parts: list[str] = []
        end = 0
        for match in INLINE.finditer(text):
            parts.append(self.words(text[end : match.start()], own))
            end = match.end()
            if match["code"] is not None:
                parts.append(code(match["code"]))
            elif match["label"] is not None:
                if text[: match.start()].endswith("!"):
                    raise ValueError(f"{own}: an image is not known here: {match[0]!r}")
                label = self.inline(match["label"], own=own)
                parts.append(
                    f'<a href="{html.escape(address(match["href"]))}">{label}</a>'
                )
            elif match["bold"] is not None:
                parts.append(f"<strong>{self.inline(match['bold'], own=own)}</strong>")
            else:
                parts.append(f"<em>{self.inline(match['italic'], own=own)}</em>")
        parts.append(self.words(text[end:], own))
        return "".join(parts)

    def words(self, text: str, own: str) -> str:
        """Plain words, with the other rules they name as links."""

        def link(match: re.Match[str]) -> str:
            name = match[0]
            if name == own or name not in self.ids:
                return name
            return f'<a href="../{name}/">{name}</a>'

        if UNKNOWN.search(text):
            raise ValueError(f"{own}: this Markdown is not known here: {text!r}")
        return RULE_ID.sub(link, html.escape(text, quote=False))

    def blocks(self, text: str, own: str) -> str:
        """Paragraphs, tables and code: what stands in a field of a rule."""
        lines = text.split("\n")
        done: list[str] = []
        while lines:
            line = lines.pop(0)
            if not line.strip():
                continue
            if line.startswith("```"):
                end = lines.index("```")
                done.append(
                    f"<pre><code>{html.escape(chr(10).join(lines[:end]))}</code></pre>"
                )
                del lines[: end + 1]
            elif line.startswith("|"):
                rows = [line]
                while lines and lines[0].startswith("|"):
                    rows.append(lines.pop(0))
                done.append(self.table(rows, own))
            elif re.match(r"\s*([-*+>#] |\d+\. )|~~~", line):
                raise ValueError(f"{own}: this Markdown is not known here: {line!r}")
            else:
                done.append(f"<p>{self.inline(line, own=own)}</p>")
        return "\n".join(done)

    def table(self, rows: list[str], own: str) -> str:
        """A table with its head."""
        cells = [
            [
                cell.strip().replace("\\|", "|")
                for cell in re.split(r"(?<!\\)\|", row.strip().strip("|"))
            ]
            for row in rows
        ]
        head, rule, *body = cells
        if len({len(row) for row in cells}) != 1 or not all(
            re.fullmatch(r":?-+:?", cell) for cell in rule
        ):
            raise ValueError(f"{own}: a table with rows of different lengths")
        # `:-:` puts a column in the middle, `-:` at the end
        sides = [
            ALIGN.get((cell.startswith(":"), cell.endswith(":")), "") for cell in rule
        ]
        marks = [f' class="{side}"' if side else "" for side in sides]
        top = "".join(
            f'<th scope="col"{mark}>{self.inline(cell, own=own)}</th>'
            for cell, mark in zip(head, marks)
        )
        rest = "".join(
            "<tr>"
            + "".join(
                f"<td{mark}>{self.inline(cell, own=own)}</td>"
                for cell, mark in zip(row, marks)
            )
            + "</tr>"
            for row in body
        )
        return (
            f'<div class="wide"><table><thead><tr>{top}</tr></thead>'
            f"<tbody>{rest}</tbody></table></div>"
        )

    # ---- pages

    def page(self, title: str, text: str, path: str, body: str) -> str:
        """A whole document, with the paths to the root of the site."""
        up = "../" * path.count("/")
        return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(text)}">
<link rel="canonical" href="{self.url}/{path}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="repo-kanon">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(text)}">
<meta property="og:url" content="{self.url}/{path}">
<meta property="og:image" content="{self.url}/social-preview.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="color-scheme" content="light dark">
{MARK}
<link rel="icon" href="{up}icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{up}style.css">
</head>
<body>
<a class="skip" href="#content">Skip to the content</a>
<header class="top">
<a class="name" href="{up or "./"}"><img src="{up}icon.svg" alt="" width="28" height="28">repo-kanon</a>
<nav aria-label="Project"><a href="{up or "./"}">All rules</a> <a href="{SOURCE}">GitHub</a></nav>
</header>
{body}
<footer class="end">
<p>The text of the rules is under the <a href="{SOURCE}/blob/main/LICENSE">MIT licence</a>. A rule that is wrong or out of date is a bug: <a href="{SOURCE}/issues/new/choose">open an issue</a>.</p>
</footer>
</body>
</html>
"""

    def rule_page(self, index: int) -> str:
        """The page of one rule."""
        rule = self.rules[index]
        level = f"<b>{rule.level}</b>, {LEVELS[rule.level]}"
        if rule.strict_level != rule.level:
            level += f". In the profile strict it is a <b>{rule.strict_level}</b>"
        parts = [
            f'<section class="field {name.lower()}"><h2>{FIELDS[name]}</h2>\n'
            f"{self.blocks(text, own=rule.rule_id)}\n</section>"
            for name, text in rule.fields
            if name in FIELDS
        ]
        source = dict(rule.fields)["Source"]
        near = [
            f'<a rel="{name}" href="../{self.rules[at].rule_id}/"><span>{word}</span> '
            f"{self.rules[at].rule_id} {self.inline(self.rules[at].title, own=self.rules[at].rule_id)}</a>"
            for name, word, at in (
                ("prev", "Before", index - 1),
                ("next", "After", index + 1),
            )
            if 0 <= at < len(self.rules)
        ]
        edit = f"{SOURCE}/blob/main/skills/repo-kanon/references/{rule.section}.md?plain=1#L{rule.line}"
        body = f"""<div class="frame">
<main id="content" class="rule">
<h1><span class="id">{rule.rule_id}</span> {self.inline(rule.title, own=rule.rule_id)}</h1>
<dl class="facts">
<div><dt>Level</dt><dd>{level}.</dd></div>
<div><dt>Profile</dt><dd>{rule.profile}: checked in {PROFILES[rule.profile]}.</dd></div>
<div><dt>Condition</dt><dd>{self.inline(rule.applies, own=rule.rule_id)}.</dd></div>
</dl>
{chr(10).join(parts)}
<section class="field try"><h2>Check your repository</h2>
{self.commands(rule)}
</section>
<section class="field source"><h2>Where it comes from</h2>
{self.blocks(source, own=rule.rule_id)}
<p><a href="{html.escape(edit)}">The text of this rule on GitHub</a></p>
</section>
<nav class="near" aria-label="Rules before and after">
{chr(10).join(near)}
</nav>
</main>
{self.rod(rule)}
</div>"""
        why = plain(dict(rule.fields)["Why"])
        return self.page(
            f"{rule.rule_id}: {plain(rule.title)}", short(why), rule.path, body
        )

    @staticmethod
    def commands(rule: Rule) -> str:
        """How a reader checks this rule alone. The settings are on GitHub, not in the files."""
        settings = rule.section == "github-settings"
        strict = rule.profile == "strict"
        option = (" --profile strict" if strict else "") + (
            " --github" if settings else ""
        )
        named = (
            " <code>--profile strict</code> is there because the smaller profiles leave "
            "this rule out."
            if strict
            else ""
        )
        more = (
            "<code>--github</code> reads the settings with <code>gh</code>, and changes nothing."
            if settings
            else "Add <code>--github</code> to read the issues, the pull requests and the settings "
            "with <code>gh</code> as well."
        )
        action = (
            "The GitHub Action reads files only, so it does not check this rule on GitHub."
            if settings
            else f'Or run every rule on each pull request with the <a href="{ACTION}">GitHub Action</a>.'
        )
        return (
            "<p>With the script of the skill, in the folder of the repository:</p>\n"
            f"<pre><code>python3 path/to/repo-kanon/scripts/audit.py --only {rule.rule_id}{option}"
            f"</code></pre>\n<p>{more}{named}</p>\n"
            f"<p>Ask an agent that has the skill: <q>check {rule.rule_id} and fix it</q>. {action}</p>"
        )

    def rod(self, current: Rule) -> str:
        """The rules of the section as marks on a measuring rod; the current one stands out."""
        marks = "\n".join(
            f'<li class="{rule.level}"><a href="../{rule.rule_id}/"'
            f"{' aria-current=' + chr(34) + 'page' + chr(34) if rule is current else ''}"
            f' title="{html.escape(plain(rule.title))}">{rule.rule_id}</a></li>'
            for rule in self.rules
            if rule.section == current.section
        )
        name = SECTIONS[current.section]
        return f'<nav class="rod" aria-label="Rules of the section {name}">\n<h2>{name}</h2>\n<ol>\n{marks}\n</ol>\n</nav>'

    def index(self) -> str:
        """The list of every rule: the whole measuring rod."""
        parts: list[str] = []
        for section, name in SECTIONS.items():
            rows = "\n".join(
                f'<li class="{rule.level}" data-profile="{rule.profile}"><a href="{rule.path}">'
                f'<span class="id">{rule.rule_id}</span> <span class="title">{strip_links(self.inline(rule.title, own=rule.rule_id))}</span></a>'
                f' <span class="level">{rule.level}{in_strict(rule)}</span></li>'
                for rule in self.rules
                if rule.section == section
            )
            parts.append(
                f'<section id="{section}"><h2>{name}</h2>\n<ol>\n{rows}\n</ol>\n</section>'
            )
        count = len(self.rules)
        text = (
            f"{count} explained rules for a GitHub repository: structure, CI, security, documents, "
            "releases and settings. Each says why it matters, how to check it and how to fix it."
        )
        counts = {name: sum(r.level == name for r in self.rules) for name in LEVELS}
        strict = {
            name: sum(r.strict_level == name for r in self.rules) for name in LEVELS
        }
        key = "\n".join(
            f'<li class="{name}"><span><b>{name}</b>, {counts[name]} rules'
            f"{'' if strict[name] == counts[name] else f', {strict[name]} in strict'}"
            f": {meaning}</span></li>"
            for name, meaning in LEVELS.items()
        )
        options = "\n".join(
            f'<label><input type="radio" name="profile" value="{name}"{" checked" if name == "strict" else ""}> {name}, {total} rules</label>'
            for name, total in self.totals().items()
        )
        body = f"""<main id="content" class="all">
<div class="intro">
<h1>{count} rules to measure a GitHub repository by</h1>
<p>A kanon was the straight rod that Greek builders measured with. This one is for repositories: each mark is a rule, with the reason for it, a check and a fix. The <a href="{SOURCE}">repo-kanon</a> skill and its GitHub Action read them for you.</p>
<ul class="key">
{key}
</ul>
</div>
<form class="find" hidden>
<label class="words">Find a rule <input type="search" name="words" autocomplete="off" placeholder="token"></label>
<fieldset><legend>Profile</legend>
{options}
</fieldset>
<p class="found" role="status"></p>
</form>
<div class="long">
{chr(10).join(parts)}
</div>
</main>
<script src="rules.js" defer></script>"""
        return self.page("repo-kanon: rules for a GitHub repository", text, "", body)

    def totals(self) -> dict[str, int]:
        """How many rules each profile holds: a profile holds the smaller ones too."""
        names = list(PROFILES)
        return {
            name: sum(names.index(rule.profile) <= at for rule in self.rules)
            for at, name in enumerate(names)
        }

    def write(self, out: Path) -> None:
        """Every file of the site, in an empty folder or in place of an older build."""
        first = out / "index.html"
        if out.exists() and any(out.iterdir()):
            head = (
                first.read_text(encoding="utf-8", errors="replace")
                if first.is_file()
                else ""
            )
            if MARK not in head:
                raise ValueError(
                    f"{out} holds something else than this site, or a build of it from "
                    "before the pages named their generator: nothing is deleted there"
                )
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        for name in ("style.css", "rules.js"):
            shutil.copyfile(STATIC / name, out / name)
        for name in ("icon.svg", "social-preview.png"):
            shutil.copyfile(ROOT / "docs" / "assets" / name, out / name)
        paths = [""] + [rule.path for rule in self.rules]
        (out / "index.html").write_text(self.index(), encoding="utf-8")
        for index, rule in enumerate(self.rules):
            page = out / rule.path / "index.html"
            page.parent.mkdir(parents=True)
            page.write_text(self.rule_page(index), encoding="utf-8")
        missing = f"""<main id="content" class="rule"><h1>There is no page here</h1>
<p>The rule may have been written with a small letter or a digit missing. <a href="{self.url}/">See all {len(self.rules)} rules</a>.</p></main>"""
        text = self.page(
            "No page here: repo-kanon", "This page does not exist.", "", missing
        )
        # GitHub shows this page at any address: its links start at the root of the site
        text = re.sub(
            r'(href|src)="(\./|icon\.svg|style\.css)"', rf'\1="{self.url}/\2"', text
        )
        (out / "404.html").write_text(text.replace("/./", "/"), encoding="utf-8")
        entries = "".join(
            f"<url><loc>{self.url}/{path}</loc></url>\n" for path in paths
        )
        (out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{entries}</urlset>\n',
            encoding="utf-8",
        )


def code(text: str) -> str:
    """A piece of code; a file of the skill is a link to it."""
    shown = f"<code>{html.escape(text, quote=False)}</code>"
    if (
        re.fullmatch(r"(assets|scripts|references)/[\w./-]+", text)
        and (SKILL / text).exists()
    ):
        return f'<a href="{SOURCE}/blob/main/skills/repo-kanon/{text}">{shown}</a>'
    return shown


def address(href: str) -> str:
    """The target of a link; a file beside the references is on GitHub."""
    if re.match(r"https://", href):
        return href
    if (SKILL / "references" / href.split("#", maxsplit=1)[0]).is_file():
        return f"{SOURCE}/blob/main/skills/repo-kanon/references/{href}"
    raise ValueError(f"a link that leads nowhere: {href}")


def plain(text: str) -> str:
    """The words of a line, without its Markdown."""
    text = re.sub(r"\[((?:[^\]`]|`[^`]*`)+)\]\([^)\s]+\)", r"\1", text)
    return re.sub(r"[`*]", "", text).split("\n")[0].strip()


def short(text: str, limit: int = 300) -> str:
    """The start of a text, cut between two words."""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def in_strict(rule: Rule) -> str:
    """What the list adds to the level of a rule that is stricter in the profile strict."""
    same = rule.strict_level == rule.level
    return "" if same else f", {rule.strict_level} in strict"


def strip_links(text: str) -> str:
    """The same without links, for the text of a link."""
    return re.sub(r"</?a\b[^>]*>", "", text)


def rules_of(path: Path) -> list[Rule]:
    """The rules of one reference, in their order."""
    text = path.read_text(encoding="utf-8")
    heads = list(RULE.finditer(text))
    rules: list[Rule] = []
    for at, head in enumerate(heads):
        end = heads[at + 1].start() if at + 1 < len(heads) else len(text)
        fields: list[tuple[str, list[str]]] = []
        for line in text[head.end() : end].split("\n"):
            if match := FIELD.match(line):
                fields.append((match["name"], [match["text"]]))
            elif fields and (not line.strip() or line.startswith("  ")):
                fields[-1][1].append(line[2:])
            elif line.strip():
                raise ValueError(
                    f"{head['id']}: a line outside of its fields: {line!r}"
                )
        rules.append(
            Rule(
                rule_id=head["id"],
                title=head["title"],
                level=head["level"],
                strict_level=head["strict"] or head["level"],
                profile=head["profile"],
                applies=head["applies"] or "none, it concerns every repository",
                section=path.stem,
                line=text.count("\n", 0, head.start()) + 1,
                fields=joined(fields),
            )
        )
    return rules


def joined(fields: list[tuple[str, list[str]]]) -> tuple[tuple[str, str], ...]:
    """The known fields; one of another name goes on with the text of the field before it."""
    result: list[tuple[str, str]] = []
    for name, lines in fields:
        text = "\n".join(lines).strip("\n")
        if name in FIELDS or name == "Source" or not result:
            result.append((name, text))
        else:
            before, start = result[-1]
            result[-1] = (before, f"{start}\n\n**{name}:** {text}")
    return tuple(result)


def load() -> list[Rule]:
    """Every rule of the catalogue, by section."""
    return [
        rule
        for section in SECTIONS
        for rule in rules_of(SKILL / "references" / f"{section}.md")
    ]


def main(argv: list[str] | None = None) -> int:
    """Build the site."""
    parser = argparse.ArgumentParser(description="Build the site of the rules.")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "site")
    parser.add_argument("--url", default=URL, help="where the site is published")
    options = parser.parse_args(argv)
    pages = Pages(load(), url=options.url)
    pages.write(options.out)
    sys.stdout.write(f"{len(pages.rules)} rules in {options.out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
