"""Expose the evidence snapshot used to produce a ticket explanation."""

import logging

import psycopg
from fastapi import APIRouter, HTTPException


router = APIRouter()
logger = logging.getLogger("uvicorn.error")


@router.get("/api/incidents/{incident_id}/evidence")
def incident_evidence(incident_id: str) -> dict:
    """Read the stored input for an incident without rerunning retrieval."""
    try:
        with psycopg.connect(connect_timeout=5) as conn:
            row = conn.execute(
                "SELECT llm_evidence FROM incidents WHERE incident_id = %s",
                (incident_id,),
            ).fetchone()
    except psycopg.Error as error:
        logger.warning("Could not read incident evidence: %s", error)
        raise HTTPException(503, "Incident evidence is temporarily unavailable.") from error
    if row is None or row[0] is None:
        raise HTTPException(404, "No evidence snapshot was saved for this ticket.")
    return row[0]
