"""Run the frozen LLM explanation cases against Ollama on the host."""

import argparse
import csv
import hashlib
import json
import math
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from tempfile import mkdtemp
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
WORKBOOK = HERE / "llm_explanation_benchmark_v1.xlsx"
OLLAMA = "http://127.0.0.1:11434"
sys.path.insert(0, str(HERE.parents[1] / "llm-explainer" / "src"))
from ollama_client import post_json
from prompt import SYSTEM_PROMPT, explanation_schema, parse_explanation


def digest(value):
    return hashlib.sha256(value).hexdigest()


def keyed_rows(sheet, key, required_columns):
    rows = sheet.values
    headers = next(rows, ())
    if key not in headers or not set(required_columns) <= set(headers):
        raise ValueError(f"{sheet.title}: missing expected columns.")
    result = {}
    for number, row in enumerate(rows, 2):
        if all(value is None for value in row):
            continue
        record = dict(zip(headers, row))
        identifier = record.get(key)
        if not isinstance(identifier, str) or not identifier.strip() or identifier in result:
            raise ValueError(f"{sheet.title} row {number}: missing or duplicate {key} {identifier!r}.")
        result[identifier] = record
    return result


def load_cases():
    workbook = load_workbook(WORKBOOK, read_only=True, data_only=True)
    try:
        for sheet in ("Readme", "Config", "Index", "Inputs", "Gold", "Rubric"):
            if sheet not in workbook.sheetnames:
                raise ValueError(f"Missing sheet: {sheet}.")
        config = {name: row["value"] for name, row in
                  keyed_rows(workbook["Config"], "key", ("value",)).items()}
        index = keyed_rows(workbook["Index"], "case_id", ("split", "family", "case focus"))
        inputs = keyed_rows(workbook["Inputs"], "case_id", ("user_content",))
        gold = keyed_rows(workbook["Gold"], "case_id", ())
    finally:
        workbook.close()
    if not index or index.keys() != inputs.keys() or index.keys() != gold.keys():
        raise ValueError("Index, Inputs and Gold must have the same nonempty set of case IDs.")
    options = json.loads(config["options_json"])
    if (not isinstance(config["system_prompt"], str) or not config["system_prompt"].strip()
            or not isinstance(config["model"], str) or not config["model"].strip()
            or not isinstance(options, dict) or set(options) != {"temperature", "num_ctx", "num_predict"}
            or any(config[key] not in ("true", "false") for key in ("think", "stream"))
            or config["stream"] != "false"):
        raise ValueError("Invalid benchmark configuration for non-streaming generation.")
    cases = {}
    for identifier, item in index.items():
        raw = inputs[identifier]["user_content"]
        try:
            content = json.loads(raw)
            if set(content) != {"evidence", "output_schema"}:
                raise ValueError("Expected exactly evidence and output_schema.")
            evidence = content["evidence"]
            context = evidence["database_context"]
            sources = [evidence["reading"], context["asset"], *context["maintenance_history"],
                       *evidence.get("rag_documents", [])]
            evidence_ids = {source["evidence_id"] for source in sources}
            if not all(isinstance(value, str) and value.strip() for value in evidence_ids):
                raise ValueError("Invalid evidence ID.")
            schema = content["output_schema"]
            if schema != explanation_schema(evidence_ids):
                raise ValueError("Output schema differs from the production contract or evidence IDs.")
            if item["split"] not in ("dev", "test") or item["family"] not in ("replay", "fixture"):
                raise ValueError("Unexpected split or family.")
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{identifier}: {error}") from error
        cases[identifier] = {
            "split": item["split"], "family": item["family"], "focus": item["case focus"],
            "raw": raw, "schema": schema, "evidence_ids": evidence_ids, "gold": gold[identifier],
        }
    return config, cases


def utc_now():
    return datetime.now(timezone.utc)


def model_info(tag):
    try:
        with urlopen(f"{OLLAMA}/api/tags", timeout=5) as response:
            models = json.load(response)["models"]
    except (OSError, ValueError, KeyError) as error:
        return None, ("server_unavailable", str(error))
    for model in models:
        if model.get("name") == tag:
            return model.get("digest"), None
    return None, ("model_unavailable", f"{tag} was not found on the local Ollama server.")


