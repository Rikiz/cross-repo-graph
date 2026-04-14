from typing import Optional, Dict, Any, List
from dataclasses import dataclass
import structlog

from neo4j import GraphDatabase, Driver, Session
from neo4j.exceptions import ServiceUnavailable, AuthError
from tenacity import retry, stop_after_attempt, wait_exponential

from models.nodes import (
    BaseNode,
    RepoNode,
    FileNode,
    APINode,
    FunctionNode,
    ClassNode,
    ConfigNode,
    ServiceNode,
    ExternalURLNode,
)
from models.edges import (
    BaseEdge,
    ContainsEdge,
    DeclaresEdge,
    CallsAPIEdge,
    ConfiguresAPIEdge,
    MapsToServiceEdge,
)
from semantic.engine import SemanticResult
from matcher.cross_repo_matcher import CrossRepoMatch

logger = structlog.get_logger()


@dataclass
class Neo4jConfig:
    uri: str = "bolt://localhost:7687"
    username: str = "neo4j"
    password: str = "password"
    database: str = "neo4j"
    max_connection_pool_size: int = 50
    connection_timeout: int = 30


class Neo4jClient:
    def __init__(self, config: Neo4jConfig):
        self.config = config
        self.driver: Optional[Driver] = None
        self.logger = logger.bind(component="Neo4jClient")
    
    def connect(self) -> bool:
        try:
            self.driver = GraphDatabase.driver(
                self.config.uri,
                auth=(self.config.username, self.config.password),
                max_connection_pool_size=self.config.max_connection_pool_size,
                connection_timeout=self.config.connection_timeout,
            )
            self.driver.verify_connectivity()
            self.logger.info("Connected to Neo4j", uri=self.config.uri)
            return True
        except ServiceUnavailable as e:
            self.logger.error("Failed to connect to Neo4j: Service unavailable", error=str(e))
            return False
        except AuthError as e:
            self.logger.error("Failed to authenticate to Neo4j", error=str(e))
            return False
        except Exception as e:
            self.logger.error("Failed to connect to Neo4j", error=str(e))
            return False
    
    def close(self):
        if self.driver:
            self.driver.close()
            self.logger.info("Neo4j connection closed")
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def execute_query(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        if not self.driver:
            raise RuntimeError("Neo4j driver not initialized")
        
        parameters = parameters or {}
        
        with self.driver.session(database=self.config.database) as session:
            result = session.run(query, parameters)
            return [record.data() for record in result]
    
    def create_indexes(self):
        index_queries = [
            "CREATE INDEX repo_name_idx IF NOT EXISTS FOR (n:Repo) ON (n.name)",
            "CREATE INDEX repo_path_idx IF NOT EXISTS FOR (n:Repo) ON (n.path)",
            "CREATE INDEX file_path_idx IF NOT EXISTS FOR (n:File) ON (n.path)",
            "CREATE INDEX api_path_idx IF NOT EXISTS FOR (n:API) ON (n.normalized_path)",
            "CREATE INDEX api_method_idx IF NOT EXISTS FOR (n:API) ON (n.method)",
            "CREATE INDEX function_name_idx IF NOT EXISTS FOR (n:Function) ON (n.name)",
            "CREATE INDEX class_name_idx IF NOT EXISTS FOR (n:Class) ON (n.name)",
            "CREATE INDEX service_name_idx IF NOT EXISTS FOR (n:Service) ON (n.service_name)",
            "CREATE INDEX node_id_idx IF NOT EXISTS FOR (n) ON (n.id)",
        ]
        
        for query in index_queries:
            try:
                self.execute_query(query)
            except Exception as e:
                self.logger.warning(f"Failed to create index: {e}")
        
        self.logger.info("Indexes created successfully")
    
    def clear_database(self):
        query = "MATCH (n) DETACH DELETE n"
        self.execute_query(query)
        self.logger.info("Database cleared")


class GraphBuilder:
    def __init__(self, neo4j_client: Neo4jClient, config: Optional[Dict[str, Any]] = None):
        self.client = neo4j_client
        self.config = config or {}
        self.batch_size = self.config.get("batch_size", 1000)
        self.logger = logger.bind(component="GraphBuilder")
    
    def create_repo_node(self, repo_node: RepoNode) -> bool:
        query = """
        MERGE (r:Repo {id: $id})
        SET r += $properties
        RETURN r
        """
        
        properties = repo_node.to_neo4j_dict()
        
        try:
            self.client.execute_query(query, {"id": repo_node.id, "properties": properties})
            return True
        except Exception as e:
            self.logger.error(f"Failed to create repo node: {e}")
            return False
    
    def create_file_node(self, file_node: FileNode) -> bool:
        query = """
        MATCH (r:Repo {id: $repo_id})
        MERGE (f:File {id: $id})
        SET f += $properties
        MERGE (r)-[:CONTAINS]->(f)
        RETURN f
        """
        
        properties = file_node.to_neo4j_dict()
        
        try:
            self.client.execute_query(
                query,
                {"repo_id": file_node.repo_id, "id": file_node.id, "properties": properties}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create file node: {e}")
            return False
    
    def create_api_node(self, api_node: APINode) -> bool:
        query = """
        MATCH (f:File {id: $file_id})
        MERGE (a:API {id: $id})
        SET a += $properties
        MERGE (f)-[:DECLARES]->(a)
        RETURN a
        """
        
        properties = api_node.to_neo4j_dict()
        
        try:
            self.client.execute_query(
                query,
                {"file_id": api_node.file_id, "id": api_node.id, "properties": properties}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create API node: {e}")
            return False
    
    def create_function_node(self, func_node: FunctionNode) -> bool:
        query = """
        MATCH (f:File {id: $file_id})
        MERGE (fn:Function {id: $id})
        SET fn += $properties
        MERGE (f)-[:CONTAINS]->(fn)
        RETURN fn
        """
        
        properties = func_node.to_neo4j_dict()
        
        try:
            self.client.execute_query(
                query,
                {"file_id": func_node.file_id, "id": func_node.id, "properties": properties}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create function node: {e}")
            return False
    
    def create_service_node(self, service_node: ServiceNode) -> bool:
        query = """
        MATCH (r:Repo {id: $repo_id})
        MERGE (s:Service {id: $id})
        SET s += $properties
        MERGE (r)-[:CONTAINS]->(s)
        RETURN s
        """
        
        properties = service_node.to_neo4j_dict()
        
        try:
            self.client.execute_query(
                query,
                {"repo_id": service_node.repo_id, "id": service_node.id, "properties": properties}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create service node: {e}")
            return False
    
    def create_config_node(self, config_node: ConfigNode) -> bool:
        query = """
        MATCH (f:File {id: $file_id})
        MERGE (c:Config {id: $id})
        SET c += $properties
        MERGE (f)-[:CONTAINS]->(c)
        RETURN c
        """
        
        properties = config_node.to_neo4j_dict()
        
        try:
            self.client.execute_query(
                query,
                {"file_id": config_node.file_id, "id": config_node.id, "properties": properties}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create config node: {e}")
            return False
    
    def create_calls_api_edge(
        self,
        caller_id: str,
        api_id: str,
        edge_data: Dict[str, Any],
    ) -> bool:
        query = """
        MATCH (caller) WHERE caller.id = $caller_id
        MATCH (api:API) WHERE api.id = $api_id
        MERGE (caller)-[e:CALLS_API]->(api)
        SET e += $properties
        RETURN e
        """
        
        try:
            self.client.execute_query(
                query,
                {"caller_id": caller_id, "api_id": api_id, "properties": edge_data}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create CALLS_API edge: {e}")
            return False
    
    def create_configures_api_edge(
        self,
        config_id: str,
        api_id: str,
        edge_data: Dict[str, Any],
    ) -> bool:
        query = """
        MATCH (c:Config) WHERE c.id = $config_id
        MATCH (a:API) WHERE a.id = $api_id
        MERGE (c)-[e:CONFIGURES_API]->(a)
        SET e += $properties
        RETURN e
        """
        
        try:
            self.client.execute_query(
                query,
                {"config_id": config_id, "api_id": api_id, "properties": edge_data}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create CONFIGURES_API edge: {e}")
            return False
    
    def create_cross_repo_call_edge(
        self,
        source_api_id: str,
        target_api_id: str,
        match: CrossRepoMatch,
    ) -> bool:
        query = """
        MATCH (source:API) WHERE source.id = $source_id
        MATCH (target:API) WHERE target.id = $target_id
        MERGE (source)-[e:CALLS_API {is_cross_repo: true}]->(target)
        SET e += $properties
        RETURN e
        """
        
        properties = {
            "confidence": match.score,
            "path_similarity": match.path_similarity,
            "method_match": match.method_match,
            "service_match": match.service_match,
            "context_score": match.context_score,
            "evidence": "; ".join(match.evidence),
        }
        
        try:
            self.client.execute_query(
                query,
                {"source_id": source_api_id, "target_id": target_api_id, "properties": properties}
            )
            return True
        except Exception as e:
            self.logger.error(f"Failed to create cross-repo CALLS_API edge: {e}")
            return False
    
    def batch_create_nodes(self, nodes: List[BaseNode]) -> int:
        created = 0
        
        for node in nodes:
            if isinstance(node, RepoNode):
                if self.create_repo_node(node):
                    created += 1
            elif isinstance(node, FileNode):
                if self.create_file_node(node):
                    created += 1
            elif isinstance(node, APINode):
                if self.create_api_node(node):
                    created += 1
            elif isinstance(node, FunctionNode):
                if self.create_function_node(node):
                    created += 1
            elif isinstance(node, ServiceNode):
                if self.create_service_node(node):
                    created += 1
            elif isinstance(node, ConfigNode):
                if self.create_config_node(node):
                    created += 1
        
        return created
    
    def build_from_semantic_results(
        self,
        repo_id: str,
        file_id: str,
        repo_path: str,
        semantic_results: Dict[str, List[SemanticResult]],
    ) -> Dict[str, int]:
        stats = {
            "apis_created": 0,
            "functions_created": 0,
            "configs_created": 0,
            "calls_created": 0,
            "configures_created": 0,
        }
        
        apis = semantic_results.get("defines", [])
        for api_result in apis:
            api_data = api_result.node_data
            
            api_node = APINode.create(
                file_id=file_id,
                repo_id=repo_id,
                method=api_data.get("http_method", "GET"),
                path=api_data.get("path", "/"),
                normalized_path=api_data.get("normalized_path"),
                service=api_data.get("service"),
                metadata={"annotations": api_data.get("annotations", [])},
                confidence=api_result.confidence,
                source=repo_path,
            )
            
            if self.create_api_node(api_node):
                stats["apis_created"] += 1
        
        calls = semantic_results.get("calls", [])
        for call_result in calls:
            call_data = call_result.node_data
            
            api_node = APINode.create(
                file_id=file_id,
                repo_id=repo_id,
                method=call_data.get("http_method", "GET"),
                path=call_data.get("normalized_url", call_data.get("url", "/")),
                normalized_path=call_data.get("normalized_url"),
                metadata={"is_call": True, "client_type": call_data.get("client_type")},
                confidence=call_result.confidence,
                source=repo_path,
            )
            
            if self.create_api_node(api_node):
                stats["calls_created"] += 1
        
        configs = semantic_results.get("configs", [])
        for config_result in configs:
            config_data = config_result.node_data
            
            config_node = ConfigNode.create(
                file_id=file_id,
                repo_id=repo_id,
                key=config_data.get("key", ""),
                value=config_data.get("value", ""),
                config_type=config_data.get("config_type", "unknown"),
                is_api_related=config_data.get("is_api_related", False),
                context=config_data.get("context"),
                confidence=config_result.confidence,
            )
            
            if self.create_config_node(config_node):
                stats["configs_created"] += 1
        
        return stats

    def create_cross_repo_edges(
        self,
        matches: List[CrossRepoMatch],
        api_id_map: Dict[str, str],
    ) -> int:
        created = 0
        
        for match in matches:
            source_path = match.source_api.get("normalized_url") or match.source_api.get("url") or match.source_api.get("path")
            target_path = match.target_api.get("normalized_path") or match.target_api.get("path")
            
            source_key = f"{match.source_api.get('http_method', 'GET')}:{source_path}"
            target_key = f"{match.target_api.get('http_method', 'GET')}:{target_path}"
            
            source_id = api_id_map.get(source_key)
            target_id = api_id_map.get(target_key)
            
            if source_id and target_id:
                if self.create_cross_repo_call_edge(source_id, target_id, match):
                    created += 1
        
        return created


__all__ = [
    "Neo4jConfig",
    "Neo4jClient",
    "GraphBuilder",
]
