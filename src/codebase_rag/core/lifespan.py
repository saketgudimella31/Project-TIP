"""Lifecycle for shared local services; no second queue or graph is started."""

from contextlib import asynccontextmanager


def create_lifespan(store, manager, graph):
    @asynccontextmanager
    async def lifespan(app):
        try:
            store.recover()
            yield
        finally:
            try:
                manager.close()
            finally:
                graph.close()

    return lifespan