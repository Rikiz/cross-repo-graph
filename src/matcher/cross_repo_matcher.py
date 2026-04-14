import re
from typing import List, Dict, Any, Optional, Tuple, Set
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import structlog

from semantic.engine import SemanticResult
from models.confidence import ConfidenceScorer

logger = structlog.get_logger()


@dataclass
class PathMatch:
    source_path: str
    target_path: str
    source_normalized: str
    target_normalized: str
    similarity: float
    method_match: bool
    source_method: Optional[str] = None
    target_method: Optional[str] = None


@dataclass
class CrossRepoMatch:
    source_repo: str
    target_repo: str
    source_api: Dict[str, Any]
    target_api: Dict[str, Any]
    score: float
    path_similarity: float
    method_match: float
    service_match: float
    context_score: float
    evidence: List[str] = field(default_factory=list)
    
    def __lt__(self, other):
        return self.score > other.score


class PathNormalizer:
    PARAM_PATTERNS = [
        (re.compile(r'/\d+(?=/|$)'), '/{id}'),
        (re.compile(r'/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?=/|$)', re.I), '/{uuid}'),
        (re.compile(r'/[a-zA-Z0-9_\-\.]+@[a-zA-Z0-9_\-\.]+\.[a-zA-Z]{2,}(?=/|$)'), '/{email}'),
        (re.compile(r'\{[\w_]+\}'), '{param}'),
        (re.compile(r':[\w_]+'), '{param}'),
    ]
    
    def normalize(self, path: str) -> str:
        if not path:
            return "/"
        
        normalized = path.strip()
        
        if '://' in normalized:
            from urllib.parse import urlparse
            parsed = urlparse(normalized)
            normalized = parsed.path or "/"
        
        for pattern, replacement in self.PARAM_PATTERNS:
            normalized = pattern.sub(replacement, normalized)
        
        normalized = re.sub(r'/+', '/', normalized)
        
        if not normalized.startswith('/'):
            normalized = '/' + normalized
        
        parts = normalized.split('/')
        normalized_parts = []
        for part in parts:
            if part:
                normalized_parts.append(part)
        
        return '/' + '/'.join(normalized_parts)
    
    def extract_params(self, path: str) -> List[str]:
        params = []
        
        param_pattern = re.compile(r'\{([\w_]+)\}')
        params.extend(param_pattern.findall(path))
        
        colon_pattern = re.compile(r':([\w_]+)')
        params.extend(colon_pattern.findall(path))
        
        return list(set(params))
    
    def paths_compatible(self, path1: str, path2: str) -> bool:
        norm1 = self.normalize(path1)
        norm2 = self.normalize(path2)
        
        return norm1 == norm2


class FuzzyMatcher:
    def __init__(self, threshold: float = 0.85):
        self.threshold = threshold
    
    def similarity(self, str1: str, str2: str) -> float:
        if not str1 or not str2:
            return 0.0
        
        if str1 == str2:
            return 1.0
        
        return SequenceMatcher(None, str1, str2).ratio()
    
    def path_similarity(self, path1: str, path2: str) -> float:
        norm1 = path1.strip().lower()
        norm2 = path2.strip().lower()
        
        if norm1 == norm2:
            return 1.0
        
        parts1 = norm1.split('/')
        parts2 = norm2.split('/')
        
        parts1 = [p for p in parts1 if p]
        parts2 = [p for p in parts2 if p]
        
        if len(parts1) != len(parts2):
            length_penalty = abs(len(parts1) - len(parts2)) / max(len(parts1), len(parts2), 1)
            base_similarity = self.similarity(norm1, norm2)
            return base_similarity * (1 - length_penalty * 0.5)
        
        part_scores = []
        for p1, p2 in zip(parts1, parts2):
            if p1 == p2:
                part_scores.append(1.0)
            elif '{param}' in p1 or '{param}' in p2:
                if '{param}' in p1 and '{param}' in p2:
                    part_scores.append(1.0)
                elif '{param}' in p1 or '{param}' in p2:
                    part_scores.append(0.8)
            else:
                part_scores.append(self.similarity(p1, p2))
        
        if not part_scores:
            return 0.0
        
        return sum(part_scores) / len(part_scores)
    
    def is_match(self, str1: str, str2: str) -> bool:
        return self.similarity(str1, str2) >= self.threshold


