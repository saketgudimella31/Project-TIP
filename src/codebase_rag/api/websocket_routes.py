"""Loopback-only task monitoring over TIP's existing SQLite task store."""

import asyncio
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from typing import Literal


class TaskMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["get_tasks", "get_task_detail", "subscribe_task", "get_stats"]
    task_id: str | None = Field(default=None, min_length=1, max_length=200)
    status_filter: Literal["pending", "running", "success", "failed", "cancelled"] | None = None
    limit: int = Field(default=50, ge=1, le=1000)


def create_tip_websocket_router(store) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/tasks")
    async def websocket_endpoint(websocket: WebSocket):
        host = urlsplit("http://" + websocket.headers.get("host", "")).hostname
        origin = websocket.headers.get("origin")
        if host not in {"localhost", "127.0.0.1", "testserver"} or (
            origin and urlsplit(origin).hostname not in {"localhost", "127.0.0.1"}
        ):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        subscription = None

        async def send_tasks(status=None, limit=50):
            tasks = await run_in_threadpool(
                store.list_tasks, status, limit, include_result=False,
            )
            await websocket.send_json({"type": "tasks", "data": tasks})

        async def send_task(task_id):
            task = await run_in_threadpool(store.get, task_id)
            if task is None:
                await websocket.send_json({"type": "error", "message": "Task not found"})
                return False
            task.pop("result", None)
            await websocket.send_json({"type": "task_detail", "data": task})
            return task["status"] in {"pending", "running"}

        await send_tasks()
        try:
            while True:
                try:
                    text = await asyncio.wait_for(websocket.receive_text(), timeout=1)
                except asyncio.TimeoutError:
                    if subscription and not await send_task(subscription):
                        subscription = None
                    continue
                if len(text) > 16000:
                    await websocket.close(code=1009)
                    return
                try:
                    message = TaskMessage.model_validate_json(text)
                except ValidationError:
                    await websocket.send_json({"type": "error", "message": "Invalid task request"})
                    continue
                if message.type == "get_tasks":
                    await send_tasks(message.status_filter, message.limit)
                elif message.type == "get_stats":
                    counts = {
                        status: (await run_in_threadpool(
                            store.list_tasks, status, 1, include_result=False,
                        ))["total_count"]
                        for status in ("pending", "running", "success", "failed", "cancelled")
                    }
                    await websocket.send_json({"type": "stats", "data": counts})
                elif not message.task_id:
                    await websocket.send_json({"type": "error", "message": "task_id is required"})
                else:
                    active = await send_task(message.task_id)
                    if message.type == "subscribe_task":
                        subscription = message.task_id if active else None
        except WebSocketDisconnect:
            return

    return router