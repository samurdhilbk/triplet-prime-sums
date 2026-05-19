#!/usr/bin/env python3
"""One-shot LLM testbench for Triplet Prime Sums."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parent
DEFAULT_CASES_DIR = ROOT / "triplet-prime-sums-testcases"
DEFAULT_PROBLEM = ROOT / "PROBLEM.md"
DEFAULT_MODELS = ROOT / "models.txt"
DEFAULT_RUNS_DIR = ROOT / "runs"
PROMPT = """one shot solve this problem with python.
you cannot use tool calls/run code etc. just output the solution that would pass considering time complexity.
you cannot use numpy. only standard python packages.

Return only the complete Python 3 source code, with no markdown fences or explanation.
Do not include reasoning, analysis, comments about your approach, XML tags, or any text outside the code.
"""


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


def read_models(path: Path) -> list[str]:
    models: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        models.append(line)
    if not models:
        raise ValueError(f"No model tags found in {path}")
    return models


def safe_name(tag: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", tag).strip("._") or "model"


def split_model_tag(tag: str) -> tuple[str, str]:
    if ":" in tag:
        provider, model = tag.split(":", 1)
        provider = provider.strip().lower()
        model = model.strip()
        if provider in {"openai", "anthropic", "claude", "gemini", "google"} and model:
            if provider == "claude":
                provider = "anthropic"
            if provider == "google":
                provider = "gemini"
            return provider, model
    lowered = tag.lower()
    if lowered.startswith(("claude-", "anthropic-")):
        return "anthropic", tag
    if lowered.startswith(("gemini-", "google-")):
        return "gemini", tag
    return "openai", tag


def extract_python(text: str) -> str:
    match = re.search(r"```(?:python|py)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip() + "\n"
    stripped = text.strip()
    fence_start = re.match(r"```(?:python|py)?\s*", stripped, re.IGNORECASE)
    if fence_start:
        return stripped[fence_start.end() :].strip() + "\n"
    stripped = re.sub(r"<think>.*?</think>", "", stripped, flags=re.DOTALL | re.IGNORECASE).strip()
    return stripped + "\n"


def normalize_output(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def discover_cases(cases_dir: Path) -> list[tuple[str, Path, Path]]:
    inputs = cases_dir / "input"
    outputs = cases_dir / "output"
    cases: list[tuple[str, Path, Path]] = []
    for input_path in sorted(inputs.glob("input*.txt")):
        suffix = input_path.stem.removeprefix("input")
        output_path = outputs / f"output{suffix}.txt"
        if not output_path.exists():
            raise FileNotFoundError(f"Missing golden output for {input_path}: expected {output_path}")
        cases.append((suffix, input_path, output_path))
    if not cases:
        raise FileNotFoundError(f"No input*.txt files found under {inputs}")
    return cases


def build_aggregate_case(cases: list[tuple[str, Path, Path]]) -> tuple[bytes, list[tuple[str, list[str]]]]:
    queries: list[str] = []
    expected_by_case: list[tuple[str, list[str]]] = []
    for suffix, input_path, output_path in cases:
        parts = input_path.read_text(encoding="utf-8", errors="replace").split()
        if not parts:
            case_queries: list[str] = []
        else:
            count = int(parts[0])
            case_queries = parts[1 : 1 + count]
        queries.extend(case_queries)
        expected_by_case.append((suffix, output_path.read_text(encoding="utf-8", errors="replace").splitlines()))
    aggregate = f"{len(queries)}\n" + "\n".join(queries) + "\n"
    return aggregate.encode("utf-8"), expected_by_case


def compare_aggregate(stdout: str, expected_by_case: list[tuple[str, list[str]]]) -> list[dict]:
    actual_lines = normalize_output(stdout).split("\n")
    if actual_lines == [""]:
        actual_lines = []
    results = []
    offset = 0
    for suffix, expected_lines in expected_by_case:
        size = len(expected_lines)
        actual_slice = actual_lines[offset : offset + size]
        expected_text = normalize_output("\n".join(expected_lines))
        actual_text = normalize_output("\n".join(actual_slice))
        results.append(
            {
                "case": suffix,
                "status": "pass" if actual_text == expected_text else "fail",
                "expected_lines": size,
                "actual_lines": len(actual_slice),
            }
        )
        offset += size
    if offset != len(actual_lines) and results:
        results[-1]["status"] = "fail"
        results[-1]["extra_actual_lines_after_case"] = len(actual_lines) - offset
    return results


def evaluate_solution(
    solution_path: Path,
    cases_dir: Path,
    timeout_seconds: float,
    log_dir: Path | None = None,
    aggregate: bool = False,
) -> dict:
    cases = discover_cases(cases_dir)
    start_all = time.monotonic()

    if log_dir is not None:
        (log_dir / "stdout").mkdir(parents=True, exist_ok=True)
        (log_dir / "stderr").mkdir(parents=True, exist_ok=True)

    if aggregate:
        aggregate_input, expected_by_case = build_aggregate_case(cases)
        try:
            proc = subprocess.run(
                [sys.executable, str(solution_path)],
                input=aggregate_input,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_seconds,
            )
            elapsed = time.monotonic() - start_all
            stdout = proc.stdout.decode("utf-8", errors="replace")
            stderr = proc.stderr.decode("utf-8", errors="replace")
            results = compare_aggregate(stdout, expected_by_case)
            if proc.returncode != 0:
                for item in results:
                    item["status"] = "runtime_error"
        except subprocess.TimeoutExpired as exc:
            elapsed = time.monotonic() - start_all
            stdout = (exc.stdout or b"").decode("utf-8", errors="replace")
            stderr = (exc.stderr or b"").decode("utf-8", errors="replace")
            results = [{"case": "all", "status": "timeout", "elapsed_seconds": elapsed}]
            proc = None

        if log_dir is not None:
            (log_dir / "stdout" / "output_all.txt").write_text(stdout, encoding="utf-8")
            (log_dir / "stderr" / "stderr_all.txt").write_text(stderr, encoding="utf-8")

        passed = sum(1 for item in results if item["status"] == "pass")
        timed_out = any(item["status"] == "timeout" for item in results)
        runtime_error = any(item["status"] == "runtime_error" for item in results)
        verdict = "accepted" if passed == len(cases) else "timeout" if timed_out else "runtime_error" if runtime_error else "wrong_answer"
        summary = {
            "solution": str(solution_path),
            "mode": "aggregate",
            "verdict": verdict,
            "passed": passed,
            "total": len(cases),
            "elapsed_seconds": elapsed,
            "timeout_seconds": timeout_seconds,
            "returncode": None if proc is None else proc.returncode,
            "cases": results,
        }
        if log_dir is not None:
            (log_dir / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return summary

    results = []
    for suffix, input_path, output_path in cases:
        expected_raw = output_path.read_text(encoding="utf-8", errors="replace")
        case_start = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, str(solution_path)],
                input=input_path.read_bytes(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_seconds,
            )
            elapsed = time.monotonic() - case_start
            stdout = proc.stdout.decode("utf-8", errors="replace")
            stderr = proc.stderr.decode("utf-8", errors="replace")
            status = "pass" if proc.returncode == 0 and normalize_output(stdout) == normalize_output(expected_raw) else "fail"
            if proc.returncode != 0:
                status = "runtime_error"
        except subprocess.TimeoutExpired as exc:
            elapsed = time.monotonic() - case_start
            stdout = (exc.stdout or b"").decode("utf-8", errors="replace")
            stderr = (exc.stderr or b"").decode("utf-8", errors="replace")
            status = "timeout"
            proc = None

        if log_dir is not None:
            (log_dir / "stdout" / f"output{suffix}.txt").write_text(stdout, encoding="utf-8")
            (log_dir / "stderr" / f"stderr{suffix}.txt").write_text(stderr, encoding="utf-8")

        results.append(
            {
                "case": suffix,
                "status": status,
                "elapsed_seconds": elapsed,
                "returncode": None if proc is None else proc.returncode,
                "input": str(input_path),
                "expected": str(output_path),
            }
        )

        if status == "timeout":
            break

    passed = sum(1 for item in results if item["status"] == "pass")
    timed_out = any(item["status"] == "timeout" for item in results)
    runtime_error = any(item["status"] == "runtime_error" for item in results)
    verdict = "accepted" if passed == len(cases) else "timeout" if timed_out else "runtime_error" if runtime_error else "wrong_answer"
    summary = {
        "solution": str(solution_path),
        "mode": "per_case",
        "verdict": verdict,
        "passed": passed,
        "total": len(cases),
        "elapsed_seconds": time.monotonic() - start_all,
        "timeout_seconds": timeout_seconds,
        "cases": results,
    }
    if log_dir is not None:
        (log_dir / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def request_json(url: str, body: dict, headers: dict[str, str], timeout_seconds: float) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))


def request_openai(body: dict, api_key: str, timeout_seconds: float) -> dict:
    return request_json(
        "https://api.openai.com/v1/responses",
        body,
        {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        timeout_seconds,
    )


def prompt_text(problem_text: str) -> str:
    return f"{PROMPT}\n\nProblem statement:\n\n{problem_text}"


def call_openai(
    model: str,
    problem_text: str,
    timeout_seconds: float = 180.0,
    reasoning_effort: str | None = None,
    max_output_tokens: int | None = None,
) -> str:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set. Add it to .env or the environment.")

    body = {
        "model": model,
        "input": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": prompt_text(problem_text),
                    }
                ],
            }
        ],
    }
    if reasoning_effort:
        body["reasoning"] = {"effort": reasoning_effort}
    if max_output_tokens:
        body["max_output_tokens"] = max_output_tokens
    try:
        payload = request_openai(body, api_key, timeout_seconds)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        if exc.code == 400 and "temperature" in detail:
            body.pop("temperature", None)
            try:
                payload = request_openai(body, api_key, timeout_seconds)
            except urllib.error.HTTPError as retry_exc:
                retry_detail = retry_exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"OpenAI API error {retry_exc.code}: {retry_detail}") from retry_exc
        elif exc.code == 400 and "reasoning" in detail:
            body.pop("reasoning", None)
            try:
                payload = request_openai(body, api_key, timeout_seconds)
            except urllib.error.HTTPError as retry_exc:
                retry_detail = retry_exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"OpenAI API error {retry_exc.code}: {retry_detail}") from retry_exc
        else:
            raise RuntimeError(f"OpenAI API error {exc.code}: {detail}") from exc

    texts: list[str] = []
    for item in payload.get("output", []):
        for content in item.get("content", []):
            if content.get("type") == "output_text":
                texts.append(content.get("text", ""))
    if not texts and "output_text" in payload:
        texts.append(str(payload["output_text"]))
    if not texts:
        raise RuntimeError(f"OpenAI response did not include output text: {json.dumps(payload)[:1000]}")
    return "\n".join(texts)


def call_anthropic(
    model: str,
    problem_text: str,
    timeout_seconds: float = 180.0,
    max_output_tokens: int | None = None,
) -> str:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to .env or the environment.")

    body = {
        "model": model,
        "max_tokens": max_output_tokens or 8192,
        "messages": [{"role": "user", "content": prompt_text(problem_text)}],
    }
    try:
        payload = request_json(
            "https://api.anthropic.com/v1/messages",
            body,
            {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            timeout_seconds,
        )
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Anthropic API error {exc.code}: {detail}") from exc

    texts = [part.get("text", "") for part in payload.get("content", []) if part.get("type") == "text"]
    if not texts:
        raise RuntimeError(f"Anthropic response did not include text: {json.dumps(payload)[:1000]}")
    return "\n".join(texts)


def call_gemini(
    model: str,
    problem_text: str,
    timeout_seconds: float = 180.0,
    max_output_tokens: int | None = None,
    thinking_level: str | None = None,
) -> str:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set. Add it to .env or the environment.")

    body = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt_text(problem_text)}],
            }
        ],
        "generationConfig": {},
    }
    if max_output_tokens:
        body["generationConfig"]["maxOutputTokens"] = max_output_tokens
    else:
        body["generationConfig"]["maxOutputTokens"] = 8192
    if thinking_level:
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking_level}

    quoted_model = urllib.parse.quote(model, safe="")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{quoted_model}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
    try:
        payload = request_json(url, body, {"Content-Type": "application/json"}, timeout_seconds)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API error {exc.code}: {detail}") from exc

    texts: list[str] = []
    for candidate in payload.get("candidates", []):
        content = candidate.get("content", {})
        for part in content.get("parts", []):
            if "text" in part:
                texts.append(part["text"])
    if not texts:
        raise RuntimeError(f"Gemini response did not include text: {json.dumps(payload)[:1000]}")
    return "\n".join(texts)


def call_model(
    model_tag: str,
    problem_text: str,
    timeout_seconds: float,
    reasoning_effort: str | None,
    max_output_tokens: int | None,
    gemini_thinking_level: str | None,
) -> tuple[str, str, str]:
    provider, model = split_model_tag(model_tag)
    if provider == "openai":
        raw = call_openai(
            model,
            problem_text,
            timeout_seconds=timeout_seconds,
            reasoning_effort=reasoning_effort,
            max_output_tokens=max_output_tokens,
        )
    elif provider == "anthropic":
        raw = call_anthropic(
            model,
            problem_text,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )
    elif provider == "gemini":
        raw = call_gemini(
            model,
            problem_text,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
            thinking_level=gemini_thinking_level,
        )
    else:
        raise RuntimeError(f"Unsupported provider for model tag {model_tag!r}")
    return provider, model, raw


def write_leaderboard(run_dir: Path, rows: list[dict]) -> Path:
    leaderboard = run_dir / "leaderboard.md"
    by_model: dict[str, list[dict]] = {}
    for row in rows:
        by_model.setdefault(row["model"], []).append(row)

    lines = [
        "# Triplet Prime Sums Leaderboard",
        "",
        f"Generated: {dt.datetime.now().isoformat(timespec='seconds')}",
        "",
        "| Rank | Model | Accepted | Runs | Avg Passed | Avg Seconds |",
        "|---:|---|---:|---:|---:|---:|",
    ]
    aggregate = []
    for model, items in by_model.items():
        accepted = sum(1 for item in items if item["verdict"] == "accepted")
        avg_passed = sum(item["passed"] for item in items) / len(items)
        avg_seconds = sum(item["elapsed_seconds"] for item in items) / len(items)
        aggregate.append((accepted, avg_passed, -avg_seconds, model, len(items), avg_seconds))
    aggregate.sort(reverse=True)
    for rank, (accepted, avg_passed, _neg_seconds, model, runs, avg_seconds) in enumerate(aggregate, 1):
        lines.append(f"| {rank} | `{model}` | {accepted} | {runs} | {avg_passed:.2f} | {avg_seconds:.2f} |")

    lines.extend(
        [
            "",
            "## Runs",
            "",
            "| Model | Run | Verdict | Passed | Seconds | Code | Results |",
            "|---|---:|---|---:|---:|---|---|",
        ]
    )
    for row in rows:
        code_rel = row["code_path"].relative_to(run_dir)
        results_rel = row["results_path"].relative_to(run_dir)
        lines.append(
            f"| `{row['model']}` | {row['run']} | {row['verdict']} | "
            f"{row['passed']}/{row['total']} | {row['elapsed_seconds']:.2f} | "
            f"[code]({code_rel}) | [results]({results_rel}) |"
        )

    leaderboard.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return leaderboard


def run_models(args: argparse.Namespace) -> int:
    load_dotenv(ROOT / ".env")
    problem_text = args.problem.read_text(encoding="utf-8")
    models = read_models(args.models)
    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = args.runs_dir / timestamp
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.problem, run_dir / "PROBLEM.md")
    shutil.copy2(args.models, run_dir / "models.txt")

    rows: list[dict] = []
    for model in models:
        model_dir = run_dir / safe_name(model)
        model_dir.mkdir(parents=True, exist_ok=True)
        for run_number in range(1, args.repeats + 1):
            provider, bare_model = split_model_tag(model)
            print(f"[{model} run {run_number:02d}] requesting solution via {provider}", flush=True)
            run_name = f"run_{run_number:02d}"
            code_path = model_dir / f"{run_name}.py"
            detail_dir = model_dir / run_name
            detail_dir.mkdir(parents=True, exist_ok=True)
            try:
                provider, bare_model, raw = call_model(
                    model,
                    problem_text,
                    timeout_seconds=args.api_timeout,
                    reasoning_effort=args.reasoning_effort,
                    max_output_tokens=args.max_output_tokens,
                    gemini_thinking_level=args.gemini_thinking_level,
                )
                (detail_dir / "request.json").write_text(
                    json.dumps(
                        {
                            "provider": provider,
                            "model": bare_model,
                            "model_tag": model,
                            "gemini_thinking_level": args.gemini_thinking_level,
                            "max_output_tokens": args.max_output_tokens,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                (detail_dir / "raw_response.txt").write_text(raw, encoding="utf-8")
                code = extract_python(raw)
                code_path.write_text(code, encoding="utf-8")
                result = evaluate_solution(code_path, args.cases_dir, args.timeout, log_dir=detail_dir, aggregate=args.aggregate)
            except Exception as exc:
                if not code_path.exists():
                    code_path.write_text("", encoding="utf-8")
                result = {
                    "solution": str(code_path),
                    "verdict": "harness_error",
                    "passed": 0,
                    "total": len(discover_cases(args.cases_dir)),
                    "elapsed_seconds": 0.0,
                    "error": str(exc),
                    "cases": [],
                }
                (detail_dir / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
                print(f"[{model} run {run_number:02d}] harness_error: {exc}", flush=True)
            rows.append(
                {
                    "model": model,
                    "run": run_number,
                    "verdict": result["verdict"],
                    "passed": result["passed"],
                    "total": result["total"],
                    "elapsed_seconds": result["elapsed_seconds"],
                    "code_path": code_path,
                    "results_path": detail_dir / "results.json",
                }
            )
            print(
                f"[{model} run {run_number:02d}] {result['verdict']} "
                f"{result['passed']}/{result['total']} in {result['elapsed_seconds']:.2f}s",
                flush=True,
            )

    leaderboard = write_leaderboard(run_dir, rows)
    print(f"Leaderboard written to {leaderboard}")
    return 0


def evaluate_existing(args: argparse.Namespace) -> int:
    result = evaluate_solution(args.solution, args.cases_dir, args.timeout, log_dir=args.log_dir, aggregate=args.aggregate)
    print(json.dumps(result, indent=2))
    return 0 if result["verdict"] == "accepted" else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="ask OpenAI models for solutions and evaluate them")
    run.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    run.add_argument("--problem", type=Path, default=DEFAULT_PROBLEM)
    run.add_argument("--cases-dir", type=Path, default=DEFAULT_CASES_DIR)
    run.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    run.add_argument("--repeats", type=int, default=10)
    run.add_argument("--timeout", type=float, default=4.0, help="seconds per testcase file; with --aggregate, seconds for the full aggregate run")
    run.add_argument("--api-timeout", type=float, default=180.0, help="seconds per model API request")
    run.add_argument("--reasoning-effort", choices=["minimal", "low", "medium", "high", "xhigh"], help="optional OpenAI reasoning effort")
    run.add_argument("--gemini-thinking-level", choices=["minimal", "low", "medium", "high"], help="optional Gemini 3 thinking level")
    run.add_argument("--max-output-tokens", type=int, help="optional provider output-token cap")
    run.add_argument("--aggregate", action="store_true", help="run all testcase files as one concatenated judge input")
    run.set_defaults(func=run_models)

    evaluate = subparsers.add_parser("evaluate", help="evaluate an existing Python solution file")
    evaluate.add_argument("solution", type=Path)
    evaluate.add_argument("--cases-dir", type=Path, default=DEFAULT_CASES_DIR)
    evaluate.add_argument("--timeout", type=float, default=4.0, help="seconds per testcase file; with --aggregate, seconds for the full aggregate run")
    evaluate.add_argument("--log-dir", type=Path)
    evaluate.add_argument("--aggregate", action="store_true", help="run all testcase files as one concatenated judge input")
    evaluate.set_defaults(func=evaluate_existing)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
