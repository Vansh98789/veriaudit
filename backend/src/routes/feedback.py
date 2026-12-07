"""Step 8: user feedback. A thumbs-down on a finding is stored with its trace id,
so `python -m evals.feedback promote` can turn it into an eval candidate."""

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.observability.langfuse_export import score_feedback

router = APIRouter()

FEEDBACK_FILE = Path(
    os.getenv("VERIAUDIT_FEEDBACK_FILE", Path(__file__).resolve().parents[2] / "logs" / "feedback.jsonl")
)
_lock = threading.Lock()


class Feedback(BaseModel):
    trace_id: str = Field(min_length=4, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    finding_id: str = Field(min_length=1, max_length=32)
    rating: Literal["up", "down"]
    # What was wrong: the retrieved precedents, the severity, or the finding itself.
    reason: Literal["irrelevant_precedent", "wrong_severity", "false_positive", "missed_issue", "other"] = "other"
    comment: str = Field(default="", max_length=1000)


@router.post("/feedback")
def submit_feedback(fb: Feedback):
    record = {"ts": datetime.now(timezone.utc).isoformat(), **fb.model_dump()}
    FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _lock, open(FEEDBACK_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    # Also attach as a score on the Langfuse trace (no-op when Langfuse is off).
    score_feedback(fb.trace_id, fb.finding_id, fb.rating, fb.reason, fb.comment)
    return {"ok": True}
