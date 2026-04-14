from typing import Optional, Dict, Any, List
from pathlib import Path
import structlog

from graph.repository import GraphRepository, TraceResult
from graph.builder import Neo4jClient, Neo4jConfig, GraphBuilder
from parsers import ParserManager
from semantic.engine import SemanticEngine
from matcher import CrossRepoMatcher

logger = structlog.get_logger()


class TraceService:
    def __init__(self, graph_repository: GraphRepository):
        self.repo = graph_repository
        self.logger = logger.bind(component="TraceService")
    
    def trace_api(
        self,
        api_path: str,
        method: Optional[str] = None,
        direction: str = "both",
        max_depth: int = 5,
    ) -> Dict[str, Any]:
        self.logger.info(f"Tracing API: {api_path}", method=method, direction=direction)
        
        if direction == "incoming":
            traces = self.repo.trace_incoming(api_path, method, max_depth)
            return {
                "api_path": api_path,
                "method": method,
                "direction": direction,
                "traces": [self._format_trace(t) for t in traces],
                "total": len(traces),
            }
        elif direction == "outgoing":
            traces = self.repo.trace_calls(api_path, method, max_depth)
            return {
                "api_path": api_path,
                "method": method,
                "direction": direction,
                "traces": [self._format_trace(t) for t in traces],
                "total": len(traces),
            }
        else:
            result = self.repo.trace_full_chain(api_path, method, max_depth)
            return {
                "api_path": api_path,
                "method": method,
                "direction": "both",
                "result": result,
            }
    
    def _format_trace(self, trace: TraceResult) -> Dict[str, Any]:
        return {
            "path": trace.path,
            "confidence": trace.confidence,
            "nodes": [
                {
                    "id": node.id,
                    "type": node.node_type,
                    "name": node.name,
                    "repo": node.repo,
                }
                for node in trace.nodes
            ],
        }
    
    def find_api_usages(
        self,
        api_path: str,
        method: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        apis = self.repo.find_api_by_path(api_path, method)
        
        usages = []
        for api in apis:
            call_graph = self.repo.get_api_call_graph(api.get("id", ""), direction="incoming")
            usages.append({
                "api": api,
                "callers": call_graph.get("nodes", []),
            })
        
        return usages
    
    def get_cross_repo_calls(
        self,
        repo_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        return self.repo.find_cross_repo_calls(repo_name)
    
    def get_service_apis(
        self,
        service_name: str,
    ) -> List[Dict[str, Any]]:
        return self.repo.find_service_apis(service_name)
    
    def search_apis(
        self,
        keyword: str,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        return self.repo.search_apis(keyword, limit)
    
    def get_repo_statistics(
        self,
        repo_name: str,
    ) -> Dict[str, Any]:
        return self.repo.get_repo_stats(repo_name)


class QueryService:
    def __init__(
        self,
        neo4j_client: Neo4jClient,
        parser_manager: ParserManager,
        semantic_engine: SemanticEngine,
        cross_repo_matcher: CrossRepoMatcher,
    ):
        self.client = neo4j_client
        self.parsers = parser_manager
        self.semantic = semantic_engine
        self.matcher = cross_repo_matcher
        self.logger = logger.bind(component="QueryService")
    
    def analyze_repo(
        self,
        repo_path: str,
        repo_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        from models.nodes import RepoNode, FileNode
        from models.ir import IntermediateRepresentation
        
        repo_path = Path(repo_path).resolve()
        if not repo_path.exists():
            return {"error": f"Repo path does not exist: {repo_path}"}
        
        repo_id = repo_id or repo_path.name
        
        repo_node = RepoNode.create(path=str(repo_path))
        
        graph_builder = GraphBuilder(self.client)
        graph_builder.create_repo_node(repo_node)
        
        all_ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_path.name,
            repo_path=str(repo_path),
        )
        
        file_count = 0
        for file_path in repo_path.rglob("*"):
            if file_path.is_file():
                relative_path = str(file_path.relative_to(repo_path))
                
                if not self.parsers.should_parse(file_path):
                    continue
                
                file_node = FileNode.create(
                    repo_id=repo_node.id,
                    path=str(file_path),
                    relative_path=relative_path,
                )
                
                graph_builder.create_file_node(file_node)
                
                ir = self.parsers.parse_file(file_path, repo_id, relative_path)
                if ir:
                    all_ir.files.extend(ir.files)
                    all_ir.imports.extend(ir.imports)
                    all_ir.classes.extend(ir.classes)
                    all_ir.functions.extend(ir.functions)
                    all_ir.calls.extend(ir.calls)
                    all_ir.defines.extend(ir.defines)
                    all_ir.configs.extend(ir.configs)
                    file_count += 1
        
        semantic_results = self.semantic.process(all_ir)
        
        stats = self.semantic.get_api_summary(semantic_results)
        
        return {
            "repo_id": repo_id,
            "repo_path": str(repo_path),
            "file_count": file_count,
            "stats": stats,
            "semantic_results_count": {
                "calls": len(semantic_results.get("calls", [])),
                "defines": len(semantic_results.get("defines", [])),
                "configs": len(semantic_results.get("configs", [])),
            },
        }
    
    def analyze_multiple_repos(
        self,
        repo_paths: List[str],
    ) -> Dict[str, Any]:
        results = {}
        all_semantic_results = {}
        
        for repo_path in repo_paths:
            result = self.analyze_repo(repo_path)
            repo_id = result.get("repo_id")
            results[repo_id] = result
        
        return results
    
    def find_matching_calls(
        self,
        api_path: str,
        method: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        from graph.repository import TraceResult
        
        graph_repo = GraphRepository(self.client)
        traces = graph_repo.trace_calls(api_path, method)
        
        matches = []
        for trace in traces:
            matches.append({
                "path": trace.path,
                "confidence": trace.confidence,
                "nodes": [n.__dict__ for n in trace.nodes],
            })
        
        return matches


__all__ = [
    "TraceService",
    "QueryService",
]
