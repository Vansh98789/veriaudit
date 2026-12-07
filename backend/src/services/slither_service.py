from pathlib import Path
import json
import subprocess
import uuid

CONTRACT_DIR = Path("contracts")
RESULT_DIR = Path("results")

CONTRACT_DIR.mkdir(exist_ok=True)
RESULT_DIR.mkdir(exist_ok=True)

def run_slither(contract_code: str):

    uid = str(uuid.uuid4())

    contract_path = CONTRACT_DIR / f"{uid}.sol"
    json_path = RESULT_DIR / f"{uid}.json"

    with open(contract_path, "w", encoding="utf-8") as f:
        f.write(contract_code)

    try:

        try:
            subprocess.run(
                [
                    "slither",
                    str(contract_path),
                    "--json",
                    str(json_path)
                ],
                capture_output=True,
                text=True,
                timeout=180,
            )
        except FileNotFoundError:
            # Slither not installed: continue the audit without it instead of failing the request.
            return {"error": "slither not installed"}
        except subprocess.TimeoutExpired:
            return {"error": "slither timed out"}

        if json_path.exists():

            with open(json_path, "r", encoding="utf-8") as f:
                return json.load(f)

        return {"error": "json not generated"}

    finally:

        contract_path.unlink(missing_ok=True)
        json_path.unlink(missing_ok=True)