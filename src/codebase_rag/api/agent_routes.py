"""Local agent-compatible routes backed by TIP's knowledge store and gateway."""

import logging
import sqlite3
import httpx

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from codebase_rag.services.knowledge.local_store import LocalKnowledge
from codebase_rag.services.agents import AgentSessionManager
from codebase_rag.services.agents.base import NoAgentEvidence

logger = logging.getLogger(__name__)


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=200)
    metadata: dict = Field(default_factory=dict)


class AgentMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=5000)
    auto_save_memories: bool = False


def create_local_agent_router(knowledge: LocalKnowledge, gateway) -> APIRouter:
    router = APIRouter(prefix="/api/v1/agent", tags=["Local RAG Agent"])
    sessions = AgentSessionManager(knowledge, gateway)

    @router.post("/sessions", status_code=201)
    def create_session(data: CreateSessionRequest):
        return knowledge.create_agent_session(data.project_id, data.metadata)

    @router.get("/sessions")
    def list_sessions(project_id: str | None = None):
        return {"sessions": knowledge.list_agent_sessions(project_id)}

    @router.get("/sessions/{session_id}")
    def get_session(session_id: str):
        try:
            return knowledge.agent_session(session_id)
        except KeyError as error:
            raise HTTPException(404, "Agent session was not found") from error

    @router.delete("/sessions/{session_id}")
    def close_session(session_id: str):
        try:
            knowledge.close_agent_session(session_id)
        except KeyError as error:
            raise HTTPException(404, "Agent session was not found") from error
        return {"status": "closed", "session_id": session_id}

    @router.post("/sessions/{session_id}/messages")
    def send_message(data: AgentMessageRequest, session_id: str):
        if data.auto_save_memories:
            raise HTTPException(
                422, "Automatic agent memory extraction is disabled; use the explicit memory extraction endpoint",
            )
        try:
            return sessions.process_message(session_id, data.message)
        except KeyError as error:
            raise HTTPException(404, "Agent session was not found") from error
        except ValidationError as error:
            raise HTTPException(502, "Agent response failed the required JSON schema") from error
        except NoAgentEvidence as error:
            raise HTTPException(404, str(error)) from error
        except ValueError as error:
            raise HTTPException(502, str(error)) from error
        except httpx.HTTPError as error:
            raise HTTPException(502, "AI gateway is unreachable; check connectivity and configuration") from error
        except (RuntimeError, ImportError, sqlite3.Error) as error:
            logger.exception("Local agent operation failed")
            raise HTTPException(503, "Local agent is unavailable; check backend configuration") from error

    return router