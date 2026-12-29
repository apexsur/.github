"""Tests for generate.py. Run: python3 -m unittest discover -s readme"""

import io
import json
import re
import tomllib
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

import generate as g

CONFIG = {
    "org": "apexsur",
    "quote": {"lines": ["Nuestro norte", "es el Sur."], "by": "Joaquín Torres García, Montevideo, 1935"},
    "chat": {"line": "Chat with us", "url": "https://example.org/invite"},
    "repos": [
        {"repo": "tero", "line": "A Wayland compositor in strict C11"},
        {"repo": "oldname", "id": 1, "name": "newname", "line": "A fast terminal"},
        {"repo": "linux", "id": 2, "line": "Our fork of the Linux kernel"},
    ],
}


def repo(id, name, description=None, fork=False, archived=False, private=False):
    return {"id": id, "name": name, "description": description, "private": private,
            "html_url": f"https://github.com/apexsur/{name}", "fork": fork, "archived": archived}


LIVE = [repo(1, "oldname"), repo(2, "linux", fork=True), repo(3, "tero")]


class Rows(unittest.TestCase):
    def test_config_order_names_and_lines_win(self):
        rows = g.rows(LIVE, CONFIG)
        self.assertEqual([r.name for r in rows], ["tero", "newname", "linux"])
        self.assertEqual(rows[1].line, "A fast terminal")

    def test_a_rename_on_github_moves_the_link_and_keeps_the_place(self):
        renamed = [repo(1, "newname"), repo(2, "linux", fork=True), repo(3, "tero")]
        row = g.rows(renamed, CONFIG)[1]
        self.assertEqual((row.name, row.url), ("newname", "https://github.com/apexsur/newname"))

    def test_a_new_repository_is_appended_with_its_description(self):
        rows = g.rows(LIVE + [repo(9, "zonda", "A wind.")], CONFIG)
        self.assertEqual((rows[-1].name, rows[-1].line), ("zonda", "A wind"))

    def test_unlisted_forks_archives_and_the_profile_repo_stay_out(self):
        extra = [repo(7, "somefork", fork=True), repo(8, "old", archived=True), repo(6, ".github")]
        self.assertEqual(len(g.rows(LIVE + extra, CONFIG)), 3)

    def test_a_listed_repo_that_is_gone_or_private_is_left_out(self):
        self.assertEqual([r.name for r in g.rows(LIVE[1:], CONFIG)], ["tero", "linux"])
        private = [repo(1, "oldname", private=True), repo(5, "secret", private=True)] + LIVE[1:]
        self.assertEqual([r.name for r in g.rows(private, CONFIG)], ["tero", "linux"])

    def test_a_hidden_repo_stays_out(self):
        cfg = CONFIG | {"repos": CONFIG["repos"] + [{"repo": "wip", "hidden": True}]}
        self.assertEqual(len(g.rows(LIVE + [repo(9, "wip")], cfg)), 3)


class Fetch(unittest.TestCase):
    def fetch(self, *pages):
        replies = [io.BytesIO(json.dumps(p).encode()) for p in pages]
        with mock.patch.object(g.urllib.request, "urlopen", side_effect=replies) as urlopen:
            return g.fetch("apexsur"), [call.args[0].full_url for call in urlopen.call_args_list]

    def test_every_page_is_read(self):
        first = [repo(n, f"r{n}") for n in range(100)]
        repos, urls = self.fetch(first, [repo(100, "last")])
        self.assertEqual(len(repos), 101)
        self.assertEqual([u.rsplit("=", 1)[1] for u in urls], ["1", "2"])

    def test_an_empty_reply_stops_before_the_page_is_wiped(self):
        with self.assertRaises(SystemExit):
            self.fetch([])


class Text(unittest.TestCase):
    def test_width_scales_with_size_and_tightens_with_tracking(self):
        self.assertAlmostEqual(g.width("tero", 44, "medium"), 2 * g.width("tero", 22, "medium"))
        self.assertLess(g.width("tero", 22, "medium", -0.03), g.width("tero", 22, "medium"))

    def test_kerning_is_applied(self):
        glyphs = g.FONT["medium"]["glyphs"]
        self.assertLess(g.width("To", 1000, "medium"), glyphs["T"][0] + glyphs["o"][0])

    def test_text_that_fits_is_untouched_and_long_text_is_cut_between_words(self):
        self.assertEqual(g.fit("Short", 16, "regular", 400), "Short")
        cut = g.fit("A description that goes on for far longer than one row of the page can hold", 16, "regular", 400)
        self.assertTrue(cut.endswith("…"))
        self.assertNotIn(" …", cut)
        self.assertLessEqual(g.width(cut, 16, "regular"), 400)

    def test_one_endless_word_is_cut_too(self):
        cut = g.fit("x" * 300, 16, "regular", 400)
        self.assertLessEqual(g.width(cut, 16, "regular"), 400)
        self.assertGreater(len(cut), 10)

    def test_characters_the_font_lacks_are_dropped(self):
        self.assertEqual(g.drawable("A 🚀 shell  日本"), "A shell")


