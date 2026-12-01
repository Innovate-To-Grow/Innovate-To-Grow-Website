"""Every TypeScript project under pages/ is type-checked by a CI step."""

from __future__ import annotations

import json
import re
import unittest

from .ci_workflow import REPOSITORY_ROOT, load_ci, run_scripts

PAGES = REPOSITORY_ROOT / "pages"


def _jsonc(path):
    """Parse a tsconfig: JSON plus // and /* */ comments (outside strings) and trailing commas."""
    text, out, i = path.read_text(encoding="utf-8"), [], 0
    while i < len(text):
        if text[i] == '"':
            end = i + 1
            while text[end] != '"':
                end += 2 if text[end] == "\\" else 1
            out.append(text[i : end + 1])
            i = end + 1
        elif text.startswith("//", i):
            i = text.find("\n", i) if "\n" in text[i:] else len(text)
        elif text.startswith("/*", i):
            i = text.index("*/", i) + 2
        else:
            out.append(text[i])
            i += 1
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", "".join(out)))


class FrontendTypeCheckCoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = run_scripts(load_ci()["jobs"]["frontend-static"])

    def test_the_build_type_checks_the_referenced_projects(self) -> None:
        # `npm run build` is `tsc -b && vite build`; tsc -b checks every project tsconfig.json references.
        build = json.loads((PAGES / "package.json").read_text(encoding="utf-8"))["scripts"]["build"]
        self.assertTrue(build.startswith("tsc -b"), build)
        self.assertIn("npm run build", self.script)

    def test_every_other_tsconfig_has_its_own_tsc_step(self) -> None:
        referenced = {ref["path"].removeprefix("./") for ref in _jsonc(PAGES / "tsconfig.json")["references"]}
        standalone = sorted(p.name for p in PAGES.glob("tsconfig*.json") if p.name != "tsconfig.json")
        self.assertIn("tsconfig.e2e.json", standalone, "the Playwright specs need a type-checked project")
        for name in standalone:
            if name in referenced:
                continue
            with self.subTest(tsconfig=name):
                self.assertRegex(self.script, rf"tsc --noEmit -p {re.escape(name)}\b")

    def test_the_e2e_project_covers_the_specs_and_the_playwright_config(self) -> None:
        include = set(_jsonc(PAGES / "tsconfig.e2e.json")["include"])
        self.assertLessEqual({"e2e", "playwright.config.ts"}, include)


if __name__ == "__main__":
    unittest.main()
