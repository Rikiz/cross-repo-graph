from enum import Enum
from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, field_validator
import hashlib


class EdgeType(str, Enum):
    CONTAINS = "CONTAINS"
    DECLARES = "DECLARES"
    CALLS_FUNCTION = "CALLS_FUNCTION"
    CALLS_API = "CALLS_API"
    ROUTES_TO = "ROUTES_TO"
    CONFIGURES_API = "CONFIGURES_API"
    MAPS_TO_SERVICE = "MAPS_TO_SERVICE"
    DEPENDS_ON_REPO = "DEPENDS_ON_REPO"


class BaseEdge(BaseModel):
    id: str = Field(..., description="Unique identifier for the edge")
    edge_type: EdgeType = Field(..., description="Type of the edge")
    source_id: str = Field(..., description="Source node ID")
    target_id: str = Field(..., description="Target node ID")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score")
    evidence: Optional[str] = Field(None, description="Evidence for this edge")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Creation timestamp")
    
    @field_validator('confidence')
    @classmethod
    def validate_confidence(cls, v: float) -> float:
        return round(v, 4)
    
    def to_neo4j_dict(self) -> Dict[str, Any]:
        data = self.model_dump()
        data['edge_type'] = self.edge_type.value
        data['created_at'] = self.created_at.isoformat()
        return data
    
    @staticmethod
    def generate_id(*args) -> str:
        combined = ";".join(str(arg) for arg in args)
        return hashlib.sha256(combined.encode()).hexdigest()[:16]


class ContainsEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.CONTAINS
    
    @classmethod
    def create(cls, source_id: str, target_id: str, **kwargs) -> "ContainsEdge":
        edge_id = cls.generate_id("contains", source_id, target_id)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            **kwargs
        )


class DeclaresEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.DECLARES
    annotations: list[str] = Field(default_factory=list, description="Annotations on the declaration")
    
    @classmethod
    def create(cls, source_id: str, target_id: str, **kwargs) -> "DeclaresEdge":
        edge_id = cls.generate_id("declares", source_id, target_id)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            **kwargs
        )


class CallsFunctionEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.CALLS_FUNCTION
    call_site: Optional[str] = Field(None, description="Location of the call")
    arguments: Optional[list[Any]] = Field(None, description="Call arguments")
    
    @classmethod
    def create(cls, source_id: str, target_id: str, **kwargs) -> "CallsFunctionEdge":
        edge_id = cls.generate_id("calls_function", source_id, target_id)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            **kwargs
        )


class CallsAPIEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.CALLS_API
    http_method: str = Field(..., description="HTTP method")
    url: str = Field(..., description="URL being called")
    call_context: Optional[str] = Field(None, description="Context of the API call")
    client_type: Optional[str] = Field(None, description="HTTP client type (requests, axios, etc.)")
    is_cross_repo: bool = Field(default=False, description="Is this a cross-repo call?")
    
    @classmethod
    def create(cls, source_id: str, target_id: str, http_method: str, url: str, **kwargs) -> "CallsAPIEdge":
        edge_id = cls.generate_id("calls_api", source_id, target_id, http_method, url)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            http_method=http_method,
            url=url,
            **kwargs
        )


class RoutesToEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.ROUTES_TO
    route_pattern: Optional[str] = Field(None, description="Route pattern")
    http_methods: list[str] = Field(default_factory=list, description="HTTP methods")
    
    @classmethod
    def create(cls, source_id: str, target_id: str, **kwargs) -> "RoutesToEdge":
        edge_id = cls.generate_id("routes_to", source_id, target_id)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            **kwargs
        )


class ConfiguresAPIEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.CONFIGURES_API
    config_key: str = Field(..., description="Configuration key")
    config_value: str = Field(..., description="Configuration value")
    match_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Match score")
    
    @classmethod
    def create(cls, source_id: str, target_id: str, config_key: str, config_value: str, **kwargs) -> "ConfiguresAPIEdge":
        edge_id = cls.generate_id("configures_api", source_id, target_id, config_key)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            config_key=config_key,
            config_value=config_value,
            **kwargs
        )


class MapsToServiceEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.MAPS_TO_SERVICE
    mapping_type: Optional[str] = Field(None, description="Type of mapping")
    match_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Match score")
    
    @classmethod
    def create(cls, source_id: str, target_id: str, **kwargs) -> "MapsToServiceEdge":
        edge_id = cls.generate_id("maps_to_service", source_id, target_id)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            **kwargs
        )


class DependsOnRepoEdge(BaseEdge):
    edge_type: EdgeType = EdgeType.DEPENDS_ON_REPO
    dependency_type: Optional[str] = Field(None, description="Type of dependency")
    
    @classmethod
    def create(cls, source_id: str, target_id: str, **kwargs) -> "DependsOnRepoEdge":
        edge_id = cls.generate_id("depends_on_repo", source_id, target_id)
        return cls(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            **kwargs
        )
