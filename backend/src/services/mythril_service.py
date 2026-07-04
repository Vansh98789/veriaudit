import subprocess
import uuid
from pathlib import Path

CONTRACT_DIR = Path("contracts")
CONTRACT_DIR.mkdir(exist_ok=True)


def run_mythril(contract_code: str) -> dict:
    filename = f"{uuid.uuid4()}.sol"
    contract_path = CONTRACT_DIR / filename
    abs_path = contract_path.resolve()

    try:
        with open(abs_path, "w", encoding="utf-8") as f:
            f.write(contract_code)

        result = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{abs_path.parent}:/contracts",  # mount the contracts dir
                "mythril/myth",
                "analyze",
                f"/contracts/{filename}",
                "-o",
                "json",
                "--execution-timeout",
                "60",  # prevent hanging forever
                "--solver-timeout",
                "10000",
            ],
            capture_output=True,
            text=True,
            timeout=120,  # overall subprocess timeout
        )

        import json

        stdout = result.stdout.strip()

        if stdout:
            try:
                return json.loads(stdout)
            except json.JSONDecodeError:
                return {"error": "Failed to parse mythril output", "raw": stdout}

        return {
            "error": result.stderr.strip() or "No output from mythril",
            "return_code": result.returncode,
        }

    except subprocess.TimeoutExpired:
        return {"error": "Mythril timed out"}

    except FileNotFoundError:
        return {"error": "Docker not found. Is Docker Desktop running?"}

    finally:
        if abs_path.exists():
            abs_path.unlink()
