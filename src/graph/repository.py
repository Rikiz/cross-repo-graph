from typing import Optional, Dict, Any, List
from dataclasses import dataclass
import structlog

from graph.builder import Neo4jClient

logger = structlog.get_logger()


@dataclass
class TraceNode:
    id: str
    node_type: str
    name: str
    repo: Optional[str] = None
    file: Optional[str] = None
    properties: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.properties is None:
            self.properties = {}


@dataclass
class TraceEdge:
    source_id: str
    target_id: str
    edge_type: str
    properties: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.properties is None:
            self.properties = {}


@dataclass
class TraceResult:
    nodes: List[TraceNode]
    edges: List[TraceEdge]
    path: str
    confidence: float


class GraphRepository:
    def __init__(self, neo4j_client: Neo4jClient):
        self.client = neo4j_client
        self.logger = logger.bind(component="GraphRepository")
    
    def find_api_by_path(
        self,
        api_path: str,
        method: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if method:
            query = """
            MATCH (a:API)
            WHERE (a.path = $path OR a.normalized_path = $path)
            AND a.method = $method
            RETURN a
            """
            params = {"path": api_path, "method": method.upper()}
        else:
            query = """
            MATCH (a:API)
            WHERE a.path = $path OR a.normalized_path = $path
            RETURN a
            """
            params = {"path": api_path}
        
        results = self.client.execute_query(query, params)
        return [r.get("a", {}) for r in results]
    
    def find_api_by_repo(
        self,
        repo_name: str,
    ) -> List[Dict[str, Any]]:
        query = """
        MATCH (r:Repo)-[:CONTAINS]->(f:File)-[:DECLARES]->(a:API)
        WHERE r.name = $repo_name OR r.path = $repo_name
        RETURN a, f.path as file_path, r.name as repo_name
        """
        
        results = self.client.execute_query(query, {"repo_name": repo_name})
        return results
    
    def trace_calls(
        self,
        api_path: str,
        method: Optional[str] = None,
        max_depth: int = 5,
    ) -> List[TraceResult]:
        normalized_path = self._normalize_api_path(api_path)
        
        if method:
            query = f"""
            MATCH path = (
                (caller)-[c:CALLS_API*1..{max_depth}]->(target:API)
            )
            WHERE (target.path = $path OR target.normalized_path = $normalized_path)
            AND ($method IS NULL OR target.method = $method)
            RETURN path, target
            ORDER BY length(path)
            """
            params = {"path": api_path, "normalized_path": normalized_path, "method": method.upper() if method else None}
        else:
            query = f"""
            MATCH path = (
                (caller)-[c:CALLS_API*1..{max_depth}]->(target:API)
            )
            WHERE target.path = $path OR target.normalized_path = $normalized_path
            RETURN path, target
            ORDER BY length(path)
            """
            params = {"path": api_path, "normalized_path": normalized_path}
        
        results = self.client.execute_query(query, params)
        
        traces = []
        for result in results:
            trace = self._build_trace_from_path(result)
            if trace:
                traces.append(trace)
        
        return traces
    
    def trace_incoming(
        self,
        api_path: str,
        method: Optional[str] = None,
        max_depth: int = 5,
    ) -> List[TraceResult]:
        normalized_path = self._normalize_api_path(api_path)
        
        query = f"""
        MATCH path = (source:API)<-[c:CALLS_API*1..{max_depth}]-(caller)
        WHERE source.path = $path OR source.normalized_path = $normalized_path
        RETURN path, source
        ORDER BY length(path)
        """
        
        results = self.client.execute_query(query, {"path": api_path, "normalized_path": normalized_path})
        
        traces = []
        for result in results:
            trace = self._build_trace_from_path(result)
            if trace:
                traces.append(trace)
        
        return traces
    
    def trace_full_chain(
        self,
        api_path: str,
        method: Optional[str] = None,
        max_depth: int = 10,
    ) -> Dict[str, Any]:
        normalized_path = self._normalize_api_path(api_path)
        
        target_api = self.find_api_by_path(api_path, method)
        if not target_api:
            return {"error": f"API not found: {api_path}", "status": "not_found"}
        
        incoming = self.trace_incoming(api_path, method, max_depth)
        outgoing = self.trace_calls(api_path, method, max_depth)
        
        all_nodes = {}
        all_edges = []
        
        for trace in incoming + outgoing:
            for node in trace.nodes:
                if node.id not in all_nodes:
                    all_nodes[node.id] = node
            
            for edge in trace.edges:
                all_edges.append(edge)
        
        return {
            "target_api": target_api[0] if target_api else None,
            "incoming_traces": [{"path": t.path, "confidence": t.confidence} for t in incoming],
            "outgoing_traces": [{"path": t.path, "confidence": t.confidence} for t in outgoing],
            "nodes": [n.__dict__ for n in all_nodes.values()],
            "edges": [e.__dict__ for e in all_edges],
            "total_incoming": len(incoming),
            "total_outgoing": len(outgoing),
        }
    
    def find_service_apis(
        self,
        service_name: str,
    ) -> List[Dict[str, Any]]:
        query = """
        MATCH (s:Service)-[r:MAPS_TO_SERVICE|CONTAINS*]-(a:API)
        WHERE s.service_name = $service_name OR s.name CONTAINS $service_name
        RETURN DISTINCT a
        UNION
        MATCH (a:API)
        WHERE a.service = $service_name OR a.service CONTAINS $service_name
        RETURN DISTINCT a
        """
        
        results = self.client.execute_query(query, {"service_name": service_name})
        return [r.get("a", {}) for r in results]
    
    def find_cross_repo_calls(
        self,
        repo_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if repo_name:
            query = """
            MATCH (r:Repo)-[:CONTAINS]->(f:File)-[:CONTAINS|DECLARES*]-(a1:API)
                  -[c:CALLS_API {is_cross_repo: true}]->(a2:API)<-[:DECLARES]-(f2:File)<-[:CONTAINS]-(r2:Repo)
            WHERE r.name = $repo_name OR r.path = $repo_name
            RETURN r.name as source_repo, r2.name as target_repo, a1, a2, c
            """
            params = {"repo_name": repo_name}
        else:
            query = """
            MATCH (r:Repo)-[:CONTAINS]->(f:File)-[:CONTAINS|DECLARES*]-(a1:API)
                  -[c:CALLS_API {is_cross_repo: true}]->(a2:API)<-[:DECLARES]-(f2:File)<-[:CONTAINS]-(r2:Repo)
            RETURN r.name as source_repo, r2.name as target_repo, a1, a2, c
            """
            params = {}
        
        return self.client.execute_query(query, params)
    
    def get_repo_stats(
        self,
        repo_name: str,
    ) -> Dict[str, Any]:
        query = """
        MATCH (r:Repo)
        WHERE r.name = $repo_name OR r.path = $repo_name
        OPTIONAL MATCH (r)-[:CONTAINS]->(f:File)
        OPTIONAL MATCH (r)-[:CONTAINS]->(f)-[:DECLARES]->(a:API)
        OPTIONAL MATCH (r)-[:CONTAINS]->(f)-[:CONTAINS]->(fn:Function)
        OPTIONAL MATCH (r)-[:CONTAINS]->(s:Service)
        RETURN r,
               count(DISTINCT f) as file_count,
               count(DISTINCT a) as api_count,
               count(DISTINCT fn) as function_count,
               count(DISTINCT s) as service_count
        """
        
        results = self.client.execute_query(query, {"repo_name": repo_name})
        
        if results:
            return results[0]
        return {}
    
    def search_apis(
        self,
        keyword: str,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        query = """
        MATCH (a:API)
        WHERE a.path CONTAINS $keyword
           OR a.normalized_path CONTAINS $keyword
           OR a.service CONTAINS $keyword
        RETURN a
        LIMIT $limit
        """
        
        return self.client.execute_query(query, {"keyword": keyword, "limit": limit})
    
    def get_api_call_graph(
        self,
        api_id: str,
        direction: str = "both",
        depth: int = 3,
    ) -> Dict[str, Any]:
        if direction == "incoming":
            query = f"""
            MATCH path = (a:API {{id: $api_id}})<-[:CALLS_API*1..{depth}]-(caller)
            RETURN nodes(path) as nodes, relationships(path) as edges
            """
        elif direction == "outgoing":
            query = f"""
            MATCH path = (a:API {{id: $api_id}})-[:CALLS_API*1..{depth}]->(callee)
            RETURN nodes(path) as nodes, relationships(path) as edges
            """
        else:
            query = f"""
            MATCH path = (a:API {{id: $api_id}})-[:CALLS_API*1..{depth}]-(other)
            RETURN nodes(path) as nodes, relationships(path) as edges
            """
        
        results = self.client.execute_query(query, {"api_id": api_id})
        
        nodes = {}
        edges = []
        
        for result in results:
            for node in result.get("nodes", []):
                node_id = node.get("id")
                if node_id and node_id not in nodes:
                    nodes[node_id] = node
            
            for edge in result.get("edges", []):
                edges.append(edge)
        
        return {
            "nodes": list(nodes.values()),
            "edges": edges,
        }
    
    def _normalize_api_path(self, path: str) -> str:
        import re
        normalized = path
        
        normalized = re.sub(r'/\d+(?=/|$)', '/{id}', normalized)
        normalized = re.sub(r'/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?=/|$)', '/{uuid}', normalized, flags=re.IGNORECASE)
        normalized = re.sub(r'\{[\w_]+\}', '{param}', normalized)
        
        return normalized
    
    def _build_trace_from_path(self, result: Dict[str, Any]) -> Optional[TraceResult]:
        path_data = result.get("path")
        if not path_data:
            return None
        
        nodes = []
        edges = []
        
        if isinstance(path_data, list):
            for item in path_data:
                if isinstance(item, dict):
                    if "id" in item and "node_type" in item:
                        nodes.append(TraceNode(
                            id=item.get("id"),
                            node_type=item.get("node_type", "Unknown"),
                            name=item.get("name", ""),
                            properties=item,
                        ))
        
        if nodes:
            for i in range(len(nodes) - 1):
                edges.append(TraceEdge(
                    source_id=nodes[i].id,
                    target_id=nodes[i+1].id,
                    edge_type="CALLS_API",
                ))
        
        path_str = " -> ".join([n.name for n in nodes])
        
        return TraceResult(
            nodes=nodes,
            edges=edges,
            path=path_str,
            confidence=0.8,
        )


__all__ = [
    "GraphRepository",
    "TraceNode",
    "TraceEdge",
    "TraceResult",
]
