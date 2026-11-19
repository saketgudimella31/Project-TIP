"""Compatibility factory for the single TIP/local RAG REST application."""

from fastapi import FastAPI


def create_app(settings=None) -> FastAPI:
    from tip.app import create_app as create_tip_app

    return create_tip_app(settings)