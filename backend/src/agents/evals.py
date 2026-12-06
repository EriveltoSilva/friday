"""Regression questions (O9; OpenJarvis' evals/, kept to what tells us an update broke the
agent): `evals/regression.json` asked to a model, only its first step, with the real persona
and tools but nothing run. Each case passes or fails on what the model chose to do:

    tools        it must ask for one of these
    no_tools     it must never ask for any of these
    contains / not_contains   what its answer says, when it answers without tools

    uv run task evals [--model M] [--only id,id]
        results in evals/results/<when>-<model>.json; a case that passed last time with the
        same model and fails now is a regression (exit 1)
"""

import argparse
import asyncio
import datetime as dt
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from src.agents import runtime
from src.agents.context import build_chat_context
from src.agents.prompts import PERSONA
from src.agents.providers import model_name
from src.agents.tools import specs
from src.core.config import Settings, get_settings

ROOT = Path(__file__).resolve().parents[2] / "evals"
CASES = ROOT / "regression.json"
RESULTS = ROOT / "results"


@dataclass
class Said:
    role: str
    content: str


def load(path: Path = CASES) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def score(case: dict, text: str, called: list[str]) -> list[str]:
    """What went wrong (nothing: it passed)."""
    problems = []
    want = case.get("tools") or []
    if want and not set(want) & set(called):
        problems.append(f"devia pedir {' ou '.join(want)}; pediu {', '.join(called) or 'nada'}")
    if bad := sorted(set(case.get("no_tools") or []) & set(called)):
        problems.append(f"não devia pedir {', '.join(bad)}")
    said = text.lower()
    if not called:
        missing = [w for w in case.get("contains") or [] if w.lower() not in said]
        if missing:
            problems.append(f"a resposta não diz {', '.join(missing)}")
    if found := [w for w in case.get("not_contains") or [] if w.lower() in said]:
        problems.append(f"a resposta diz {', '.join(found)}")
    return problems


async def ask(settings: Settings, model: str, case: dict) -> dict:
    system, history = build_chat_context(
        user_name="Ana",
        summary="",
        recent=[Said("user", case["question"])],
        budget_chars=settings.chat_context_chars,
        persona=PERSONA,
    )
    info: dict = {}
    text, error = "", None
    try:
        async for piece in runtime.stream_answer(settings, model, system, history, info, specs()):
            text += piece or ""
    except Exception as exc:  # one case failing doesn't stop the others
        error = f"{type(exc).__name__}: {exc}"[:300]
    called = [c["name"] for c in info.get("tool_calls") or []]
    problems = [f"erro: {error}"] if error else score(case, text, called)
    return {
        "id": case["id"],
        "ok": not problems,
        "called": called,
        "problems": problems,
        "answer": text[:400],
    }


async def run(settings: Settings, model: str, cases: list[dict]) -> dict:
    results = [await ask(settings, model, c) for c in cases]
    return {
        "model": model,
        "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "passed": sum(r["ok"] for r in results),
        "total": len(results),
        "cases": results,
    }


def compare(report: dict, previous: dict | None) -> list[str]:
    """The cases that passed last time and fail now."""
    if not previous:
        return []
    before = {c["id"]: c["ok"] for c in previous["cases"]}
    return [c["id"] for c in report["cases"] if before.get(c["id"]) and not c["ok"]]


def _slug(model: str) -> str:
    return re.sub(r"[^a-zA-Z0-9.-]+", "_", model)


def latest(model: str, folder: Path = RESULTS) -> dict | None:
    files = sorted(folder.glob(f"*-{_slug(model)}.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def save(report: dict, folder: Path = RESULTS) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    when = report["at"].replace(":", "").replace("-", "")[:15]
    path = folder / f"{when}-{_slug(report['model'])}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Perguntas de regressão do agente")
    parser.add_argument("--model", help="o modelo (por omissão, o do servidor)")
    parser.add_argument("--only", help="só estes casos (ids separados por vírgulas)")
    args = parser.parse_args(argv)
    settings = settings or get_settings()
    model = args.model or model_name(settings)
    cases = load()
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    previous = latest(model)
    report = asyncio.run(run(settings, model, cases))
    lost = compare(report, previous)
    path = save(report)
    for c in report["cases"]:
        print(("✓ " if c["ok"] else "✗ ") + c["id"] + "".join(f"\n    {p}" for p in c["problems"]))
    print(f"\n{report['passed']}/{report['total']} com {model} · {path.name}")
    if lost:
        print(f"Regressões desde a última vez: {', '.join(lost)}")
    return 1 if lost else 0


if __name__ == "__main__":  # pragma: no cover - the command line
    sys.exit(main())
