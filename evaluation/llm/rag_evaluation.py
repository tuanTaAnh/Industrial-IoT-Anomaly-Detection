"""Evaluate saved SKAB cases using the production retriever and Ollama client."""

import csv
import hashlib
import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median
from tempfile import mkdtemp
from urllib.request import urlopen
from unittest.mock import patch

from openpyxl import load_workbook

from prompt import PROMPT_PATH, SYSTEM_PROMPT

HERE = Path(__file__).resolve().parent
WORKBOOK = HERE / "benchmark" / "llm_explanation_benchmark_v4_pilot.xlsx"
SMOKE_CASES = {"V4-01", "V4-15", "V4-19", "V4-20"}
ROOT = HERE.parents[1]
CORPUS = ROOT / "llm-explainer" / "rag"
TOP_K = 3
METRICS = ("hit_at_3", "recall_at_3", "context_precision_at_3")
CRITERIA = ("observation", "cause", "checks", "limits")
REVIEW_FIELDS = ("run_id", "case_id", *CRITERIA, "verdict", "comment", "reviewer")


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


def utc_now():
    return datetime.now(timezone.utc)


def load_cases(path, inputs_path):
    with inputs_path.open(encoding="utf-8-sig") as source:
        payloads = {}
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            case_id = row.get("case_id")
            if not isinstance(case_id, str) or not case_id.strip() or case_id in payloads:
                raise ValueError(f"{inputs_path.name} line {number}: missing or duplicate case_id.")
            payloads[case_id] = row

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        questions = keyed_rows(workbook["Questions"], "Case ID",
                               ("Scenario", "Question", "Sample answer", "What to check", "Data source"))
        gold = keyed_rows(workbook["RAG"], "Case ID", ("Expected evidence ID", "Why this source is relevant"))
    finally:
        workbook.close()
    if questions.keys() != payloads.keys() or questions.keys() != gold.keys():
        raise ValueError("Questions, RAG and JSONL must have identical case IDs.")
    if not payloads:
        raise ValueError("Expected at least one synthetic SKAB case.")

    cases = []
    for case_id, question in questions.items():
        row = payloads[case_id]
        evidence = row["evidence"]
        if (row["split"] != "test" or row["family"] != "synthetic"
                or row["question"] != question["Question"] or row["case_focus"] != question["Scenario"]
                or evidence["machine_id"] != "PUMP-01" or "rag_documents" in evidence
                or "sensors" not in evidence["reading"]):
            raise ValueError(f"{case_id}: expected matching v4 metadata and pre-retrieval SKAB evidence.")
        expected = gold[case_id]["Expected evidence ID"]
        reason = gold[case_id]["Why this source is relevant"]
        if not isinstance(expected, str) or not expected.strip() or not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{case_id}: missing expected source or relevance rationale.")
        cases.append({
            **{key: row[key] for key in ("case_id", "split", "family", "case_focus", "evidence")},
            "reference": {"question": question["Question"], "sample_answer": question["Sample answer"],
                          "criteria": question["What to check"], "data_source": question["Data source"]},
            "gold": {"relevant_evidence_ids": [] if expected == "No required source" else [expected],
                     "reason": reason},
        })
    return cases


def retrieval_metrics(gold_ids, returned_ids, status):
    if not gold_ids:
        return {"status": "N/A", **dict.fromkeys(METRICS)}
    if status == "retrieval_error":
        return {"status": status, **dict.fromkeys(METRICS)}
    gold = set(gold_ids)
    matched = set()
    precisions = []
    for rank, evidence_id in enumerate(returned_ids[:TOP_K], 1):
        if evidence_id in gold and evidence_id not in matched:
            matched.add(evidence_id)
            precisions.append(len(matched) / rank)
    return {
        "status": "scored", "hit_at_3": int(bool(matched)), "recall_at_3": len(matched) / len(gold),
        "context_precision_at_3": mean(precisions) if precisions else 0,
    }


