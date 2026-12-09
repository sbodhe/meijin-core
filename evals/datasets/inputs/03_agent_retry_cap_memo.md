# Memo: Capping Agent Retry Loops

Observed in staging last week:
- One badly phrased prompt violated a length constraint and looped 19 times before timing out at 90s.
- Total spend for a single 200-word LinkedIn post hit $0.47 because every retry called the frontier model AND two LLM critics.
- Two fixes cut worst-case cost by 78%:
  1. Run deterministic Python regex/cadence linting BEFORE calling any LLM critic (0 tokens on bad drafts).
  2. Hard-cap `max_retries = 3` and checkpoint the best attempt with its violation log so a human can finish in 10 seconds.
