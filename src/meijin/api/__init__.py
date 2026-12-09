"""Local FastAPI bridge exposing meijin-core capabilities to Meijin Studio."""

from meijin.api.server import create_app

__all__ = ["create_app"]
