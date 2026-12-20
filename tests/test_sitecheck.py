# /*
#  * useless.best
#  * Portions Copyright (C) 2025–2026 Useless Creations
#  * Licensed under GNU GPL v3.0-or-later — see LICENSE and NOTICE.
#  * This file is part of a derivative work; see NOTICE for attribution
#  * and modification history. Do not remove this notice.
#  */

import os
import tempfile
import unittest

from src.core.runtime import agent, sitecheck, tools

GOOD_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Good</title><link rel="stylesheet" href="styles.css"></head>
<body><a href="#main">Skip</a><a href="about.html">About</a><a href="https://example.com">Out</a>
<main id="main"><img src="logo.png" alt="Logo"></main>
<button id="menu" data-open="false">Menu</button>
<script src="app.js"></script></body></html>
"""
GOOD_CSS = """body { background: url(logo.png); }
@import "more.css";
"""
GOOD_JS = """document.getElementById("menu").addEventListener("click", function () {
  document.querySelector("#main [data-open]");
  var el = document.getElementById("menu");
  el.dataset.open = "true";
  el.dataset["open"] = "false";
});
"""
BROKEN_PAGE = """<html><head><link rel="stylesheet" href="missing.css">
<link rel="stylesheet" href="https://fonts.example.com/x.css">
<link rel="canonical" href="https://canonical.example/">
<script src="https://cdn.example.com/a.js"></script></head>
<body><img src="nope.png"><img src="logo.png" alt="Logo"><img src="empty.png" alt="">
<a href="gone.html">x</a><a href="#missing">y</a><a href="#top">z</a><a href="https://out.example/">out</a>
<p id="dup"></p><p id="dup"></p>
<script>document.getElementById("nope-id").focus(); document.querySelector("#dup, #gone2, [data-none]");
node.dataset.someThing = 1;</script>
</body></html>"""


def write_site(root, files):
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as file:
            file.write(text)


class SiteCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def issues_for(self, files):
        write_site(self.root, files)
        return sitecheck.check(self.root)["issues"]

    def test_clean_site_passes(self):
        issues = self.issues_for({
            "index.html": GOOD_PAGE,
            "about.html": '<!doctype html><html><head><meta name="viewport" content="width=device-width"></head><body><a href="index.html">Home</a></body></html>',
            "styles.css": GOOD_CSS,
            "more.css": "p { color: #111; }\n",
            "app.js": GOOD_JS,
            "logo.png": "x",
        })
        self.assertEqual(issues, [])
        self.assertIn("Site check passed: 2 page(s)", sitecheck.report(self.root))

    def test_broken_page_reports_each_problem(self):
        issues = self.issues_for({"index.html": BROKEN_PAGE, "logo.png": "x"})
        text = "\n".join(issues)
        self.assertIn("no <meta", text)
        self.assertIn('href "missing.css" points to a missing file', text)
        self.assertIn('fonts.example.com/x.css" from a remote URL', text)
        self.assertIn('cdn.example.com/a.js" from a remote URL', text)
        self.assertIn('src "nope.png" points to a missing file', text)
        self.assertIn('src "empty.png" points to a missing file', text)
        self.assertIn('href "gone.html" points to a missing file', text)
        self.assertIn('link "#missing" has no matching id on this page', text)
        self.assertNotIn("#top", text)
        self.assertIn('duplicate id "dup"', text)
        self.assertIn('uses id "nope-id" but no page has that id', text)
        self.assertIn('uses id "gone2" but no page has that id', text)
        self.assertIn("uses [data-none] but no element on any page has data-none", text)
        self.assertIn("uses [data-some-thing] but no element on any page has data-some-thing", text)
        self.assertNotIn("canonical.example", text)
        self.assertNotIn("out.example", text)
        self.assertEqual(sum(1 for item in issues if "has no alt attribute" in item), 1)
        self.assertIn("nope.png", [item for item in issues if "has no alt attribute" in item][0])

    def test_report_has_header_and_limit(self):
        page = '<html><body>' + "".join('<img src="x.png">' for _ in range(60)) + "</body></html>"
        write_site(self.root, {"index.html": page})
        report = sitecheck.report(self.root)
        first = report.splitlines()[0]
        self.assertIn("Site check found", first)
        self.assertIn("problem(s) in 1 page(s)", first)
        self.assertIn("... and ", report)
        self.assertLessEqual(len(report.splitlines()), sitecheck.MAX_REPORT_ISSUES + 2)

    def test_css_files_and_inline_styles(self):
        page = (
            '<!doctype html><html><head><meta name="viewport" content="width=device-width">'
            '<link rel="stylesheet" href="css/site.css"></head>'
            '<body><div style="background:url(../img/inline-missing.png)"></div></body></html>'
        )
        css = (
            "a { background: url(../img/missing.png); }\n"
            "@import \"https://fonts.example/x.css\";\n"
            ".b { background: url(../img/ok.png); }\n"
        )
        write_site(self.root, {"index.html": page, "css/site.css": css, "img/ok.png": "x"})
        issues = sitecheck.check(self.root)["issues"]
        text = "\n".join(issues)
        self.assertIn('css/site.css:1: CSS url "../img/missing.png" points to a missing file', text)
        self.assertIn('css/site.css:2: CSS loads "https://fonts.example/x.css" from a remote URL', text)
        self.assertNotIn("ok.png", text)
        self.assertIn('index.html:1: CSS url "../img/inline-missing.png" points to a missing file', text)

    def test_javascript_file_ids_and_lines(self):
        page = (
            '<!doctype html><html><head><meta name="viewport" content="width=device-width"></head>'
            '<body><div id="exists"></div><script src="app.js"></script></body></html>'
        )
        script = "// line one\ndocument.getElementById(\"exists\");\nvar x = document.querySelector(\"#gone\");\n"
        write_site(self.root, {"index.html": page, "app.js": script})
        issues = sitecheck.check(self.root)["issues"]
        self.assertEqual(len(issues), 1)
        self.assertIn('app.js:3: script uses id "gone"', issues[0])

    def test_site_in_subfolder_resolves_from_served_folder(self):
        page = (
            '<!doctype html><html><head><meta name="viewport" content="width=device-width">'
            '<link rel="stylesheet" href="/styles.css"></head>'
            '<body><img src="img/x.png" alt="x"></body></html>'
        )
        write_site(self.root, {
            "public/index.html": page,
            "public/styles.css": ".a { background: url(/img/x.png); }\n",
            "public/img/x.png": "x",
        })
        self.assertEqual(sitecheck.check(self.root)["issues"], [])

    def test_deep_pages_are_skipped(self):
        write_site(self.root, {"a/b/c/page.html": "<img src='x.png'>"})
        self.assertEqual(sitecheck.check(self.root)["pages"], 0)
        self.assertIn("No HTML pages found", sitecheck.report(self.root))

    def test_no_pages(self):
        result = sitecheck.check(self.root)
        self.assertEqual(result["pages"], 0)
        self.assertEqual(result["issues"], [])
        self.assertIn("No HTML pages found", sitecheck.report(self.root))

    def test_check_tool(self):
        self.assertIn("No HTML pages found", tools.run("check", {}, self.root))
        write_site(self.root, {"index.html": '<img src="missing.png">'})
        report = tools.run("check", {}, self.root)
        self.assertIn("Site check found", report)
        self.assertIn("missing.png", report)
        self.assertIn("Folder not found", tools.run("check", {"path": "nope"}, self.root))
        self.assertIn("outside the project folder", tools.run("check", {"path": ".."}, self.root))
        self.assertEqual(tools.run("check", {"path": "."}, self.root), report)

    def test_agent_prompt_lists_check_tool(self):
        text = agent.prompt(self.root)
        self.assertIn('check {"path": "."}', text)
        self.assertIn("built-in website checks", text)
        self.assertIn("run the check tool", text)


if __name__ == "__main__":
    unittest.main()