class ServiceMapper:
    DEFAULT_MAPPINGS = {
        "user-service": ["user", "users", "userapi", "user-api", "userapp"],
        "order-service": ["order", "orders", "orderapi", "order-api", "orderapp"],
        "product-service": ["product", "products", "productapi", "product-api", "productapp"],
        "payment-service": ["payment", "payments", "paymentapi", "payment-api", "paymentapp"],
        "notification-service": ["notification", "notifications", "notify", "notify-service"],
        "auth-service": ["auth", "authentication", "auth-api", "login-service"],
        "gateway": ["api-gateway", "gateway-service", "gateway-api"],
    }
    
    def __init__(self, custom_mappings: Optional[Dict[str, List[str]]] = None):
        self.mappings = {**self.DEFAULT_MAPPINGS, **(custom_mappings or {})}
        self.reverse_mappings = self._build_reverse_mappings()
    
    def _build_reverse_mappings(self) -> Dict[str, str]:
        reverse = {}
        for canonical, aliases in self.mappings.items():
            reverse[canonical.lower()] = canonical
            for alias in aliases:
                reverse[alias.lower()] = canonical
        return reverse
    
    def get_canonical_name(self, service_name: str) -> Optional[str]:
        return self.reverse_mappings.get(service_name.lower())
    
    def are_same_service(self, service1: str, service2: str) -> bool:
        if not service1 or not service2:
            return False
        
        canonical1 = self.get_canonical_name(service1)
        canonical2 = self.get_canonical_name(service2)
        
        if canonical1 and canonical2:
            return canonical1 == canonical2
        
        fuzzy_matcher = FuzzyMatcher(threshold=0.85)
        return fuzzy_matcher.is_match(service1.lower(), service2.lower())
    
    def extract_service_from_url(self, url: str) -> Optional[str]:
        if '://' in url:
            from urllib.parse import urlparse
            parsed = urlparse(url)
            domain = parsed.netloc
            
            for canonical, aliases in self.mappings.items():
                if canonical.lower() in domain.lower():
                    return canonical
                for alias in aliases:
                    if alias.lower() in domain.lower():
                        return canonical
        
        return None


