"""Probe which TLS key-exchange group the public hosts negotiate (post-quantum TLS monitoring).

Run by .github/workflows/pqc-tls-probe.yml inside a Debian trixie container (OpenSSL 3.5, which offers
X25519MLKEM768 first). For each host it runs `openssl s_client` twice:
  - default client  -> the group a modern browser gets (expected: X25519MLKEM768);
  - classical-only  -> proves the classical fallback still works for clients without ML-KEM.
It prints one line per host, writes a Markdown table to --summary, and exits 0 always: the workflow raises an alert
(an issue) on mismatches instead of failing. Exit 2 only when the probe client itself cannot do ML-KEM.

    python3 scripts/pqc/probe_tls.py --summary out.md --mismatches out.txt [host ...]
"""

import argparse
import os
import re
import subprocess  # nosec B404 - runs openssl with a fixed argv only
import sys
from dataclasses import dataclass

# The archive shares the API's load balancer (i2g-prod-backend-alb), so its HTTPS listener changes in the same step.
DEFAULT_HOSTS = ("i2g.ucmerced.edu", "api.i2g.ucmerced.edu", "archive.i2g.ucmerced.edu")
EXPECTED_GROUP = os.environ.get("PQC_EXPECTED_GROUP", "X25519MLKEM768")
CLASSICAL_GROUPS = "X25519:P-256"
TIMEOUT_SECONDS = 20


@dataclass(frozen=True)
class Handshake:
    protocol: str  # "TLSv1.3", "TLSv1.2", or "none" when no connection was established
    group: str  # e.g. "X25519MLKEM768", "X25519", "prime256v1", or "none"
    verified: bool  # the server certificate chain verified


@dataclass(frozen=True)
class Probe:
    host: str
    default: Handshake
    classical: Handshake

    @property
    def ok(self) -> bool:
        return self.default.group == EXPECTED_GROUP and self.default.verified and self.classical.protocol != "none"


def parse_handshake(output: str) -> Handshake:
    """The handshake `openssl s_client -brief` reported (OpenSSL 3.5 output format)."""
    if "CONNECTION ESTABLISHED" not in output:
        return Handshake(protocol="none", group="none", verified=False)
    protocol = re.search(r"^Protocol version: (\S+)", output, re.MULTILINE)
    group = re.search(r"^Negotiated TLS1\.3 group: (\S+)", output, re.MULTILINE)
    temp_key = re.search(r"^(?:Peer|Server) Temp Key: (.+)$", output, re.MULTILINE)
    if group:
        name = group.group(1)
    elif temp_key:
        parts = [part.strip() for part in temp_key.group(1).split(",")]
        name = parts[1] if parts[0] == "ECDH" and len(parts) > 1 else parts[0]
    else:
        name = "unknown"
    return Handshake(
        protocol=protocol.group(1) if protocol else "unknown",
        group=name,
        verified=re.search(r"^Verification: OK$", output, re.MULTILINE) is not None,
    )


def _s_client(host: str, groups: str | None) -> str:
    command = ["openssl", "s_client", "-connect", f"{host}:443", "-servername", host, "-brief"]
    if groups:
        command[2:2] = ["-groups", groups]
    try:
        completed = subprocess.run(  # nosec B603 - fixed argv, host from our own list
            command, input="", capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired:
        return "timed out"
    return completed.stdout + completed.stderr


def probe(host: str) -> Probe:
    return Probe(
        host=host,
        default=parse_handshake(_s_client(host, None)),
        classical=parse_handshake(_s_client(host, CLASSICAL_GROUPS)),
    )


def client_supports_mlkem() -> bool:
    listed = subprocess.run(  # nosec B603 B607 - fixed argv
        ["openssl", "list", "-tls-groups"], capture_output=True, text=True, check=False
    ).stdout
    return EXPECTED_GROUP in listed


def describe(result: Probe) -> str:
    return (
        f"{result.host}: protocol={result.default.protocol} group={result.default.group} "
        f"certificate={'verified' if result.default.verified else 'NOT verified'} "
        f"classical_only_client={result.classical.protocol}/{result.classical.group}"
    )


def summary_markdown(results: list[Probe]) -> str:
    rows = [
        "| Host | Protocol | Key exchange | Certificate | Classical-only client | Status |",
        "|---|---|---|---|---|---|",
    ]
    for result in results:
        status = "OK" if result.ok else f"**expected {EXPECTED_GROUP}**"
        certificate = "verified" if result.default.verified else "**not verified**"
        fallback = (
            f"{result.classical.protocol} {result.classical.group}"
            if result.classical.protocol != "none"
            else "**fails**"
        )
        rows.append(
            f"| {result.host} | {result.default.protocol} | {result.default.group} | {certificate} | {fallback} | {status} |"
        )
    return "## Post-quantum TLS probe\n\n" + "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("hosts", nargs="*", default=list(DEFAULT_HOSTS))
    parser.add_argument("--summary", help="append a Markdown table to this file")
    parser.add_argument("--mismatches", help="write one line per host that is not as expected")
    args = parser.parse_args(argv)

    if not client_supports_mlkem():
        print(f"::warning::The probe's OpenSSL cannot offer {EXPECTED_GROUP}; results would be meaningless.")
        return 2
    results = [probe(host) for host in args.hosts]
    for result in results:
        print(("ok " if result.ok else "MISMATCH ") + describe(result))
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as handle:
            handle.write(summary_markdown(results))
    if args.mismatches:
        with open(args.mismatches, "w", encoding="utf-8") as handle:
            handle.writelines(describe(result) + "\n" for result in results if not result.ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