def generation(url, model, evidence, timeout):
    import ollama_client

    trace = {"request": None, "response": None}
    send = ollama_client.post_json

    def capture(base_url, endpoint, payload, timeout):
        trace["request"] = payload
        trace["response"] = send(base_url, endpoint, payload, timeout)
        return trace["response"]

    started = time.perf_counter()
    parsed, error = None, None
    with patch.object(ollama_client, "post_json", capture):
        try:
            parsed = ollama_client.explain(url, model, evidence, timeout)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            error = f"{type(exc).__name__}: {exc}"
    response = trace["response"]
    message = response.get("message", {}) if isinstance(response, dict) else {}
    raw = message.get("content") if isinstance(message, dict) else None
    has_answer = isinstance(raw, str) and bool(raw.strip())
    request = trace["request"]
    return {
        "generation_status": "ok" if parsed is not None else "invalid_response" if has_answer else "generation_error",
        "generation_error": error, "generation_latency_ms": round(1000 * (time.perf_counter() - started), 2),
        "status": "ok" if parsed is not None else "generation_error",
        "schema_pass": parsed is not None, "parsed": parsed, "raw_output": raw,
        "done_reason": response.get("done_reason") if isinstance(response, dict) else None,
        "request": request,
        "output_schema": request["format"] if request else None,
        "generation_options": {key: request[key] for key in ("options", "stream", "think")} if request else None,
        "prompt_sha256": digest(request["messages"][0]["content"].encode()) if request else None,
        "latency_ms": round(1000 * (time.perf_counter() - started), 2),
    }


def indexed_corpus():
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(connect_timeout=5, row_factory=dict_row) as conn:
        return conn.execute("""
            SELECT evidence_id, source_file, source_type, document_date::text, machine_id,
                   model_name, fault_type, embedding_model,
                   md5(content) AS content_md5, md5(embedding::text) AS vector_md5
            FROM rag_documents ORDER BY evidence_id
        """).fetchall()


def corpus_identity():
    source = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    sources = [{"file": item["file"], "sha256": digest((CORPUS / "raw" / item["file"]).read_bytes())}
               for item in source]
    try:
        rows, error = indexed_corpus(), None
    except Exception as exc:
        # A failed index read must not stop the per-case fallback generation.
        rows, error = None, f"{type(exc).__name__}: {exc}"
    return {
        "source_manifest_sha256": digest((CORPUS / "manifest.json").read_bytes()),
        "source_documents": sources, "indexed_rows": rows,
        "index_sha256": digest(json.dumps(rows, sort_keys=True).encode()) if rows is not None else None,
        "index_error": error,
    }


def model_digests(url, model_names):
    try:
        with urlopen(f"{url.rstrip('/')}/api/tags", timeout=5) as response:
            rows = json.load(response)["models"]
        available = {row["name"]: row.get("digest") for row in rows}
        return {name: available.get(name) for name in model_names}
    except (OSError, KeyError, TypeError, ValueError):
        return dict.fromkeys(model_names)


