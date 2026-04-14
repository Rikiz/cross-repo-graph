import re
from typing import List, Dict, Any, Optional, Set, Tuple
from dataclasses import dataclass, field
import structlog

from models.ir import (
    IntermediateRepresentation,
    CallInfo,
    DefineInfo,
    ConfigInfo,
    SourceLocation,
)
from models.confidence import ConfidenceScorer, ConfidenceFactors

logger = structlog.get_logger()


@dataclass
class SemanticResult:
    node_type: str
    node_data: Dict[str, Any]
    confidence: float
    evidence: List[str] = field(default_factory=list)
    source_location: Optional[SourceLocation] = None


class CallDetector:
    HTTP_CLIENTS_PYTHON = {
        "requests": ["get", "post", "put", "delete", "patch", "request"],
        "httpx": ["get", "post", "put", "delete", "patch", "request"],
        "aiohttp": ["get", "post", "put", "delete", "patch"],
        "urllib": ["urlopen", "request"],
    }
    
    HTTP_CLIENTS_JAVA = {
        "RestTemplate": {
            "methods": ["getForObject", "postForObject", "put", "delete", "exchange", "execute"],
            "method_mapping": {
                "getForObject": "GET",
                "getForEntity": "GET",
                "postForObject": "POST",
                "postForEntity": "POST",
                "put": "PUT",
                "delete": "DELETE",
            },
        },
        "WebClient": {
            "methods": ["get", "post", "put", "delete", "patch"],
            "method_mapping": {
                "get": "GET",
                "post": "POST",
                "put": "PUT",
                "delete": "DELETE",
                "patch": "PATCH",
            },
        },
        "FeignClient": {
            "is_annotation": True,
            "methods": [],
        },
    }
    
    HTTP_CLIENTS_TYPESCRIPT = {
        "axios": {
            "methods": ["get", "post", "put", "delete", "patch", "request"],
            "method_mapping": {
                "get": "GET",
                "post": "POST",
                "put": "PUT",
                "delete": "DELETE",
                "patch": "PATCH",
            },
        },
        "fetch": {
            "is_fetch": True,
            "methods": ["fetch"],
        },
    }
    
    def __init__(self, confidence_scorer: ConfidenceScorer):
        self.scorer = confidence_scorer
    
    def detect(self, ir: IntermediateRepresentation) -> List[SemanticResult]:
        results = []
        
        for call in ir.calls:
            result = self._process_call(call)
            if result:
                results.append(result)
        
        return results
    
    def _process_call(self, call: CallInfo) -> Optional[SemanticResult]:
        if not self._is_valid_call(call):
            return None
        
        evidence = []
        evidence.append(f"HTTP client: {call.client_type}")
        evidence.append(f"Method: {call.http_method}")
        evidence.append(f"URL: {call.callee_url}")
        
        confidence = call.confidence
        
        return SemanticResult(
            node_type="CALL",
            node_data={
                "http_method": call.http_method,
                "url": call.callee_url,
                "client_type": call.client_type,
                "caller_function": call.caller_function,
                "caller_class": call.caller_class,
                "normalized_url": self._normalize_url(call.callee_url),
            },
            confidence=confidence,
            evidence=evidence,
            source_location=call.location,
        )
    
    def _is_valid_call(self, call: CallInfo) -> bool:
        if not call.callee_url:
            return False
        
        if call.callee_url in ["{unknown}", "{param}", ""]:
            return False
        
        valid_clients = (
            set(self.HTTP_CLIENTS_PYTHON.keys()) |
            set(self.HTTP_CLIENTS_JAVA.keys()) |
            set(self.HTTP_CLIENTS_TYPESCRIPT.keys())
        )
        
        if call.client_type not in valid_clients and call.client_type != "unknown":
            return False
        
        return True
    
    def _normalize_url(self, url: str) -> str:
        normalized = url
        
        if "://" in url:
            parts = url.split("://", 1)
            if len(parts) == 2:
                path_parts = parts[1].split("/", 1)
                if len(path_parts) > 1:
                    normalized = "/" + path_parts[1]
                else:
                    normalized = "/"
        
        normalized = re.sub(r'\{[\w_]+\}', '{param}', normalized)
        normalized = re.sub(r':[\w_]+', '{param}', normalized)
        normalized = re.sub(r'/\d+(?=/|$)', '/{id}', normalized)
        
        return normalized


