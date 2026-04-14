from enum import Enum
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    VERY_LOW = "very_low"


@dataclass
class ConfidenceFactors:
    exact_match: float = 0.0
    fuzzy_match: float = 0.0
    pattern_match: float = 0.0
    config_inference: float = 0.0
    naming_convention: float = 0.0
    context_match: float = 0.0
    annotation_match: float = 0.0
    cross_repo_evidence: float = 0.0


class ConfidenceScorer:
    WEIGHTS = {
        "exact_match": 1.0,
        "fuzzy_match": 0.85,
        "pattern_match": 0.70,
        "config_inference": 0.60,
        "annotation_match": 0.75,
        "naming_convention": 0.50,
        "context_match": 0.65,
        "cross_repo_evidence": 0.55,
    }
    
    THRESHOLDS = {
        ConfidenceLevel.HIGH: 0.80,
        ConfidenceLevel.MEDIUM: 0.60,
        ConfidenceLevel.LOW: 0.40,
        ConfidenceLevel.VERY_LOW: 0.0,
    }
    
    def __init__(
        self,
        weights: Optional[Dict[str, float]] = None,
        adjustments: Optional[Dict[str, float]] = None,
    ):
        self.weights = {**self.WEIGHTS, **(weights or {})}
        self.adjustments = adjustments or {}
        
    def calculate(
        self,
        factors: ConfidenceFactors,
        context: Optional[Dict[str, Any]] = None,
    ) -> float:
        context = context or {}
        total_weight = 0.0
        weighted_score = 0.0
        
        factor_dict = {
            "exact_match": factors.exact_match,
            "fuzzy_match": factors.fuzzy_match,
            "pattern_match": factors.pattern_match,
            "config_inference": factors.config_inference,
            "annotation_match": factors.annotation_match,
            "naming_convention": factors.naming_convention,
            "context_match": factors.context_match,
            "cross_repo_evidence": factors.cross_repo_evidence,
        }
        
        for factor_name, factor_value in factor_dict.items():
            if factor_value > 0:
                weight = self.weights.get(factor_name, 0.5)
                
                if context.get("is_config_source") and factor_name == "config_inference":
                    weight *= 1.3
                if context.get("has_annotations") and factor_name == "annotation_match":
                    weight *= 1.2
                    
                weighted_score += factor_value * weight
                total_weight += weight
        
        if total_weight == 0:
            return 0.0
        
        base_score = weighted_score / total_weight
        
        if adjustments := context.get("adjustments", {}):
            for adj_name, adj_value in adjustments.items():
                base_score += adj_value
        
        return min(1.0, max(0.0, round(base_score, 4)))
    
    def get_level(self, score: float) -> ConfidenceLevel:
        if score >= self.THRESHOLDS[ConfidenceLevel.HIGH]:
            return ConfidenceLevel.HIGH
        if score >= self.THRESHOLDS[ConfidenceLevel.MEDIUM]:
            return ConfidenceLevel.MEDIUM
        if score >= self.THRESHOLDS[ConfidenceLevel.LOW]:
            return ConfidenceLevel.LOW
        return ConfidenceLevel.VERY_LOW
    
    def score_call(
        self,
        call_info: Dict[str, Any],
        match_type: str = "pattern_match",
    ) -> float:
        factors = ConfidenceFactors()
        
        if match_type == "exact_match":
            factors.exact_match = 1.0
        elif match_type == "fuzzy_match":
            factors.fuzzy_match = 0.85
        elif match_type == "pattern_match":
            factors.pattern_match = 0.70
            
        if call_info.get("client_type") in ["requests", "axios", "RestTemplate", "FeignClient"]:
            factors.annotation_match = 0.75
            
        if call_info.get("has_url_variable"):
            factors.config_inference = 0.6
            
        context = {
            "is_config_source": call_info.get("source") == "config",
        }
        
        return self.calculate(factors, context)
    
    def score_define(
        self,
        define_info: Dict[str, Any],
    ) -> float:
        factors = ConfidenceFactors()
        
        annotations = define_info.get("annotations", [])
        
        if any(ann in ["@RequestMapping", "@GetMapping", "@PostMapping", "@RestController"] 
               for ann in annotations):
            factors.annotation_match = 1.0
        elif any(ann in ["@app.route", "@router.get", "@router.post", "@api_view"]
                 for ann in annotations):
            factors.annotation_match = 0.95
        elif any(ann in ["@Get", "@Post", "@Put", "@Delete"]
                 for ann in annotations):
            factors.annotation_match = 0.90
        
        if define_info.get("has_path_parameter"):
            factors.pattern_match = 0.70
            
        if define_info.get("has_request_body"):
            factors.context_match = 0.65
            
        return self.calculate(factors, {"has_annotations": bool(annotations)})
    
    def score_config(
        self,
        config_info: Dict[str, Any],
        is_api_key: bool = False,
        matches_pattern: bool = False,
    ) -> float:
        factors = ConfidenceFactors()
        
        if is_api_key and matches_pattern:
            factors.exact_match = 0.90
        elif is_api_key:
            factors.config_inference = 0.70
        elif matches_pattern:
            factors.pattern_match = 0.60
        else:
            factors.naming_convention = 0.40
            
        context = {
            "is_config_source": True,
            "adjustments": {},
        }
        
        if config_info.get("context") in ["gateway", "route", "service"]:
            context["adjustments"]["context_bonus"] = 0.10
            
        return self.calculate(factors, context)
    
    def score_cross_repo_match(
        self,
        path_similarity: float,
        method_match: float,
        service_match: float,
        context_score: float,
    ) -> float:
        score = (
            0.35 * path_similarity +
            0.25 * method_match +
            0.20 * service_match +
            0.20 * context_score
        )
        
        return min(1.0, max(0.0, round(score, 4)))
    
    def is_above_threshold(
        self,
        score: float,
        threshold: float = 0.75,
    ) -> bool:
        return score >= threshold
    
    def combine_scores(
        self,
        scores: List[float],
        weights: Optional[List[float]] = None,
    ) -> float:
        if not scores:
            return 0.0
            
        if weights is None:
            return sum(scores) / len(scores)
            
        if len(weights) != len(scores):
            raise ValueError("Scores and weights must have the same length")
            
        total_weight = sum(weights)
        weighted_sum = sum(s * w for s, w in zip(scores, weights))
        
        return weighted_sum / total_weight if total_weight > 0 else 0.0
