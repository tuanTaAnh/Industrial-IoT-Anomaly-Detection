"""Embed alert context and search the demo corpus in PostgreSQL."""

import json
import os

import psycopg
from psycopg.rows import dict_row

from ollama_client import post_json


EMBEDDING_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "all-minilm:22m")


def embed_texts(base_url: str, texts: list[str]) -> list[str]:
    """Embed complete texts and serialize vectors for PostgreSQL's vector cast."""
    response = post_json(base_url, "embed", {
        "model": EMBEDDING_MODEL, "input": texts, "truncate": False,
    }, timeout=30)
    embeddings = response["embeddings"]
    if len(embeddings) != len(texts) or any(len(vector) != 384 for vector in embeddings):
        raise ValueError("Ollama returned unexpected embedding dimensions or count.")
    return [json.dumps(vector, allow_nan=False) for vector in embeddings]


def retrieval_query(evidence: dict) -> str:
    """Describe the scenario and observed readings for semantic search."""
    asset = evidence["database_context"]["asset"]
    reading = evidence["reading"]
    return (
        f"{asset['model_name']} {asset['machine_type']}. "
        f"Alert scenario: {evidence['simulated_fault_category']}. "
        f"Observed vibration {reading['vibration_rms_mm_s']} mm/s, "
        f"motor speed {reading['motor_rpm']} RPM, motor load {reading['load_pct']} percent. "
        "Find maintenance checks and prior cases relevant to this scenario."
    )


def retrieve_documents(base_url: str, evidence: dict) -> list[dict]:
    """Rank eligible full documents by cosine distance and return up to three."""
    asset = evidence["database_context"]["asset"]
    fault_type = evidence["fault_type"]
    vector, = embed_texts(base_url, [retrieval_query(evidence)])
    with psycopg.connect(connect_timeout=5, row_factory=dict_row) as conn:
        return conn.execute(
            """
            SELECT evidence_id, source_type, source_file, document_date::text, content
            FROM rag_documents
            WHERE embedding_model = %s AND (machine_id = %s OR
                   (machine_id IS NULL AND model_name = %s))
              AND (%s::text IS NULL OR fault_type = %s)
            ORDER BY embedding <=> %s::vector, evidence_id
            LIMIT 3
            """,
            (EMBEDDING_MODEL, evidence["machine_id"], asset["model_name"], fault_type, fault_type, vector),
        ).fetchall()
