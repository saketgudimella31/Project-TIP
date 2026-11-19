"""Task management routes for TIP's shared SQLite queue."""

from fastapi import APIRouter, HTTPException, Query

from codebase_rag.services.tasks import LocalTaskQueue


def create_tip_task_router(manager) -> APIRouter:
    router = APIRouter(prefix="/api/v1/tasks", tags=["Tasks"])
    queue = LocalTaskQueue(manager)

    @router.get("")
    def list_tasks(
        status: str | None = None, limit: int = Query(default=100, ge=1, le=1000),
        include_result: bool = True,
    ):
        try:
            return queue.storage.list(status, limit, include_result)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.get("/stats")
    def queue_stats():
        return queue.stats()

    @router.delete("/analysis-history")
    def clear_analysis_history():
        return manager.store.clear_analysis_history()

    @router.get("/{task_id}")
    def get_task(task_id: str):
        try:
            return queue.storage.get(task_id)
        except KeyError as error:
            raise HTTPException(404, "Task not found") from error

    @router.post("/{task_id}/cancel")
    def cancel(task_id: str):
        try:
            return queue.cancel(task_id)
        except KeyError as error:
            raise HTTPException(404, "Task not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    return router