class DefineDetector:
    SPRING_ANNOTATIONS = {
        "GetMapping": "GET",
        "PostMapping": "POST",
        "PutMapping": "PUT",
        "DeleteMapping": "DELETE",
        "PatchMapping": "PATCH",
        "RequestMapping": None,
    }
    
    PYTHON_DECORATORS = {
        "route": None,
        "get": "GET",
        "post": "POST",
        "put": "PUT",
        "delete": "DELETE",
        "patch": "PATCH",
        "api_route": None,
        "api_view": None,
    }
    
    TS_DECORATORS = {
        "Get": "GET",
        "Post": "POST",
        "Put": "PUT",
        "Delete": "DELETE",
        "Patch": "PATCH",
    }
    
    def __init__(self, confidence_scorer: ConfidenceScorer):
        self.scorer = confidence_scorer
    
    def detect(self, ir: IntermediateRepresentation) -> List[SemanticResult]:
        results = []
        
        for define in ir.defines:
            result = self._process_define(define)
            if result:
                results.append(result)
        
        return results
    
    def _process_define(self, define: DefineInfo) -> Optional[SemanticResult]:
        if not self._is_valid_define(define):
            return None
        
        evidence = []
        evidence.append(f"Function: {define.function_name}")
        evidence.append(f"Method: {define.http_method}")
        evidence.append(f"Path: {define.api_path}")
        
        if define.annotations:
            evidence.append(f"Annotations: {', '.join(define.annotations)}")
        
        confidence = define.confidence
        
        return SemanticResult(
            node_type="DEFINE",
            node_data={
                "http_method": define.http_method,
                "path": define.api_path,
                "normalized_path": self._normalize_path(define.api_path),
                "function_name": define.function_name,
                "class_name": define.class_name,
                "annotations": define.annotations,
                "parameters": define.parameters,
            },
            confidence=confidence,
            evidence=evidence,
            source_location=define.location,
        )
    
    def _is_valid_define(self, define: DefineInfo) -> bool:
        if not define.api_path:
            return False
        
        if not define.api_path.startswith("/"):
            return False
        
        valid_methods = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}
        if define.http_method.upper() not in valid_methods:
            return False
        
        return True
    
    def _normalize_path(self, path: str) -> str:
        normalized = path
        
        normalized = re.sub(r'\{[\w_]+\}', '{param}', normalized)
        normalized = re.sub(r':[\w_]+', '{param}', normalized)
        normalized = re.sub(r'/\d+(?=/|$)', '/{id}', normalized)
        
        if not normalized.endswith('/'):
            pass
        
        return normalized


class ConfigClassifier:
    API_KEYS_JSON = {
        "url", "uri", "targetUri", "targetURL", "endpoint", "api",
        "baseUrl", "serviceUrl", "service_url", "api_url", "apiUrl",
        "base_url", "host", "server", "upstream", "backend"
    }
    
    API_KEYS_YAML = {
        "url", "uri", "endpoint", "service", "base-url", "baseUrl",
        "routes", "path", "gateway", "upstream", "backend", "proxy",
        "server", "host", "target", "destination"
    }
    
    GATEWAY_KEYS = {
        "x-backend-gateway", "x-forward-url", "x-service-name",
        "x-upstream", "x-target-service", "backend", "proxy",
        "gateway", "upstream", "lb", "load-balancer"
    }
    
    FORBIDDEN_KEYS = {
        "redirect", "static", "template", "error_page", "mock",
        "fallback", "test", "example", "doc", "doc_url", "documentation",
        "license", "repository", "homepage", "bugs", "author"
    }
    
    API_PATTERNS = [
        re.compile(r'^/[\w/\-{}:.]+$'),
        re.compile(r'^https?://'),
        re.compile(r'\{[\w-]+\}'),
    ]
    
    def __init__(self, confidence_scorer: ConfidenceScorer):
        self.scorer = confidence_scorer
    
    def classify(self, ir: IntermediateRepresentation) -> List[SemanticResult]:
        results = []
        
        for config in ir.configs:
            result = self._process_config(config)
            if result:
                results.append(result)
        
        return results
    
    def _process_config(self, config: ConfigInfo) -> Optional[SemanticResult]:
        if self._is_forbidden(config.key):
            return None
        
        is_api_key = self._is_api_related_key(config.key)
        matches_pattern = self._matches_api_pattern(str(config.value))
        
        if not is_api_key and not matches_pattern:
            return None
        
        context = self._determine_context(config)
        confidence = self.scorer.score_config(
            config.model_dump(),
            is_api_key=is_api_key,
            matches_pattern=matches_pattern,
        )
        
        evidence = []
        evidence.append(f"Key: {config.key}")
        evidence.append(f"Value: {config.value}")
        if is_api_key:
            evidence.append("Identified as API-related key")
        if matches_pattern:
            evidence.append("Value matches API pattern")
        if context:
            evidence.append(f"Context: {context}")
        
        return SemanticResult(
            node_type="CONFIG",
            node_data={
                "key": config.key,
                "value": str(config.value),
                "config_type": config.config_type,
                "is_api_related": True,
                "context": context,
                "api_candidates": self._extract_api_candidates(str(config.value)),
            },
            confidence=confidence,
            evidence=evidence,
            source_location=config.location,
        )
    
    def _is_forbidden(self, key: str) -> bool:
        key_lower = key.lower()
        for forbidden in self.FORBIDDEN_KEYS:
            if forbidden in key_lower:
                return True
        return False
    
    def _is_api_related_key(self, key: str) -> bool:
        key_lower = key.lower().split('.')[-1]
        
        all_api_keys = self.API_KEYS_JSON | self.API_KEYS_YAML | self.GATEWAY_KEYS
        
        for api_key in all_api_keys:
            if api_key.lower() in key_lower:
                return True
        
        return False
    
    def _matches_api_pattern(self, value: str) -> bool:
        for pattern in self.API_PATTERNS:
            if pattern.search(value):
                return True
        return False
    
    def _determine_context(self, config: ConfigInfo) -> Optional[str]:
        key_lower = config.key.lower()
        
        if config.context:
            return config.context
        
        if "gateway" in key_lower or any(gk in key_lower for gk in self.GATEWAY_KEYS):
            return "gateway"
        if "route" in key_lower:
            return "route"
        if "service" in key_lower:
            return "service"
        if "proxy" in key_lower or "upstream" in key_lower:
            return "proxy"
        
        return None
    
    def _extract_api_candidates(self, value: str) -> List[str]:
        candidates = []
        
        if value.startswith('/'):
            candidates.append(value)
        
        if value.startswith('http://') or value.startswith('https://'):
            from urllib.parse import urlparse
            parsed = urlparse(value)
            if parsed.path:
                candidates.append(parsed.path)
        
        return candidates


