import pytest
from pathlib import Path

from models.nodes import RepoNode, FileNode, APINode, FunctionNode
from models.edges import CallsAPIEdge, ContainsEdge
from models.confidence import ConfidenceScorer, ConfidenceFactors, ConfidenceLevel
from parsers.python_parser import PythonParser
from parsers.config_parser import ConfigParser
from semantic.engine import SemanticEngine, CallDetector
from matcher.cross_repo_matcher import PathNormalizer, FuzzyMatcher, CrossRepoMatcher


class TestNodes:
    def test_repo_node_creation(self):
        node = RepoNode.create(path="/path/to/repo", name="test-repo")
        assert node.name == "test-repo"
        assert node.path == "/path/to/repo"
        assert node.node_type.value == "Repo"
        assert node.id is not None
    
    def test_file_node_creation(self):
        repo_node = RepoNode.create(path="/path/to/repo")
        file_node = FileNode.create(
            repo_id=repo_node.id,
            path="/path/to/repo/main.py",
            relative_path="main.py",
            language="python",
        )
        assert file_node.name == "main.py"
        assert file_node.language == "python"
        assert file_node.repo_id == repo_node.id
    
    def test_api_node_creation(self):
        repo_node = RepoNode.create(path="/path/to/repo")
        file_node = FileNode.create(
            repo_id=repo_node.id,
            path="/path/to/repo/main.py",
            relative_path="main.py",
        )
        api_node = APINode.create(
            file_id=file_node.id,
            repo_id=repo_node.id,
            method="GET",
            path="/api/v1/users",
        )
        assert api_node.method == "GET"
        assert api_node.path == "/api/v1/users"
        assert api_node.name == "GET /api/v1/users"


class TestEdges:
    def test_calls_api_edge_creation(self):
        edge = CallsAPIEdge.create(
            source_id="func-1",
            target_id="api-1",
            http_method="GET",
            url="/api/users",
        )
        assert edge.http_method == "GET"
        assert edge.url == "/api/users"
        assert edge.edge_type.value == "CALLS_API"
    
    def test_contains_edge_creation(self):
        edge = ContainsEdge.create(
            source_id="repo-1",
            target_id="file-1",
        )
        assert edge.edge_type.value == "CONTAINS"


class TestConfidence:
    def test_confidence_scorer(self):
        scorer = ConfidenceScorer()
        
        factors = ConfidenceFactors(
            exact_match=1.0,
            annotation_match=0.75,
        )
        
        score = scorer.calculate(factors)
        assert 0.0 <= score <= 1.0
        assert score > 0.8
    
    def test_confidence_level(self):
        scorer = ConfidenceScorer()
        
        high_level = scorer.get_level(0.85)
        assert high_level == ConfidenceLevel.HIGH
        
        medium_level = scorer.get_level(0.65)
        assert medium_level == ConfidenceLevel.MEDIUM
    
    def test_cross_repo_score(self):
        scorer = ConfidenceScorer()
        
        score = scorer.score_cross_repo_match(
            path_similarity=0.9,
            method_match=1.0,
            service_match=1.0,
            context_score=0.8,
        )
        
        assert score >= 0.75


class TestPathNormalizer:
    def test_normalize_simple_path(self):
        normalizer = PathNormalizer()
        
        assert normalizer.normalize("/api/v1/users") == "/api/v1/users"
        assert normalizer.normalize("//api//v1//users") == "/api/v1/users"
    
    def test_normalize_with_id(self):
        normalizer = PathNormalizer()
        
        assert normalizer.normalize("/api/v1/users/123") == "/api/v1/users/{id}"
        assert normalizer.normalize("/api/v1/orders/456") == "/api/v1/orders/{id}"
    
    def test_normalize_with_uuid(self):
        normalizer = PathNormalizer()
        
        result = normalizer.normalize("/api/v1/users/a1b2c3d4-e5f6-7890-abcd-ef1234567890")
        assert "{uuid}" in result
    
    def test_paths_compatible(self):
        normalizer = PathNormalizer()
        
        assert normalizer.paths_compatible("/api/v1/users/123", "/api/v1/users/{id}")
        assert not normalizer.paths_compatible("/api/v1/users", "/api/v1/orders")


