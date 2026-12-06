"""Known vulnerabilities in our dependencies, for the security CI.

    python3 .github/scripts/audit.py python <requirements.txt>   pip-audit (any finding)
    python3 .github/scripts/audit.py npm <folder>                npm audit (high, critical)

A finding fails the build unless .github/audit-exceptions.json excuses it: an entry with
`where` (python, frontend, desktop), `package` or `id` (GHSA-..., PYSEC-..., CVE-...),
`until` (a date) and `why`. An exception past its date fails the build too: it must be
looked at again, not forgotten.
"""

import datetime as dt
import json
import pathlib
import re
import subprocess
import sys

EXCEPTIONS = pathlib.Path(__file__).resolve().parent.parent / "audit-exceptions.json"
GRAVE = {"high", "critical"}


def exceptions(where: str, today: dt.date) -> tuple[list[dict], list[dict]]:
    valid, expired = [], []
    for e in json.loads(EXCEPTIONS.read_text()):
        if e["where"] != where:
            continue
        (valid if dt.date.fromisoformat(e["until"]) >= today else expired).append(e)
    return valid, expired


def excused(rules: list[dict], package: str, ids: set[str]) -> bool:
    return any(r.get("package") == package or r.get("id") in ids for r in rules)


def python_findings(requirements: str) -> list[tuple[str, set[str], str]]:
    out = subprocess.run(
        ["pip-audit", "-r", requirements, "--no-deps", "--disable-pip", "-f", "json"],
        capture_output=True, text=True,
    )  # fmt: skip
    found = []
    for dep in json.loads(out.stdout or "{}").get("dependencies", []):
        for v in dep.get("vulns", []):
            ids = {v["id"], *v.get("aliases", [])}
            fix = ", ".join(v.get("fix_versions") or []) or "sem correção"
            found.append((dep["name"], ids, f"{dep['name']} {dep['version']}: {v['id']} ({fix})"))
    return found


def npm_findings(folder: str) -> list[tuple[str, set[str], str]]:
    out = subprocess.run(["npm", "audit", "--json"], cwd=folder, capture_output=True, text=True)
    found = []
    for name, v in json.loads(out.stdout or "{}").get("vulnerabilities", {}).items():
        if v["severity"] not in GRAVE:
            continue
        ids = {
            m.group(0)
            for via in v["via"] if isinstance(via, dict)
            for m in [re.search(r"GHSA-[\w-]+", via.get("url", ""))] if m
        }  # fmt: skip
        found.append((name, ids, f"{name} {v.get('range', '')} ({v['severity']}): {', '.join(sorted(ids))}"))
    return found


def main(kind: str, target: str) -> int:
    where = "python" if kind == "python" else pathlib.Path(target).resolve().name
    rules, expired = exceptions(where, dt.date.today())
    found = python_findings(target) if kind == "python" else npm_findings(target)
    failing = [line for package, ids, line in found if not excused(rules, package, ids)]
    for line in [line for package, ids, line in found if excused(rules, package, ids)]:
        print(f"desculpado (audit-exceptions.json): {line}")
    for e in expired:
        print(f"EXCEÇÃO EXPIRADA em {e['until']}: {e.get('package') or e.get('id')} — {e['why']}")
    for line in failing:
        print(f"VULNERÁVEL: {line}")
    if not failing and not expired:
        print(f"{where}: sem vulnerabilidades por resolver")
    return 1 if failing or expired else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
