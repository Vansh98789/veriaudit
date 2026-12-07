import json
import subprocess
import uuid
from pathlib import Path

CONTRACT_DIR = Path("contracts")
CONTRACT_DIR.mkdir(exist_ok=True)

EMPTY = {"contracts": [], "functions": [], "state_variables": []}


def parse_contract(contract_code: str) -> dict:
    """Compile to an AST with solc and return contracts, functions and state variables.

    Previously this returned raw `solc --ast-compact-json` stdout (text headers plus
    JSON), which extract_features() could not read, so the LLM always received
    empty feature lists. `--combined-json ast` returns one JSON document.
    """
    filename = f"{uuid.uuid4()}.sol"
    contract_path = CONTRACT_DIR / filename

    try:
        with open(contract_path, "w", encoding="utf-8") as f:
            f.write(contract_code)

        try:
            result = subprocess.run(
                ["solc", "--combined-json", "ast", str(contract_path)],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except FileNotFoundError:
            # solc not installed: continue the audit without AST features.
            return {**EMPTY, "error": "solc not installed"}
        except subprocess.TimeoutExpired:
            return {**EMPTY, "error": "solc timed out"}

        if result.returncode != 0 or not result.stdout.strip():
            # Usually a pragma the installed compiler does not support.
            return {**EMPTY, "error": (result.stderr or "solc failed").strip()[:500]}
        try:
            return extract_ast_info(json.loads(result.stdout))
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            return {**EMPTY, "error": f"could not read solc AST: {e}"}

    finally:
        if contract_path.exists():
            contract_path.unlink()


def extract_ast_info(ast_json):

    output = {
        "contracts": [],
        "functions": [],
        "state_variables": []
    }

    source_unit = ast_json["sources"]

    for _, source_data in source_unit.items():

        ast = source_data["AST"]

        visit_node(ast, output)

    return output


def visit_node(node, output):

    if not isinstance(node, dict):
        return

    node_type = node.get("nodeType")

    if node_type == "ContractDefinition":

        contract_name = node.get("name")

        output["contracts"].append(contract_name)

    elif node_type == "FunctionDefinition":

        output["functions"].append(
            {
                "name": node.get("name"),
                "visibility": node.get("visibility"),
                "stateMutability": node.get("stateMutability")
            }
        )

    elif node_type == "VariableDeclaration":

        if node.get("stateVariable"):

            type_name = None

            if node.get("typeName"):
                type_name = node["typeName"].get(
                    "name",
                    node["typeName"].get("nodeType")
                )

            output["state_variables"].append(
                {
                    "name": node.get("name"),
                    "type": type_name
                }
            )

    for value in node.values():

        if isinstance(value, dict):
            visit_node(value, output)

        elif isinstance(value, list):

            for item in value:

                if isinstance(item, dict):
                    visit_node(item, output)
