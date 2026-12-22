"""Run pip-audit for both CI and the weekly dependency audit."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

SRC = Path(__file__).resolve().parents[3] / "src"

# https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9
# The affected integer division and modulo require ImageMath. The backend
# verifies and resizes images without it. Raise the Pillow floor and remove
# this exception when 13.1.0 is published.
ADVISORY = "GHSA-rr9w-vmjp-9cg9"
EXPIRES_ON = date(2027, 1, 15)


def uses_image_math(src: Path) -> bool:
    for path in src.rglob("*.py"):
        if ".venv" in path.parts:
            continue
        source = path.read_bytes()
        if b"ImageMath" in source or b"_imagingmath" in source:
            print(f"Review Pillow ImageMath usage in {path.relative_to(src)}.", file=sys.stderr)
            return True
    return False


def validated_findings(report: dict, returncode: int) -> list[tuple[str, str, str, list[str]]]:
    """Require a complete pip-audit report consistent with the scanner exit code."""
    dependencies = report["dependencies"]
    if not isinstance(dependencies, list) or not dependencies:
        raise ValueError("empty or invalid dependency list")

    findings = []
    for dependency in dependencies:
        if (
            "skip_reason" in dependency
            or not dependency.get("name")
            or not dependency.get("version")
            or not isinstance(dependency.get("vulns"), list)
        ):
            raise ValueError(f"incomplete audit for {dependency.get('name')}")
        for vuln in dependency["vulns"]:
            findings.append((dependency["name"], dependency["version"], vuln["id"], vuln["fix_versions"]))

    if returncode != int(bool(findings)):
        raise ValueError(f"pip-audit exited {returncode} with {len(findings)} finding(s)")
    return findings


def check_report(report: dict, returncode: int, today: date) -> int:
    findings = validated_findings(report, returncode)
    if not findings:
        print("No known Python vulnerabilities found.")
        return 0

    for package, version, advisory, fixes in findings:
        print(f"- {package} {version} — {advisory} (fix versions: {', '.join(fixes) or 'none listed'})")
    if findings != [("pillow", "13.0.0", ADVISORY, [])]:
        return 1
    if today > EXPIRES_ON:
        print(f"The temporary Pillow exception expired on {EXPIRES_ON}.", file=sys.stderr)
        return 1
    if uses_image_math(SRC):
        return 1
    print(
        f"::warning title=Temporary Pillow exception::{ADVISORY} accepted through {EXPIRES_ON}. "
        "No fix is listed and the backend does not use ImageMath."
    )
    return 0


def main() -> int:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            "requirements.txt",
            "--strict",
            "--progress-spinner",
            "off",
            "-f",
            "json",
        ],
        cwd=SRC,
        stdout=subprocess.PIPE,
        check=False,
    )
    try:
        return check_report(json.loads(result.stdout), result.returncode, date.today())
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        print(f"pip-audit validation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
