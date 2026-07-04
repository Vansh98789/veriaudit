def extract_features(ast_data):

    features = {
        "contracts": [],
        "payable_functions": [],
        "public_functions": [],
        "private_functions": [],
        "external_functions": [],
        "internal_functions": [],
        "state_variable_count": 0,
        "state_variables": [],
    }

    features["contracts"] = ast_data.get("contracts", [])

    features["state_variables"] = ast_data.get("state_variables", [])

    features["state_variable_count"] = len(ast_data.get("state_variables", []))

    for function in ast_data.get("functions", []):
        name = function.get("name")
        visibility = function.get("visibility")
        mutability = function.get("stateMutability")

        if visibility == "public":
            features["public_functions"].append(name)

        elif visibility == "private":
            features["private_functions"].append(name)

        elif visibility == "external":
            features["external_functions"].append(name)

        elif visibility == "internal":
            features["internal_functions"].append(name)

        if mutability == "payable":
            features["payable_functions"].append(name)

    return features
