"""Generate one structured explanation with the local Ollama server."""

import json
from urllib.request import Request, urlopen

from prompt import build_messages, explanation_schema, parse_explanation


def model_is_available(base_url: str, model: str) -> bool:
    """Check whether Ollama has finished downloading the configured model."""
    with urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=5) as response:
        return any(item.get("name") == model for item in json.load(response)["models"])


def explain(base_url: str, model: str, evidence: dict, timeout: float) -> dict:
    """Call Ollama's chat API and return the validated explanation."""
    evidence_ids = {evidence["reading"]["evidence_id"], evidence["context"]["evidence_id"]}
    schema = explanation_schema(evidence_ids)
    body = {
        "model": model,
        "messages": build_messages(evidence, schema),
        "format": schema,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 512},
    }
    request = Request(
        f"{base_url.rstrip('/')}/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=timeout) as response:
        result = json.load(response)
    if result.get("done_reason") == "length":
        raise ValueError("Ollama truncated the explanation.")
    return parse_explanation(result["message"]["content"], evidence_ids)
