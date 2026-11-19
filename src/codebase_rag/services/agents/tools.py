"""Bounded local retrieval tools; never initialize another database or model."""

from codebase_rag.services.knowledge.local_store import LocalKnowledge


class LocalAgentTools:
    def __init__(self, knowledge: LocalKnowledge):
        self.knowledge = knowledge

    def retrieve(self, project_id: str, message: str) -> dict:
        sources = self.knowledge.search(project_id, message, mode="hybrid", limit=10)["nodes"]
        memories = self.knowledge.search_memories(
            project_id, limit=20, excluded_tags=["draft-requirement"],
        )["memories"]
        return {"sources": sources, "project_memories": memories}