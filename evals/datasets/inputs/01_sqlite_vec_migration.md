# Q1 Storage Migration Scratch Notes

- Moved personal knowledge index off managed vector DB + Docker Compose onto single SQLite file (.meijin/store.db).
- Dataset size: 42,000 chunks, 1536-dim float32 vectors via sqlite-vec + FTS5 lexical index.
- Before: cold start took 11.4s because Docker daemon + Postgres container healthchecks; p95 query 184ms over local bridge.
- After: cold start 38ms, p95 hybrid query 14ms. Backups are literally `cp store.db`.
- Caveat: single-writer lock means this is NOT for 100-user SaaS multi-tenant writes. Fine for CLI / desktop / single-operator workflows.
