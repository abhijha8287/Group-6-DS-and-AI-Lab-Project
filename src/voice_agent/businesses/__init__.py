"""Per-business wiring for the shared episode runner. Solar uses the original defaults (profile None)."""


def profile(key: str):
    if key == "furniture":
        from voice_agent.businesses import furniture as m
        return {"sandbox": m.FurnitureSandbox, "oracle": m.FurnitureOracle, "tools": m.TOOL_SCHEMAS,
                "write_tools": m.WRITE_TOOLS, "prompt": m.system_prompt_v2, "greeting": m.GREETING,
                "expected_state": None, "caller_business": "furniture store"}
    if key == "dental":
        from voice_agent.businesses import dental as m
        return {"sandbox": m.DentalSandbox, "oracle": m.DentalOracleAgent, "tools": m.TOOL_SCHEMAS,
                "write_tools": m.WRITE_TOOLS, "prompt": m.system_prompt, "greeting": m.GREETING,
                "expected_state": m.expected_state, "caller_business": "dental clinic"}
    return None
