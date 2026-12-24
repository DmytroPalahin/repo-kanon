"""The site of the rules: a page for each rule, made from the reference files."""

from __future__ import annotations

from collections import Counter
import html
from html.parser import HTMLParser
import re

import pytest

import audit
import rule_pages

VOID = {"meta", "link", "img", "input", "br"}


class Page(HTMLParser):
    """What a page holds: its text, its ids, its links and the files it loads."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.open: list[str] = []
        self.ids: list[str] = []
        self.links: list[str] = []
        self.loads: list[str] = []
        self.words: list[str] = []
        self.feed(text)
        self.close()
        assert not self.open, f"not closed: {self.open}"

    def handle_starttag(self, tag, attrs):
        given = dict(attrs)
        if tag not in VOID:
            assert not (tag == "a" and "a" in self.open), "a link inside a link"
            self.open.append(tag)
        if "id" in given:
            self.ids.append(given["id"])
        if tag == "a":
            self.links.append(given["href"])
        elif tag == "link" and given["rel"] != "canonical":
            self.loads.append(given["href"])
        elif "src" in given:
            self.loads.append(given["src"])

    def handle_endtag(self, tag):
        assert self.open.pop() == tag

    def handle_data(self, data):
        self.words.append(data)


def words(text: str) -> Counter[str]:
    """The words of a text, without its signs."""
    return Counter(re.sub(r"\W+", " ", text).split())


@pytest.fixture(scope="module")
def rules():
    return rule_pages.load()


@pytest.fixture(scope="module")
def site(rules, tmp_path_factory):
    """The whole site, and each of its pages by its path."""
    out = tmp_path_factory.mktemp("site") / "out"
    rule_pages.Pages(rules, url="https://example.com/kanon/").write(out)
    pages = {
        path.relative_to(out).as_posix(): Page(path.read_text(encoding="utf-8"))
        for path in out.rglob("*.html")
    }
    return out, pages


def test_every_rule_of_the_audit_has_a_page(rules, site):
    known = {rule.rule_id: rule for rule in audit.RULES}
    assert [rule.rule_id for rule in rules] == list(known)
    for rule in rules:
        same = known[rule.rule_id]
        assert (rule.level, rule.strict_level) == (same.level, same.strict_level)
        assert (rule.profile, rule.title) == (same.profile, same.title)
        assert f"rules/{rule.rule_id}/index.html" in site[1]


def test_no_word_of_a_rule_is_lost_on_the_way(rules, site):
    for rule in rules:
        source = " ".join(
            [rule.title, rule.applies, *(text for _, text in rule.fields)]
        )
        source = re.sub(r"\]\([^)\s]+\)|```\w+", " ", source)
        page = site[1][f"rules/{rule.rule_id}/index.html"]
        assert not words(source) - words(" ".join(page.words)), rule.rule_id


def command_of(page: Page) -> list[str]:
    """The options of the command a page gives to check its rule."""
    (line,) = re.findall(
        r"^python3 \S+/scripts/audit\.py (.+)$", "".join(page.words), re.MULTILINE
    )
    return line.split()


def test_the_command_of_a_page_selects_its_rule(rules, site):
    """A rule of the profile strict is left out without --profile strict: the command names it."""
    for rule in rules:
        options = audit.arguments(
            command_of(site[1][f"rules/{rule.rule_id}/index.html"])
        )
        only = [item.lower() for item in audit.names_in(options.only)]
        chosen = [
            known.rule_id
            for known in audit.RULES
            if audit.selected(known, only, options.profile or "core")
        ]
        assert chosen == [rule.rule_id]
        assert bool(options.github) == (rule.section == "github-settings"), rule.rule_id


@pytest.mark.parametrize("rule_id", ["DOC-01", "TST-08", "CI-09"])
def test_the_command_of_a_page_checks_its_rule(
    rule_id, make_repo, monkeypatch, capsys, site
):
    """The command as a reader runs it: the report holds this rule and no other, and no warning."""
    monkeypatch.chdir(make_repo({"README.md": "# x\n"}))
    audit.main(command_of(site[1][f"rules/{rule_id}/index.html"]))
    out, err = capsys.readouterr()
    assert re.findall(r"^\| ([A-Z]+-\d\d) ", out, flags=re.MULTILINE) == [rule_id]
    assert err == ""


def test_a_report_leads_to_the_pages(rules):
    assert f"{rule_pages.URL}/" == audit.PAGES
    assert f"{audit.PAGES}rules/CI-09/" in {
        f"{rule_pages.URL}/{rule.path}" for rule in rules
    }


def test_every_link_between_the_pages_leads_somewhere(site):
    out, pages = site
    for name, page in pages.items():
        assert len(page.ids) == len(set(page.ids)), name
        for href in page.links + page.loads:
            if re.match(r"https://", href):
                continue
            target, _, anchor = href.partition("#")
            path = (out / name).parent / target if target else out / name
            path = path / "index.html" if path.is_dir() else path
            assert path.is_file(), f"{name}: {href}"
            if anchor:
                there = path.resolve().relative_to(out.resolve()).as_posix()
                assert anchor in pages[there].ids, f"{name}: {href}"


def test_a_page_loads_nothing_from_another_site(site):
    out, pages = site
    for name, page in pages.items():
        own = "https://example.com/kanon/" if name == "404.html" else ""
        assert all(load.startswith(own) for load in page.loads), name
        assert own or not any("//" in load for load in page.loads), name
        assert "default-src 'none'" in (out / name).read_text(encoding="utf-8")
    assert not re.search(
        r"@import|url\(", (out / "style.css").read_text(encoding="utf-8")
    )


def test_the_list_names_every_rule_and_counts_the_profiles(rules, site):
    text = (site[0] / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'<a href="rules/([A-Z]+-\d\d)/">', text) == [
        r.rule_id for r in rules
    ]
    for profile in audit.PROFILES:
        held = audit.PROFILES[: audit.PROFILES.index(profile) + 1]
        count = sum(rule.profile in held for rule in audit.RULES)
        assert f"{profile}, {count} rules" in text
    # a rule may be stricter in the profile strict: the key and its row say so
    musts = sum(rule.level == "must" for rule in audit.RULES)
    strict = sum(rule.strict_level == "must" for rule in audit.RULES)
    assert strict > musts
    assert f"<b>must</b>, {musts} rules, {strict} in strict:" in text
    assert text.count('<span class="level">should, must in strict</span>') == sum(
        (rule.level, rule.strict_level) == ("should", "must") for rule in audit.RULES
    )
    assert (site[0] / "sitemap.xml").read_text(encoding="utf-8").count("<loc>") == len(
        rules
    ) + 1


def test_the_example_of_the_search_finds_a_rule(rules, site):
    """The words shown in the empty field, typed as they stand: every one of them is in a row."""
    text = (site[0] / "index.html").read_text(encoding="utf-8")
    (example,) = re.findall(r'placeholder="([^"]+)"', text)
    rows = [f"{rule.rule_id} {rule_pages.plain(rule.title)}".lower() for rule in rules]
    assert any(all(word in row for word in example.lower().split()) for row in rows)


def test_the_content_of_a_page_comes_before_the_rod(rules, site):
    """A reader of the screen and the Tab key meet the rule first, at every width."""
    for rule in rules:
        text = (site[0] / rule.path / "index.html").read_text(encoding="utf-8")
        assert text.index("<main") < text.index('<nav class="rod"'), rule.rule_id
        assert re.findall(r"<h[1-6]", text)[0] == "<h1", rule.rule_id
    # the order on the screen is the order of the page: no rule of the style turns it round
    assert "reverse" not in (site[0] / "style.css").read_text(encoding="utf-8")


def light(colour: str) -> float:
    """The relative luminance of a colour, as WCAG counts it."""
    parts = [int(colour[at : at + 2], 16) / 255 for at in (1, 3, 5)]
    red, green, blue = (
        part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4
        for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def test_the_ring_of_the_keyboard_shows_on_the_rod():
    """WCAG 1.4.11 asks 3:1 between the ring and what is behind it, in both colour schemes."""
    style = (rule_pages.STATIC / "style.css").read_text(encoding="utf-8")
    assert re.search(
        r"\.rod a:focus-visible \{\s*outline-color: var\(--rod-ink\);", style
    )
    (ink,) = set(re.findall(r"--rod-ink: (#[0-9a-f]{6});", style))
    rods = re.findall(r"--rod: (#[0-9a-f]{6});", style)
    assert len(rods) == 2  # the light scheme and the dark one
    for rod in rods:
        lighter, darker = sorted((light(rod), light(ink)), reverse=True)
        assert (lighter + 0.05) / (darker + 0.05) >= 3, rod


def test_a_description_ends_between_two_words(rules, site):
    for rule in rules:
        why = rule_pages.plain(dict(rule.fields)["Why"])
        text = (site[0] / rule.path / "index.html").read_text(encoding="utf-8")
        (shown,) = re.findall(r'<meta name="description" content="([^"]*)">', text)
        shown = html.unescape(shown)
        if shown != why:
            assert shown.endswith("…"), rule.rule_id
            assert len(shown) <= 301, rule.rule_id
            assert why.startswith((shown[:-1] + " ", shown[:-1] + ",")), rule.rule_id
    assert rule_pages.short("one two three", limit=9) == "one two…"
    assert rule_pages.short("one two", limit=9) == "one two"


@pytest.fixture
def pages(rules):
    return rule_pages.Pages(rules, url=rule_pages.URL)


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("a `<b>` & c", "a <code>&lt;b&gt;</code> &amp; c"),
        ("``a `b` c``", "<code>a `b` c</code>"),
        ("**bold** and *so*", "<strong>bold</strong> and <em>so</em>"),
        ("2 * 3 * 4", "2 * 3 * 4"),
        ("see CI-09 and XX-01", 'see <a href="../CI-09/">CI-09</a> and XX-01'),
        ("this is CI-02", "this is CI-02"),
        (
            "[the `x`](https://a.example/?b&c)",
            '<a href="https://a.example/?b&amp;c">the <code>x</code></a>',
        ),
    ],
)
def test_the_markdown_of_a_line(pages, text, shown):
    assert pages.inline(text, own="CI-02") == shown


@pytest.mark.parametrize(
    "text",
    [
        "- a list",
        "1. a list",
        "> a quote",
        "# a heading",
        "| a | b |\n| --- | --- |\n| 1 |",
        "text\n  - a list inside a list",
        "   3. a list inside a list",
        "~~~\ncode\n~~~",
        "an image: ![a rod](https://a.example/rod.png)",
        "a link by [reference][1]",
        "an address: <https://a.example/>",
        "a link with [a space](https://a.example/a b)",
    ],
)
def test_markdown_the_pages_do_not_know_stops_the_build(pages, text):
    with pytest.raises(ValueError, match="CI-02"):
        pages.blocks(text, own="CI-02")


def test_markdown_the_pages_do_not_see_stays_as_written(pages):
    """An italic of underscores and a bare address are words: nothing can tell them from a name."""
    text = "see _this_ at https://a.example/ and __init__.py [sic]"
    assert pages.blocks(text, own="CI-02") == f"<p>{text}</p>"


def test_a_table_keeps_its_sides_and_its_bars(pages):
    """`:-:` and `-:` place a column, and `\\|` is a bar inside a cell."""
    shown = pages.blocks(
        "| a | b | c |\n| --- | :-: | --: |\n| `x \\| y` | 1 \\| 2 | 3 |", own="CI-02"
    )
    assert '<th scope="col">a</th><th scope="col" class="mid">b</th>' in shown
    assert '<th scope="col" class="end">c</th>' in shown
    assert (
        '<td><code>x | y</code></td><td class="mid">1 | 2</td><td class="end">3</td>'
        in shown
    )
    style = (rule_pages.STATIC / "style.css").read_text(encoding="utf-8")
    assert "td.mid" in style
    assert "td.end" in style


def test_a_link_that_leads_nowhere_stops_the_build(pages):
    assert pages.inline("[t](templates.md)").startswith(
        f'<a href="{rule_pages.SOURCE}/blob/'
    )
    with pytest.raises(ValueError, match="leads nowhere"):
        pages.inline("[t](gone.md)")


def test_a_line_outside_of_the_fields_stops_the_build(tmp_path):
    path = tmp_path / "ci.md"
    head = "## CI-01 · A title\n\n- **Level:** must · **Profile:** core\n"
    path.write_text(f"{head}- **Why:** so\n  | a |\n\n- **Open:** more\n")
    (rule,) = rule_pages.rules_of(path)
    assert rule.fields == (("Why", "so\n| a |\n\n**Open:** more"),)
    assert rule.applies == "none, it concerns every repository"
    path.write_text(f"{head}- **Why:** so\nloose words\n")
    with pytest.raises(ValueError, match="CI-01: a line outside"):
        rule_pages.rules_of(path)


def test_the_build_replaces_its_own_folder_and_no_other(tmp_path, capsys):
    out = tmp_path / "out"
    assert rule_pages.main(["--out", str(out)]) == 0
    assert f"{len(audit.RULES)} rules" in capsys.readouterr().out
    (out / "old.html").write_text("")
    assert rule_pages.main(["--out", str(out)]) == 0
    assert not (out / "old.html").exists()
    other = tmp_path / "other"
    other.mkdir()
    (other / "thesis.txt").write_text("mine")
    # a sitemap, or the first page of another site, does not make a folder ours
    for name in ("sitemap.xml", "index.html"):
        (other / name).write_text("<html></html>")
        with pytest.raises(ValueError, match="something else"):
            rule_pages.main(["--out", str(other)])
        assert (other / "thesis.txt").read_text() == "mine"