class Page(unittest.TestCase):
    def setUp(self):
        self.files = g.build(LIVE, CONFIG)
        self.page = self.files["README.md"]
        self.svgs = {k: v for k, v in self.files.items() if k.endswith(".svg")}

    def test_every_image_the_page_names_is_built_and_none_is_left_over(self):
        named = set(re.findall(r"/profile/(img/[\w.-]+\.svg)", self.page))
        self.assertEqual(named, set(self.svgs))

    def test_every_svg_is_well_formed_and_holds_no_live_text(self):
        for name, svg in self.svgs.items():
            tags = {el.tag.rsplit("}")[-1] for el in ET.fromstring(svg).iter()}
            self.assertLessEqual(tags & {"text", "image", "script", "style"}, set(), name)

    def test_the_mark_is_the_brand_file_unaltered(self):
        for theme, source in (("light", "mark-black.svg"), ("dark", "mark-white.svg")):
            circles = re.findall(r"<circle[^>]*>", (g.HERE / source).read_text())
            self.assertEqual(len(circles), 5)
            for circle in circles:
                self.assertIn(circle, self.svgs[f"img/mark-{theme}.svg"])

    def test_the_mark_panel_is_as_tall_as_the_rows_beside_it(self):
        # Shorter, and the last rows would slide under the mark.
        for count in (3, 11, 30):
            live = LIVE + [repo(100 + n, f"new{n}") for n in range(count - 3)]
            files = g.build(live, CONFIG)
            panel = int(ET.fromstring(files["img/mark-light.svg"]).get("height"))
            row = int(ET.fromstring(files["img/tero-light.svg"]).get("height"))
            self.assertGreaterEqual(panel, count * row)

    def test_the_icon_is_the_brand_file_unaltered(self):
        source = (g.HERE / "app-icon.svg").read_text().strip()
        self.assertIn(source[source.index("<defs>"):], self.svgs["img/icon-phone.svg"])

    def test_every_row_links_to_its_repository_and_reads_aloud(self):
        self.assertIn('<a href="https://github.com/apexsur/oldname">', self.page)
        self.assertIn('alt="newname: A fast terminal"', self.page)
        self.assertEqual(self.page.count("<img "), self.page.count(' alt="'))

    def test_the_invite_is_a_link_that_reads_aloud(self):
        self.assertIn('<a href="https://example.org/invite"><picture>', self.page)
        self.assertIn('alt="Chat with us"', self.page)

    def test_descriptions_cannot_break_out_of_the_page(self):
        files = g.build(LIVE + [repo(9, "x", '"><script>alert(1)</script>')], CONFIG)
        self.assertNotIn("<script", files["README.md"])

    def test_a_repo_named_like_a_page_image_gets_its_own_file(self):
        files = g.build(LIVE + [repo(9, "mark"), repo(10, "newname")], CONFIG)
        self.assertTrue({"img/mark-9-light.svg", "img/newname-10-light.svg"} <= files.keys())

    def test_no_image_asks_for_a_width_and_a_theme_at_once(self):
        # GitHub's own theme setting may not reach such a source, and dark text
        # would then sit on a dark page.
        for media in re.findall(r'media="([^"]*)"', self.page):
            self.assertIn(media, {"(prefers-color-scheme: dark)", "(max-width: 1279px)", "(max-width: 699px)"})

    def test_rows_fit_beside_the_mark_but_never_beside_the_icon(self):
        padding, wide_page, phone_page = 20, 830, 633
        self.assertLessEqual(g.MARK_W + padding + g.ROW_W, wide_page - 40)
        self.assertGreater(g.ICON_SIZES["medium"][1] + padding + g.ROW_W, wide_page)
        self.assertGreater(g.ICON_SIZES["phone"][1] + padding + g.ROW_W, phone_page)

    def test_the_real_config_builds_and_no_sentence_is_cut(self):
        cfg = tomllib.loads((g.HERE / "config.toml").read_text(encoding="utf-8"))
        live = [repo(e.get("id", n), e["repo"]) for n, e in enumerate(cfg["repos"])]
        for r in g.rows(live, cfg):
            self.assertEqual(g.drawable(r.line), r.line)
            self.assertEqual(g.fit(r.line, 16, "regular", g.ROW_W, g.LINE), r.line)
        shown = [e for e in cfg["repos"] if not e.get("hidden")]
        self.assertEqual(g.build(live, cfg)["README.md"].count("<a href="), len(shown) + 1)

    def test_the_same_input_gives_the_same_files(self):
        self.assertEqual(self.files, g.build(LIVE, CONFIG))


if __name__ == "__main__":
    unittest.main()