class SemanticEngine:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.confidence_scorer = ConfidenceScorer(
            weights=config.get("confidence", {}).get("weights", {})
        )
        self.call_detector = CallDetector(self.confidence_scorer)
        self.define_detector = DefineDetector(self.confidence_scorer)
        self.config_classifier = ConfigClassifier(self.confidence_scorer)
        
        self.logger = logger.bind(component="SemanticEngine")
    
    def process(self, ir: IntermediateRepresentation) -> Dict[str, List[SemanticResult]]:
        self.logger.info(f"Processing IR for repo: {ir.repo_id}")
        
        calls = self.call_detector.detect(ir)
        defines = self.define_detector.detect(ir)
        configs = self.config_classifier.classify(ir)
        
        self.logger.info(
            f"Semantic analysis complete",
            calls=len(calls),
            defines=len(defines),
            configs=len(configs),
        )
        
        return {
            "calls": calls,
            "defines": defines,
            "configs": configs,
        }
    
    def get_api_summary(self, results: Dict[str, List[SemanticResult]]) -> Dict[str, Any]:
        calls = results.get("calls", [])
        defines = results.get("defines", [])
        configs = results.get("configs", [])
        
        api_endpoints = set()
        for d in defines:
            path = d.node_data.get("normalized_path", d.node_data.get("path"))
            method = d.node_data.get("http_method")
            if path and method:
                api_endpoints.add(f"{method} {path}")
        
        called_apis = set()
        for c in calls:
            url = c.node_data.get("normalized_url", c.node_data.get("url"))
            method = c.node_data.get("http_method")
            if url and method:
                called_apis.add(f"{method} {url}")
        
        config_apis = set()
        for cfg in configs:
            candidates = cfg.node_data.get("api_candidates", [])
            for candidate in candidates:
                config_apis.add(candidate)
        
        return {
            "defined_endpoints": list(api_endpoints),
            "called_apis": list(called_apis),
            "config_api_candidates": list(config_apis),
            "total_calls": len(calls),
            "total_defines": len(defines),
            "total_api_configs": len(configs),
        }
    
    def filter_high_confidence(
        self,
        results: Dict[str, List[SemanticResult]],
        threshold: float = 0.7,
    ) -> Dict[str, List[SemanticResult]]:
        filtered = {}
        
        for result_type, items in results.items():
            filtered[result_type] = [
                item for item in items if item.confidence >= threshold
            ]
        
        return filtered


__all__ = [
    "CallDetector",
    "DefineDetector",
    "ConfigClassifier",
    "SemanticEngine",
    "SemanticResult",
]