def generate(case, request, timeout):
    result = dict(raw_output=None, parsed=None, schema_pass=False, latency_ms=None,
                  completed=False, done_reason=None, error=None)
    payload = {
        **request,
        "messages": [
            {"role": "system", "content": request["system_prompt"]},
            {"role": "user", "content": case["raw"]},
        ],
        "format": case["schema"],
    }
    del payload["system_prompt"]

    def fail(status, error):
        return {**result, "status": status, "error": str(error)}

    start = time.perf_counter()
    try:
        response = post_json(OLLAMA, "chat", payload, timeout)
    except HTTPError as error:
        result["latency_ms"] = round((time.perf_counter() - start) * 1000)
        return fail("model_unavailable" if error.code == 404 else "http_error", error)
    except (TimeoutError, URLError, OSError, ValueError) as error:
        result["latency_ms"] = round((time.perf_counter() - start) * 1000)
        timed_out = isinstance(getattr(error, "reason", error), TimeoutError)
        return fail("timeout" if timed_out else "response_error" if isinstance(error, ValueError)
                    else "transport_error", error)
    result["latency_ms"] = round((time.perf_counter() - start) * 1000)
    if not isinstance(response, dict):
        return fail("response_error", "Expected an Ollama response object.")
    message = response.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    result.update(raw_output=content if isinstance(content, str) else None,
                  done_reason=response.get("done_reason"), completed=response.get("done") is True)
    if result["done_reason"] == "length":
        return fail("truncated", "Ollama reached its generation limit.")
    if not result["completed"] or not isinstance(content, str):
        return fail("response_error", response.get("error", "Missing completed assistant response."))
    try:
        result["parsed"] = json.loads(content)
    except ValueError as error:
        return fail("invalid_json", error)
    try:
        parse_explanation(content, case["evidence_ids"])
    except ValueError as error:
        return fail("schema_error", error)
    return {**result, "status": "ok", "schema_pass": True}


def current_results(run_dir):
    path = run_dir / "results.jsonl"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as source:
        return {record["case_id"]: record for record in map(json.loads, source)}


def run_cases(run_dir, cases, identifiers, request, timeout, model_error):
    previous = current_results(run_dir)
    with (run_dir / "results.jsonl").open("a", encoding="utf-8", buffering=1) as log:
        for identifier in identifiers:
            case = cases[identifier]
            if model_error:
                status, error = model_error
                result = dict(raw_output=None, parsed=None, schema_pass=False, latency_ms=None,
                              completed=False, done_reason=None, status=status, error=error)
            else:
                result = generate(case, request, timeout)
            record = {
                "case_id": identifier, "split": case["split"], "family": case["family"],
                "attempt": previous.get(identifier, {}).get("attempt", 0) + 1,
                "recorded_at": utc_now().isoformat(), "timeout_seconds": timeout, **result,
            }
            print(json.dumps(record, ensure_ascii=False), file=log)
            print(f"{identifier}  {result['status']}  {result['latency_ms']} ms", flush=True)