def evaluate_case(case, url, model, timeout):
    import psycopg
    from retrieval import retrieval_query, retrieve_documents

    evidence = case["evidence"].copy()
    started = time.perf_counter()
    query, documents, error = None, [], None
    try:
        query = retrieval_query(evidence)
        documents = retrieve_documents(url, evidence, query=query)
        evidence["rag_documents"] = documents
        status = "ok" if documents else "no_documents"
    except (psycopg.Error, OSError, KeyError, TypeError, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
        status = "retrieval_error"
    latency = round(1000 * (time.perf_counter() - started), 2)
    ids = [document["evidence_id"] for document in documents]
    return {
        **case, "evidence": evidence, "retrieval_query": query,
        "retrieved_documents": [{**doc, "rank": rank} for rank, doc in enumerate(documents, 1)],
        "retrieval_status": status, "retrieval_error": error, "retrieval_latency_ms": latency,
        "retrieval_metrics": retrieval_metrics(case["gold"]["relevant_evidence_ids"], ids, status),
        **generation(url, model, evidence, timeout),
    }


def summary(run_id, rows, reviews):
    def group(group_rows):
        scored = [row["retrieval_metrics"] for row in group_rows if row["retrieval_metrics"]["status"] == "scored"]
        counts = Counter(row["retrieval_metrics"]["status"] for row in group_rows)
        ids = {case["case_id"] for case in group_rows}
        group_reviews = [row for row in reviews if row["case_id"] in ids]
        verdicts = Counter(row["verdict"] for row in group_reviews)
        return {
            "cases": len(group_rows), "retrieval_metric_denominator": len(scored),
            **{metric: mean(row[metric] for row in scored) if scored else None for metric in METRICS},
            "empty_gold_cases": sum(not row["gold"]["relevant_evidence_ids"] for row in group_rows),
            "retrieval_metric_na": counts["N/A"],
            "retrieval_errors": sum(row["retrieval_status"] == "retrieval_error" for row in group_rows),
            "retrieval_no_documents": sum(row["retrieval_status"] == "no_documents" for row in group_rows),
            "schema_pass": sum(row["schema_pass"] for row in group_rows),
            "generation_errors": sum(row["generation_status"] == "generation_error" for row in group_rows),
            "median_retrieval_latency_ms": median(row["retrieval_latency_ms"] for row in group_rows) if group_rows else None,
            "median_generation_latency_ms": median(row["generation_latency_ms"] for row in group_rows) if group_rows else None,
            "review": {key: verdicts[key] for key in ("PASS", "FAIL", "ERROR")},
            "review_pending": len(group_rows) - sum(verdicts.values()),
            "criteria": {name: {"passed": sum(row[name] == "1" for row in group_reviews),
                                "graded": sum(row[name] in {"0", "1"} for row in group_reviews)}
                         for name in CRITERIA},
        }

    test = [row for row in rows if row["split"] == "test"]
    dev = [row for row in rows if row["split"] == "dev"]
    return {"run_id": run_id, "dev": group(dev), "test": group(test),
            "test_by_family": {family: group([row for row in test if row["family"] == family])
                               for family in ("replay", "synthetic")}}


def save_summary(path, rows, reviews=()):
    result = summary(path.name, rows, reviews)
    (path / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


def review_run(path):
    rows = [json.loads(line) for line in (path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    with (path / "review.csv").open(newline="", encoding="utf-8-sig") as file:
        reviews = list(csv.DictReader(file))
    by_id = {row["case_id"]: row for row in rows if row["split"] == "test"}
    if len(reviews) != len(by_id) or {row["case_id"] for row in reviews} != by_id.keys() or not by_id:
        raise ValueError("Review must contain each completed test case exactly once.")
    for review in reviews:
        case = by_id[review["case_id"]]
        scores = [review[key] for key in CRITERIA]
        has_answer = isinstance(case["raw_output"], str) and bool(case["raw_output"].strip())
        verdict = ("ERROR" if not has_answer else "PASS"
                   if case["schema_pass"] and scores == ["1"] * len(scores) else "FAIL")
        if (review["run_id"] != path.name or not review["comment"].strip()
                or review["verdict"] != verdict
                or any(score not in ("", "0", "1") for score in scores)
                or (case["schema_pass"] and "" in scores) or (not has_answer and any(scores))):
            raise ValueError(f"{case['case_id']}: invalid review or verdict.")
    save_summary(path, rows, reviews)


def check_index(corpus, cases, url):
    from retrieval import retrieval_query, retrieve_documents

    rows = corpus["indexed_rows"]
    if rows is None:
        raise ValueError(f"Cannot read the RAG index: {corpus['index_error']}")
    required = {source for case in cases for source in case["gold"]["relevant_evidence_ids"]}
    missing = required - {row["evidence_id"] for row in rows}
    if missing:
        raise ValueError(f"Expected IDs missing from the index: {', '.join(sorted(missing))}. Re-ingest the corpus.")

    evidence = next(case["evidence"] for case in cases if case["case_id"] == "V4-01")
    query = "Interpreting changes in motor current using supply voltage, motor ratings and operating load."
    probe_ids = [
        document["evidence_id"]
        for document in retrieve_documents(url, evidence, query=query, limit=None)
    ]
    filtered = required - set(probe_ids)
    if filtered:
        raise ValueError(f"Expected IDs ineligible for PUMP-01: {', '.join(sorted(filtered))}. Check routing and embeddings.")
    target = "DOE-MOTOR-CURRENT-LOAD"
    case_query = retrieval_query(evidence)
    case_ids = [doc["evidence_id"] for doc in retrieve_documents(url, evidence, query=case_query, limit=None)]

    def probe_result(text, ids):
        rank = ids.index(target) + 1
        return {"query": text, "top_3": ids[:TOP_K], "expected_rank": rank,
                "status": "hit" if rank <= TOP_K else "ranking_miss"}

    direct = probe_result(query, probe_ids)
    normal = probe_result(case_query, case_ids)
    print(f"Index checked: {len(required)} expected IDs are eligible. "
          f"Motor current source ranks {direct['expected_rank']} for the probe "
          f"and {normal['expected_rank']} for V4-01.", flush=True)
    return {
        "expected_ids": sorted(required),
        "motor_current_probe": direct,
        "v4_01_query_probe": normal,
    }


def run_evaluation(path, inputs_path, split):
    from retrieval import EMBEDDING_MODEL

    workbook_hash = digest(path.read_bytes())
    inputs_hash = digest(inputs_path.read_bytes())
    cases = load_cases(path, inputs_path)
    if (digest(path.read_bytes()) != workbook_hash or digest(inputs_path.read_bytes()) != inputs_hash):
        raise ValueError("Benchmark input changed during loading.")
    selected = [case for case in cases if split == "test" or case["case_id"] in SMOKE_CASES]
    if split == "smoke" and {case["case_id"] for case in selected} != SMOKE_CASES:
        raise ValueError("The four expected smoke cases are required.")
    url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    model = "qwen3.5:4b"
    timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))
    corpus = corpus_identity()
    index_check = check_index(corpus, cases, url)
    root = HERE / "runs"
    root.mkdir(exist_ok=True)
    folder = Path(mkdtemp(prefix=utc_now().strftime("%Y%m%dT%H%M%SZ-"), dir=root))
    manifest = {
        "run_id": folder.name, "started_at": utc_now().isoformat(), "mode": "rag_and_llm",
        "workbook": path.name, "workbook_version": "4.0", "workbook_sha256": workbook_hash,
        "inputs": inputs_path.name, "inputs_sha256": inputs_hash,
        "dataset": f"{len(selected)} synthetic cases using the SKAB alert schema",
        "system_prompt_path": str(PROMPT_PATH.relative_to(ROOT)),
        "system_prompt_sha256": digest(SYSTEM_PROMPT.encode()), "prompt_source": "production",
        "case_ids": [case["case_id"] for case in selected], "split": "test", "selection": split, "model": model,
        "model_digests": model_digests(url, (model, EMBEDDING_MODEL)),
        "corpus": corpus, "index_check": index_check, "retrieval": {
            "implementation": "retrieval.retrieve_documents", "top_k": TOP_K, "distance": "cosine",
            "embedding_model": EMBEDDING_MODEL, "dimensions": 384, "unit": "one full document per file",
            "filter": "embedding model and machine ID or model fallback, without a fault filter for SKAB",
        },
        "timeout_seconds": timeout,
    }
    manifest_path = folder / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Run directory: {folder}", flush=True)
    rows = []
    with (folder / "results.jsonl").open("x", encoding="utf-8", buffering=1) as output:
        for case in selected:
            row = evaluate_case(case, url, model, timeout)
            if row["generation_options"] and "options" not in manifest:
                manifest.update(row["generation_options"])
                manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(row, ensure_ascii=False), file=output)
            rows.append(row)
            print(case["case_id"], row["retrieval_status"], row["generation_status"], flush=True)
    with (folder / "review.csv").open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        writer.writerows({"run_id": folder.name, "case_id": row["case_id"]} for row in rows if row["split"] == "test")
    manifest["corpus_index_verified_at_end"] = (
        corpus["indexed_rows"] is not None and corpus_identity()["index_sha256"] == corpus["index_sha256"]
    )
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    save_summary(folder, rows)
