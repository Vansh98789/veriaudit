import os
import sys
from pathlib import Path

# Tests must never send data to Langfuse, even when backend/.env has keys.
os.environ["VERIAUDIT_LANGFUSE"] = "0"

# Run tests from backend/ with the same import roots the app uses (src.*, rag.*, evals.*).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
