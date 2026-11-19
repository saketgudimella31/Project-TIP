from typing import List, Dict, Any
import json
import hashlib
from loguru import logger

from .base import DataStorer, ProcessedChunk, ExtractedRelation, ProcessingResult


class SQLiteStorer(DataStorer):
    """Persist a pipeline result atomically in TIP's existing knowledge database."""

    def __init__(self, knowledge, scope: str):
        self.knowledge = knowledge
        self.scope = scope

    async def store_result(self, result: ProcessingResult) -> Dict[str, Any]:
        documents = [{
            "ref": f"pipeline:{result.source_id}:{chunk.id}",
            "content": chunk.content,
            "metadata": {
                **chunk.metadata, "title": chunk.title,
                "chunk_type": chunk.chunk_type.value, "source_id": result.source_id,
            },
        } for chunk in result.chunks]
        with self.knowledge.connect() as db:
            self.knowledge.index(db, self.scope, documents, replace=False)
            for chunk in result.chunks:
                db.execute(
                    "INSERT INTO entities VALUES (?, ?, ?, ?)",
                    (chunk.id, self.scope, json.dumps([chunk.chunk_type.value]),
                     json.dumps({"title": chunk.title, "source_id": chunk.source_id,
                                 **chunk.metadata})),
                )
            for relation in result.relations:
                endpoints = []
                # Names from regex/AST transforms are references, not resolved symbols.
                for name in (relation.from_entity, relation.to_entity):
                    identity = "pipeline-ref:" + hashlib.sha256(
                        json.dumps([result.source_id, name]).encode()
                    ).hexdigest()
                    db.execute(
                        "INSERT OR REPLACE INTO entities VALUES (?, ?, ?, ?)",
                        (identity, self.scope, json.dumps(["ExtractedReference"]),
                         json.dumps({"name": name, "source_id": result.source_id,
                                     "resolution": "unresolved"})),
                    )
                    endpoints.append(identity)
                db.execute(
                    "INSERT INTO relationships VALUES (?, ?, ?, ?, ?, ?)",
                    (relation.id, self.scope, *endpoints,
                     relation.relation_type, json.dumps({
                         **relation.properties, "source_id": result.source_id,
                         "resolution": "unresolved",
                     })),
                )
        return {
            "chunks": {"success": True, "stored_count": len(result.chunks)},
            "relations": {"success": True, "stored_count": len(result.relations)},
        }

    async def store_chunks(self, chunks: List[ProcessedChunk]) -> Dict[str, Any]:
        result = await self.store_result(ProcessingResult(
            source_id=chunks[0].source_id if chunks else "", success=True, chunks=chunks,
        ))
        return result["chunks"]

    async def store_relations(self, relations: List[ExtractedRelation]) -> Dict[str, Any]:
        result = await self.store_result(ProcessingResult(
            source_id=relations[0].source_id if relations else "", success=True,
            relations=relations,
        ))
        return result["relations"]

class Neo4jRelationStorer(DataStorer):
    """Neo4j graph database storer"""
    
    def __init__(self, graph_service):
        self.graph_service = graph_service
    
    async def store_chunks(self, chunks: List[ProcessedChunk]) -> Dict[str, Any]:
        """store chunks as nodes to Neo4j"""
        if not chunks:
            return {"success": True, "stored_count": 0}
        
        try:
            stored_count = 0
            
            for chunk in chunks:
                # build node data
                node_data = {
                    "id": chunk.id,
                    "source_id": chunk.source_id,
                    "chunk_type": chunk.chunk_type.value,
                    "title": chunk.title or "",
                    "content": chunk.content[:1000],  # limit content length
                    "summary": chunk.summary or "",
                    **chunk.metadata
                }
                
                # determine node label based on chunk type
                node_label = self._get_node_label(chunk.chunk_type.value)
                
                # create node
                result = await self.graph_service.create_node(
                    label=node_label,
                    properties=node_data
                )
                
                if result.get("success"):
                    stored_count += 1
                    logger.debug(f"Stored chunk {chunk.id} as {node_label} node in Neo4j")
                else:
                    logger.warning(f"Failed to store chunk {chunk.id}: {result.get('error')}")
            
            logger.info(f"Successfully stored {stored_count}/{len(chunks)} chunks to Neo4j")
            
            return {
                "success": True,
                "stored_count": stored_count,
                "total_count": len(chunks),
                "storage_type": "graph"
            }
            
        except Exception as e:
            logger.error(f"Failed to store chunks to Neo4j: {e}")
            return {
                "success": False,
                "error": str(e),
                "stored_count": 0,
                "total_count": len(chunks)
            }
    
    async def store_relations(self, relations: List[ExtractedRelation]) -> Dict[str, Any]:
        """store relations to Neo4j"""
        if not relations:
            return {"success": True, "stored_count": 0}
        
        try:
            stored_count = 0
            
            for relation in relations:
                # create relationship
                result = await self.graph_service.create_relationship(
                    from_node_id=relation.from_entity,
                    to_node_id=relation.to_entity,
                    relationship_type=relation.relation_type,
                    properties=relation.properties
                )
                
                if result.get("success"):
                    stored_count += 1
                    logger.debug(f"Created relation {relation.from_entity} -> {relation.to_entity}")
                else:
                    logger.warning(f"Failed to create relation {relation.id}: {result.get('error')}")
            
            logger.info(f"Successfully stored {stored_count}/{len(relations)} relations to Neo4j")
            
            return {
                "success": True,
                "stored_count": stored_count,
                "total_count": len(relations),
                "storage_type": "graph"
            }
            
        except Exception as e:
            logger.error(f"Failed to store relations to Neo4j: {e}")
            return {
                "success": False,
                "error": str(e),
                "stored_count": 0,
                "total_count": len(relations)
            }
    
    def _get_node_label(self, chunk_type: str) -> str:
        """根据chunk类型获取Neo4j节点标签"""
        label_map = {
            "text": "TextChunk",
            "code_function": "Function",
            "code_class": "Class",
            "code_module": "Module",
            "sql_table": "Table",
            "sql_schema": "Schema",
            "api_endpoint": "Endpoint",
            "document_section": "Section"
        }
        return label_map.get(chunk_type, "Chunk")

class StorerRegistry:
    """storer registry"""
    
    def __init__(self):
        self.storers = {}
    
    def register_storer(self, name: str, storer: DataStorer):
        """register storer"""
        self.storers[name] = storer
        logger.info(f"Registered storer: {name}")
    
    def get_storer(self, name: str) -> DataStorer:
        """get storer"""
        if name not in self.storers:
            raise ValueError(f"Storer '{name}' not found. Available storers: {list(self.storers.keys())}")
        return self.storers[name]
    
    def list_storers(self) -> List[str]:
        """list all registered storers"""
        return list(self.storers.keys())

# global storer registry instance
storer_registry = StorerRegistry()

def setup_default_storers(graph_service):
    """set default storers"""
    storer_registry.register_storer("neo4j", Neo4jRelationStorer(graph_service)) 