def safe_cell(value):
    """Keep arbitrary response text inert when the CSV is opened in Excel."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_review(run_dir, cases, identifiers, results):
    fieldnames = ["case_id", "split", "family", "case_focus", "status", "schema_pass",
                  "latency_ms", "raw_output", "error", "review_status"]
    gold_fields = [key for key in cases[identifiers[0]]["gold"] if key != "case_id"]
    fieldnames += [f"gold_{key}" for key in gold_fields]
    fieldnames += ["observation", "cause", "checks", "limits", "notes"]

    # Do not overwrite any CSV that the reviewer might have started grading.
    path = run_dir / "review.csv"
    number = 1
    while path.exists():
        number += 1
        path = run_dir / f"review-{number}.csv"
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for identifier in identifiers:
            case = cases[identifier]
            result = results.get(identifier, {})
            values = {
                "case_id": identifier, "split": case["split"], "family": case["family"],
                "case_focus": case["focus"], "status": result.get("status", "not_run"),
                "review_status": "pending" if result.get("schema_pass") else "technical_failure",
                **{key: result.get(key) for key in ("schema_pass", "latency_ms", "raw_output", "error")},
                **{f"gold_{key}": case["gold"][key] for key in gold_fields},
            }
            writer.writerow({key: safe_cell(value) for key, value in values.items()})
    return path


def summarize(run_dir, cases, identifiers):
    latest = current_results(run_dir)
    groups = {}
    for identifier in identifiers:
        case = cases[identifier]
        group = "dev" if case["split"] == "dev" else f"test/{case['family']}"
        groups.setdefault(group, []).append(latest.get(identifier, {"status": "not_run"}))
    for name, rows in groups.items():
        counts = Counter(row["status"] for row in rows)
        passed = counts["ok"]
        timings = [row["latency_ms"] for row in rows if row.get("completed")]
        print(f"{name}: schema {passed}/{len(rows)}, manual review pending {passed}, "
              f"median completed latency {median(timings) if timings else 'N/A'} ms, "
              f"technical statuses {dict(counts)}")
    return latest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    run = commands.add_parser("run")
    run.add_argument("--split", required=True, choices=["dev", "test"])
    run.add_argument("--family", choices=["replay", "fixture"])
    run.add_argument("--prompt-source", choices=["workbook", "production"], default="production",
                     help="Use the system's production prompt (default) or the workbook baseline.")
    run.add_argument("--timeout", type=float, default=120)
    retry = commands.add_parser("retry")
    retry.add_argument("run_dir", type=Path)
    retry.add_argument("--case", action="append", required=True)
    retry.add_argument("--timeout", type=float, default=120)
    summary = commands.add_parser("summarize")
    summary.add_argument("run_dir", type=Path)
    rag_run = commands.add_parser("rag-run", help="Run the RAG and LLM benchmark.")
    rag_run.add_argument("--split", required=True, choices=["dev", "test"])
    rag_run.add_argument("--workbook", type=Path)
    rag_review = commands.add_parser("rag-review", help="Validate manual review and update the summary.")
    rag_review.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    if args.command == "rag-run":
        from rag_evaluation import WORKBOOK as RAG_WORKBOOK, run_evaluation
        run_evaluation(args.workbook or RAG_WORKBOOK, args.split)
        return
    if args.command == "rag-review":
        from rag_evaluation import review_run
        review_run(args.run_dir)
        return
    if hasattr(args, "timeout") and (not math.isfinite(args.timeout) or args.timeout <= 0):
        parser.error("--timeout must be a positive finite number.")

    config, cases = load_cases()
    if args.command == "validate":
        counts = Counter(f"{case['split']}/{case['family']}" for case in cases.values())
        print(f"Validated {len(cases)} cases: {dict(counts)}")
        print(f"Frozen prompt matches production: {config['system_prompt'] == SYSTEM_PROMPT}")
        return
    request = {
        "model": config["model"], "system_prompt": config["system_prompt"],
        "options": json.loads(config["options_json"]),
        "stream": config["stream"] == "true", "think": config["think"] == "true",
    }
    hashes = {
        "workbook_sha256": digest(WORKBOOK.read_bytes()),
        "production_prompt_sha256": digest(SYSTEM_PROMPT.encode()),
    }
    if args.command == "run":
        if args.prompt_source == "production":
            request["system_prompt"] = SYSTEM_PROMPT
        elif request["system_prompt"] != SYSTEM_PROMPT:
            print("Warning: production prompt differs. Using the frozen workbook version.", file=sys.stderr)
        if not request["system_prompt"].strip():
            parser.error("The selected system prompt is empty.")
        identifiers = [key for key, case in cases.items() if case["split"] == args.split
                       and (args.family is None or case["family"] == args.family)]
        if not identifiers:
            parser.error("No cases match the requested split and family.")
        model_digest, model_error = model_info(request["model"])
        root = HERE / "runs"
        root.mkdir(exist_ok=True)
        run_dir = Path(mkdtemp(prefix=utc_now().strftime("%Y%m%dT%H%M%SZ-"), dir=root))
        manifest = {
            "started_at": utc_now().isoformat(), "workbook_version": config["version"],
            "prompt_source": args.prompt_source,
            "system_prompt_sha256": digest(request["system_prompt"].encode("utf-8")),
            "case_ids": identifiers, "ollama_url": OLLAMA, "model_digest": model_digest, **hashes,
            **{key: value for key, value in request.items() if key != "system_prompt"},
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        selected = identifiers
    else:
        run_dir = args.run_dir.resolve()
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        if hashes["workbook_sha256"] != manifest["workbook_sha256"]:
            parser.error("The run belongs to a different workbook. Restore it or start a new run.")
        identifiers = manifest["case_ids"]
        if args.command == "summarize":
            summarize(run_dir, cases, identifiers)
            return
        # Runs created before the prompt selector used the workbook baseline.
        if manifest.get("prompt_source") == "production":
            request["system_prompt"] = SYSTEM_PROMPT
        if digest(request["system_prompt"].encode("utf-8")) != manifest["system_prompt_sha256"]:
            parser.error("The prompt from the original source has changed. Start a new run.")
        selected = list(dict.fromkeys(args.case))
        previous = current_results(run_dir)
        if any(key not in identifiers or previous.get(key, {}).get("schema_pass") for key in selected):
            parser.error("Retry only failed or missing cases in the original run.")
        model_digest, model_error = model_info(request["model"])
        saved_digest = manifest["model_digest"]
        if saved_digest and model_digest and saved_digest != model_digest:
            parser.error("Model digest changed. Start a new run.")
        if not saved_digest and model_digest:
            manifest["model_digest"] = model_digest
            (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"Run directory: {run_dir}", flush=True)
    run_cases(run_dir, cases, selected, request, args.timeout, model_error)
    latest = summarize(run_dir, cases, identifiers)
    print(f"Review CSV: {export_review(run_dir, cases, identifiers, latest)}")
    return int(any(not latest.get(key, {}).get("schema_pass") for key in identifiers))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, ValueError) as error:
        raise SystemExit(f"Benchmark error: {error}") from error
