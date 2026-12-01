"""Uvicorn entry point; import the factory from app.application in tests."""

from app.application import create_app

app = create_app()
