# MCP Server Surface Design Notes

Why we kept our FastMCP server down to 3 deterministic read/lint tools:
- Early prototype exposed 14 tools (generate, publish, scrape, export, etc.). Agents picked the wrong tool 22% of the time and burned 1,900 extra prompt tokens on tool schemas alone.
- Trimming to 3 pure deterministic tools (`query_stances`, `get_voice_contract`, `lint_draft`) dropped schema overhead to 260 tokens and cut tool-selection errors to 0% in 40 test runs.
- Rule of thumb: expose deterministic memory and verification over MCP; keep stateful multi-step LLM graphs behind explicit CLI commands.