class TestFuzzyMatcher:
    def test_similarity(self):
        matcher = FuzzyMatcher()
        
        assert matcher.similarity("hello", "hello") == 1.0
        assert matcher.similarity("hello", "world") < 0.5
        assert matcher.similarity("api/v1/users", "api/v1/users") == 1.0
    
    def test_path_similarity(self):
        matcher = FuzzyMatcher()
        
        sim = matcher.path_similarity("/api/v1/users", "/api/v1/users")
        assert sim == 1.0
        
        sim = matcher.path_similarity("/api/v1/users/{id}", "/api/v1/users/123")
        assert sim >= 0.8


class TestPythonParser:
    def test_can_parse(self, tmp_path):
        parser = PythonParser()
        
        py_file = tmp_path / "test.py"
        py_file.touch()
        
        assert parser.can_parse(py_file) is True
        
        java_file = tmp_path / "Test.java"
        java_file.touch()
        
        assert parser.can_parse(java_file) is False
    
    def test_parse_requests_call(self, tmp_path):
        parser = PythonParser()
        
        code = '''
import requests

def get_user(user_id):
    response = requests.get(f"https://api.example.com/users/{user_id}")
    return response.json()
'''
        
        py_file = tmp_path / "api_client.py"
        py_file.write_text(code)
        
        ir = parser.parse_file(py_file, "test-repo", "api_client.py")
        
        assert ir is not None
        assert len(ir.calls) > 0
        assert ir.calls[0].client_type == "requests"
        assert ir.calls[0].http_method == "GET"


class TestConfigParser:
    def test_parse_json_config(self, tmp_path):
        parser = ConfigParser()
        
        config = {
            "api": {
                "baseUrl": "https://api.example.com",
                "endpoints": {
                    "users": "/api/v1/users",
                    "orders": "/api/v1/orders"
                }
            }
        }
        
        import json
        json_file = tmp_path / "config.json"
        json_file.write_text(json.dumps(config))
        
        ir = parser.parse_file(json_file, "test-repo", "config.json")
        
        assert ir is not None
        assert len(ir.configs) > 0
        
        api_configs = [c for c in ir.configs if c.is_api_related]
        assert len(api_configs) > 0
    
    def test_parse_yaml_config(self, tmp_path):
        parser = ConfigParser()
        
        yaml_content = '''
server:
  port: 8080
  
api:
  gateway:
    url: https://gateway.example.com
  endpoints:
    - path: /api/v1/users
      service: user-service
'''
        
        yaml_file = tmp_path / "application.yaml"
        yaml_file.write_text(yaml_content)
        
        ir = parser.parse_file(yaml_file, "test-repo", "application.yaml")
        
        assert ir is not None
        assert len(ir.configs) > 0


class TestSemanticEngine:
    def test_detect_api_call(self):
        from models.ir import CallInfo, SourceLocation
        
        engine = SemanticEngine()
        call = CallInfo(
            callee_url="https://api.example.com/v1/users",
            http_method="GET",
            client_type="requests",
            location=SourceLocation(
                file_path="/test/client.py",
                relative_path="client.py",
                line_start=10,
            ),
        )
        
        ir = type('IR', (), {'calls': [call], 'defines': [], 'configs': []})()
        
        results = engine.process(ir)
        
        assert len(results['calls']) > 0
        assert results['calls'][0].node_data['http_method'] == 'GET'


class TestCrossRepoMatcher:
    def test_match_similar_apis(self):
        matcher = CrossRepoMatcher()
        
        from semantic.engine import SemanticResult
        
        call_result = SemanticResult(
            node_type="CALL",
            node_data={
                "http_method": "GET",
                "url": "/api/v1/users/123",
                "normalized_url": "/api/v1/users/{id}",
            },
            confidence=0.9,
        )
        
        define_result = SemanticResult(
            node_type="DEFINE",
            node_data={
                "http_method": "GET",
                "path": "/api/v1/users/{id}",
                "normalized_path": "/api/v1/users/{id}",
            },
            confidence=0.9,
        )
        
        source_results = {"calls": [call_result], "defines": [], "configs": []}
        target_results = {"calls": [], "defines": [define_result], "configs": []}
        
        matches = matcher.match(
            source_results,
            target_results,
            "repo-a",
            "repo-b"
        )
        
        assert len(matches) > 0
        assert matches[0].score >= 0.75


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