class CrossRepoMatcher:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        
        self.path_normalizer = PathNormalizer()
        self.fuzzy_matcher = FuzzyMatcher(
            threshold=config.get("fuzzy_threshold", 0.85)
        )
        self.service_mapper = ServiceMapper(
            config.get("service_mappings", {})
        )
        self.confidence_scorer = ConfidenceScorer()
        
        self.weights = {
            "path_similarity": config.get("path_similarity_weight", 0.35),
            "method_match": config.get("method_match_weight", 0.25),
            "service_match": config.get("service_match_weight", 0.20),
            "context_score": config.get("context_score_weight", 0.20),
        }
        self.min_score_threshold = config.get("min_score_threshold", 0.75)
        
        self.logger = logger.bind(component="CrossRepoMatcher")
    
    def match(
        self,
        source_results: Dict[str, List[SemanticResult]],
        target_results: Dict[str, List[SemanticResult]],
        source_repo: str,
        target_repo: str,
    ) -> List[CrossRepoMatch]:
        matches = []
        
        source_calls = source_results.get("calls", [])
        target_defines = target_results.get("defines", [])
        
        for call in source_calls:
            for define in target_defines:
                match = self._match_call_to_define(
                    call, define, source_repo, target_repo
                )
                if match and match.score >= self.min_score_threshold:
                    matches.append(match)
        
        source_configs = source_results.get("configs", [])
        target_defines = target_results.get("defines", [])
        
        for config in source_configs:
            for define in target_defines:
                match = self._match_config_to_define(
                    config, define, source_repo, target_repo
                )
                if match and match.score >= self.min_score_threshold:
                    matches.append(match)
        
        matches.sort()
        
        return matches
    
    def _match_call_to_define(
        self,
        call: SemanticResult,
        define: SemanticResult,
        source_repo: str,
        target_repo: str,
    ) -> Optional[CrossRepoMatch]:
        call_url = call.node_data.get("normalized_url") or call.node_data.get("url", "")
        define_path = define.node_data.get("normalized_path") or define.node_data.get("path", "")
        
        call_method = call.node_data.get("http_method", "GET")
        define_method = define.node_data.get("http_method", "GET")
        
        path_similarity = self.fuzzy_matcher.path_similarity(call_url, define_path)
        
        method_match = 1.0 if call_method.upper() == define_method.upper() else 0.0
        
        call_service = call.node_data.get("service") or self.service_mapper.extract_service_from_url(call_url)
        define_service = define.node_data.get("service")
        service_match = 1.0 if self.service_mapper.are_same_service(call_service or "", define_service or "") else 0.0
        
        context_score = self._calculate_context_score(call, define)
        
        score = self.confidence_scorer.score_cross_repo_match(
            path_similarity=path_similarity,
            method_match=method_match,
            service_match=service_match,
            context_score=context_score,
        )
        
        evidence = []
        evidence.append(f"Path similarity: {path_similarity:.2%}")
        evidence.append(f"Method match: {call_method} vs {define_method}")
        if service_match > 0:
            evidence.append(f"Service match: {call_service} -> {define_service}")
        
        return CrossRepoMatch(
            source_repo=source_repo,
            target_repo=target_repo,
            source_api=call.node_data,
            target_api=define.node_data,
            score=score,
            path_similarity=path_similarity,
            method_match=method_match,
            service_match=service_match,
            context_score=context_score,
            evidence=evidence,
        )
    
    def _match_config_to_define(
        self,
        config: SemanticResult,
        define: SemanticResult,
        source_repo: str,
        target_repo: str,
    ) -> Optional[CrossRepoMatch]:
        config_candidates = config.node_data.get("api_candidates", [])
        
        if not config_candidates:
            return None
        
        define_path = define.node_data.get("normalized_path") or define.node_data.get("path", "")
        define_method = define.node_data.get("http_method", "GET")
        
        best_match = None
        best_score = 0.0
        
        for candidate in config_candidates:
            path_similarity = self.fuzzy_matcher.path_similarity(candidate, define_path)
            
            method_match = 0.5
            
            service_match = 0.0
            config_context = config.node_data.get("context")
            if config_context:
                if config_context in ["gateway", "proxy", "route"]:
                    service_match = 0.5
            
            context_score = 0.7 if config.node_data.get("context") else 0.5
            
            score = self.confidence_scorer.score_cross_repo_match(
                path_similarity=path_similarity,
                method_match=method_match,
                service_match=service_match,
                context_score=context_score,
            )
            
            if score > best_score:
                best_score = score
                best_match = (candidate, path_similarity, method_match, service_match, context_score)
        
        if not best_match or best_score < self.min_score_threshold:
            return None
        
        evidence = []
        evidence.append(f"Config key: {config.node_data.get('key')}")
        evidence.append(f"Config value: {config.node_data.get('value')}")
        evidence.append(f"Path similarity: {best_match[1]:.2%}")
        
        return CrossRepoMatch(
            source_repo=source_repo,
            target_repo=target_repo,
            source_api=config.node_data,
            target_api=define.node_data,
            score=best_score,
            path_similarity=best_match[1],
            method_match=best_match[2],
            service_match=best_match[3],
            context_score=best_match[4],
            evidence=evidence,
        )
    
    def _calculate_context_score(
        self,
        call: SemanticResult,
        define: SemanticResult,
    ) -> float:
        score = 0.5
        
        call_client = call.node_data.get("client_type")
        define_annotations = define.node_data.get("annotations", [])
        
        if call_client in ["FeignClient", "RestTemplate"]:
            score += 0.1
            if any(ann.startswith("Feign") for ann in define_annotations):
                score += 0.2
        
        if call.node_data.get("caller_function"):
            score += 0.1
        
        if define.node_data.get("function_name"):
            score += 0.1
        
        return min(1.0, score)
    
    def multi_repo_match(
        self,
        all_reporepores_results: Dict[str, Dict[str, List[SemanticResult]]],
    ) -> List[CrossRepoMatch]:
        all_matches = []
        repo_ids = list(all_results.keys())
        
        for i, source_repo in enumerate(repo_ids):
            for target_repo in repo_ids[i+1:]:
                if source_repo == target_repo:
                    continue
                
                matches = self.match(
                    all_results[source_repo],
                    all_results[target_repo],
                    source_repo,
                    target_repo,
                )
                all_matches.extend(matches)
        
        all_matches.sort()
        
        return all_matches
    
    def find_matching_api(
        self,
        api_path: str,
        method: str,
        all_defines: List[SemanticResult],
    ) -> List[Tuple[SemanticResult, float]]:
        matches = []
        
        normalized_path = self.path_normalizer.normalize(api_path)
        
        for define in all_defines:
            define_path = define.node_data.get("normalized_path") or define.node_data.get("path", "")
            define_method = define.node_data.get("http_method", "GET")
            
            path_similarity = self.fuzzy_matcher.path_similarity(normalized_path, define_path)
            method_match = 1.0 if method.upper() == define_method.upper() else 0.0
            
            score = (
                self.weights["path_similarity"] * path_similarity +
                self.weights["method_match"] * method_match
            )
            
            if score >= self.min_score_threshold * 0.8:
                matches.append((define, score))
        
        matches.sort(key=lambda x: x[1], reverse=True)
        
        return matches


__all__ = [
    "PathNormalizer",
    "FuzzyMatcher",
    "ServiceMapper",
    "CrossRepoMatcher",
    "CrossRepoMatch",
    "PathMatch",
]
