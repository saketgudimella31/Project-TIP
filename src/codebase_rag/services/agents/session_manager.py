"""Local agent sessions share TIP's existing SQLite conversation persistence."""

from codebase_rag.services.knowledge.local_store import LocalKnowledge
from .base import create_default_agent


class AgentSessionManager:
    def __init__(self, knowledge: LocalKnowledge, gateway):
        self.knowledge = knowledge
        self.agent = create_default_agent(knowledge, gateway)

    def process_message(self, session_id: str, message: str) -> dict:
        session = self.knowledge.agent_session(session_id)
        project_id = session["project_id"]
        history = self.knowledge.conversation(project_id, session_id)["messages"]
        answer = self.agent.answer(project_id, message, history)
        self.knowledge.append_conversation(project_id, session_id, message, answer.reply)
        return {
            "session_id": session_id, "reply": answer.reply,
            "tool_events": [{
                "tool": "local_knowledge_search", "input": message,
                "output": answer.citations,
            }],
            "task": {"status": "completed"},
            "chat_history": self.knowledge.conversation(project_id, session_id)["messages"],
        }