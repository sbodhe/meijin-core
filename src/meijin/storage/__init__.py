"""Local-first SQLite storage engine with sqlite-vec and FTS5 support."""

from meijin.storage.db import DEFAULT_DB_PATH, Database, serialize_embedding

__all__ = ["DEFAULT_DB_PATH", "Database", "serialize_embedding"]
