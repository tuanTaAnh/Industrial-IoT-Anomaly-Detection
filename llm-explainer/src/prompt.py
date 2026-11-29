"""Define the output contract and prompt for an alert explanation."""

import json


SYSTEM_PROMPT = (
    "Explain the simulated IoT alert in English. Write all output text in English. "
    "Report the observed readings and state that the alert was generated randomly. "
    "Treat the simulated fault category as a scenario label, not a diagnosis or evidence. "
    "List possible causes only when evidence supports them; otherwise return an empty array. "
    "Do not claim a fault, cause, threshold, trend, or frequency that the evidence does not show. "
    "Recommend one or two safe checks. Do not instruct anyone to intervene in running equipment. "
    "State what information is missing. Use the exact evidence_id values supplied."
)

TEXT_FIELDS = ("observed_condition", "missing_information")
LIST_FIELDS = ("possible_causes", "next_steps")
OUTPUT_FIELDS = {*TEXT_FIELDS, *LIST_FIELDS}


def explanation_schema(evidence_ids: set[str]) -> dict:
    """Constrain each generated reference to the IDs present in the input."""
    item = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "minLength": 1},
            "evidence_id": {"type": "string", "enum": sorted(evidence_ids)},
        },
        "required": ["text", "evidence_id"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            **{name: {"type": "string", "minLength": 1} for name in TEXT_FIELDS},
            "possible_causes": {"type": "array", "items": item, "maxItems": 2},
            "next_steps": {"type": "array", "items": item, "minItems": 1, "maxItems": 2},
        },
        "required": [*TEXT_FIELDS, *LIST_FIELDS],
        "additionalProperties": False,
    }


def build_messages(evidence: dict, schema: dict) -> list[dict]:
    """Send evidence as data and state the expected JSON fields explicitly."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({
            "evidence": evidence,
            "output_schema": schema,
        }, ensure_ascii=False)},
    ]


def parse_explanation(content: str, evidence_ids: set[str]) -> dict:
    """Validate the generated JSON before forwarding it to the admin app."""
    result = json.loads(content)
    if not isinstance(result, dict) or result.keys() != OUTPUT_FIELDS:
        raise ValueError("Unexpected explanation fields.")
    for name in TEXT_FIELDS:
        if not isinstance(result[name], str) or not result[name].strip():
            raise ValueError(f"Missing explanation text for {name}.")
    for name in LIST_FIELDS:
        items = result[name]
        if not isinstance(items, list) or len(items) > 2 or (name == "next_steps" and not items):
            raise ValueError(f"Invalid explanation list for {name}.")
        for item in items:
            if (not isinstance(item, dict) or item.keys() != {"text", "evidence_id"}
                    or not isinstance(item["text"], str) or not item["text"].strip()
                    or not isinstance(item["evidence_id"], str) or item["evidence_id"] not in evidence_ids):
                raise ValueError(f"Invalid evidence reference in {name}.")
    return result
