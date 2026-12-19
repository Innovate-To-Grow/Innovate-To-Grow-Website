"""Workflows select tests by app, tag or discovery, never by a test module's path.

A refactor that moves or splits a test module must not be able to break CI silently: a hardcoded
`apps.core.tests.services.test_safe_orm` label once failed the (since retired) cli_admin gate with
ModuleNotFoundError on every PR built on the move. The safe_orm gate (now on the core matrix entry) runs
the classes tagged "safe_orm", and the required
smoke run selects the spec by its @required-smoke tag.

Every TypeScript project under pages/ is also type-checked by a CI step, the Playwright specs included.
"""

from __future__ import annotations

import json
import re
import unittest

from scripts.ci.tests.workflow.ci_workflow import (
    REPOSITORY_ROOT,
    WORKFLOW_DIRECTORY,
    load_ci,
    load_yaml,
    run_scripts,
    steps_of,
)

DJANGO_TEST_MODULE = re.compile(r"\bapps\.[a-z_]+\.tests\.[a-z_][\w.]*")
PLAYWRIGHT_SPEC_PATH = re.compile(r"\bplaywright test\b[^\n]*?[\w./-]+\.spec\.ts")


def run_steps():
    for path in sorted(WORKFLOW_DIRECTORY.glob("*.yml")):
        for job_name, job in (load_yaml(path).get("jobs") or {}).items():
            for step in steps_of(job):
                if "run" in step:
                    yield f"{path.name} / {job_name} / {step.get('name', '?')}", step["run"]


class WorkflowTestSelectionTests(unittest.TestCase):
    def test_no_step_names_a_django_test_module(self):
        offenders = [where for where, script in run_steps() if DJANGO_TEST_MODULE.search(script)]
        self.assertEqual(offenders, [], "select Django tests by app label or @tag, not by a test module path")

    def test_no_step_names_a_playwright_spec_file(self):
        offenders = [where for where, script in run_steps() if PLAYWRIGHT_SPEC_PATH.search(script)]
        self.assertEqual(offenders, [], "select Playwright tests by project or --grep @tag, not by a spec path")

    def test_the_safe_orm_gate_runs_the_tagged_tests(self):
        scripts = [script for _, script in run_steps() if "coverage-safe-orm.json" in script]
        self.assertEqual(len(scripts), 1)
        self.assertIn("manage.py test apps --tag safe_orm", scripts[0])
        self.assertIn("--fail-under=100", scripts[0])
        self.assertIn("--branch", scripts[0])
        self.assertIn('--source="$safe_orm"', scripts[0])
        self.assertIn("No test tagged", scripts[0], "a run with no tagged test must fail the gate")

    def test_the_safe_orm_gate_runs_on_the_core_matrix_entry(self):
        job = load_ci()["jobs"]["django-test-coverage"]
        self.assertIn("core", job["strategy"]["matrix"]["app"])
        gates = [step for step in steps_of(job) if "coverage-safe-orm.json" in step.get("run", "")]
        self.assertEqual(len(gates), 1)
        self.assertEqual(gates[0].get("if"), "${{ matrix.app == 'core' }}")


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
