from enum import Enum
from typing import Optional, Dict, Any, List
from datetime import datetime
from pydantic import BaseModel, Field, field_validator
import hashlib


class NodeType(str, Enum):
    REPO = "Repo"
    FILE = "File"
    API = "API"
    FUNCTION = "Function"
    CLASS = "Class"
    CONFIG = "Config"
    SERVICE = "Service"
    EXTERNAL_URL = "ExternalURL"


class BaseNode(BaseModel):
    id: str = Field(..., description="Unique identifier for the node")
    node_type: NodeType = Field(..., description="Type of the node")
    name: str = Field(..., description="Name of the node")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Creation timestamp")
    updated_at: datetime = Field(default_factory=datetime.utcnow, description="Last update timestamp")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score")
    source: Optional[str] = Field(None, description="Source of this node (repo path)")
    
    @field_validator('confidence')
    @classmethod
    def validate_confidence(cls, v: float) -> float:
        return round(v, 4)
    
    def to_neo4j_dict(self) -> Dict[str, Any]:
        data = self.model_dump()
        data['node_type'] = self.node_type.value
        data['created_at'] = self.created_at.isoformat()
        data['updated_at'] = self.updated_at.isoformat()
        return data
    
    @staticmethod
    def generate_id(*args) -> str:
        combined = ";".join(str(arg) for arg in args)
        return hashlib.sha256(combined.encode()).hexdigest()[:16]


class RepoNode(BaseNode):
    node_type: NodeType = NodeType.REPO
    path: str = Field(..., description="Local path to the repository")
    remote_url: Optional[str] = Field(None, description="Remote git URL")
    branch: Optional[str] = Field(None, description="Current branch")
    commit_hash: Optional[str] = Field(None, description="Current commit hash")
    languages: List[str] = Field(default_factory=list, description="Programming languages used")
    file_count: int = Field(default=0, description="Number of files in repo")
    
    @classmethod
    def create(cls, path: str, **kwargs) -> "RepoNode":
        name = kwargs.get('name', path.split('/')[-1])
        node_id = cls.generate_id("repo", path)
        return cls(
            id=node_id,
            name=name,
            path=path,
            **{k: v for k, v in kwargs.items() if k != 'name'}
        )


class FileNode(BaseNode):
    node_type: NodeType = NodeType.FILE
    path: str = Field(..., description="Full path to the file")
    relative_path: str = Field(..., description="Path relative to repo root")
    language: Optional[str] = Field(None, description="Programming language")
    size: int = Field(default=0, description="File size in bytes")
    line_count: int = Field(default=0, description="Number of lines")
    repo_id: str = Field(..., description="ID of the parent repo node")
    checksum: Optional[str] = Field(None, description="File checksum")
    
    @classmethod
    def create(cls, repo_id: str, path: str, relative_path: str, **kwargs) -> "FileNode":
        name = kwargs.get('name', path.split('/')[-1])
        node_id = cls.generate_id("file", repo_id, relative_path)
        return cls(
            id=node_id,
            name=name,
            path=path,
            relative_path=relative_path,
            repo_id=repo_id,
            **{k: v for k, v in kwargs.items() if k != 'name'}
        )


class APINode(BaseNode):
    node_type: NodeType = NodeType.API
    method: str = Field(..., description="HTTP method (GET, POST, etc.)")
    path: str = Field(..., description="API path")
    normalized_path: Optional[str] = Field(None, description="Normalized path with parameters")
    full_url: Optional[str] = Field(None, description="Full URL if available")
    service: Optional[str] = Field(None, description="Service name")
    file_id: str = Field(..., description="ID of the file containing this API")
    repo_id: str = Field(..., description="ID of the parent repo node")
    parameters: List[Dict[str, Any]] = Field(default_factory=list, description="API parameters")
    request_body: Optional[Dict[str, Any]] = Field(None, description="Request body schema")
    response_schema: Optional[Dict[str, Any]] = Field(None, description="Response schema")
    is_external: bool = Field(default=False, description="Is this an external API?")
    
    @classmethod
    def create(cls, file_id: str, repo_id: str, method: str, path: str, **kwargs) -> "APINode":
        normalized = kwargs.get('normalized_path', path)
        name = f"{method} {normalized}"
        node_id = cls.generate_id("api", file_id, method, normalized)
        return cls(
            id=node_id,
            name=name,
            method=method.upper(),
            path=path,
            normalized_path=normalized,
            file_id=file_id,
            repo_id=repo_id,
            **{k: v for k, v in kwargs.items() if k not in ['name', 'normalized_path']}
        )


class FunctionNode(BaseNode):
    node_type: NodeType = NodeType.FUNCTION
    full_name: str = Field(..., description="Fully qualified function name")
    signature: Optional[str] = Field(None, description="Function signature")
    class_name: Optional[str] = Field(None, description="Class name if method")
    file_id: str = Field(..., description="ID of the file containing this function")
    repo_id: str = Field(..., description="ID of the parent repo node")
    line_start: int = Field(..., description="Start line number")
    line_end: Optional[int] = Field(None, description="End line number")
    is_async: bool = Field(default=False, description="Is this an async function?")
    is_private: bool = Field(default=False, description="Is this a private function?")
    decorators: List[str] = Field(default_factory=list, description="Decorator names")
    
    @classmethod
    def create(cls, file_id: str, repo_id: str, full_name: str, **kwargs) -> "FunctionNode":
        name = full_name.split('.')[-1] if '.' in full_name else full_name
        node_id = cls.generate_id("function", file_id, full_name)
        return cls(
            id=node_id,
            name=name,
            full_name=full_name,
            file_id=file_id,
            repo_id=repo_id,
            **{k: v for k, v in kwargs.items() if k != 'name'}
        )


class ClassNode(BaseNode):
    node_type: NodeType = NodeType.CLASS
    full_name: str = Field(..., description="Fully qualified class name")
    file_id: str = Field(..., description="ID of the file containing this class")
    repo_id: str = Field(..., description="ID of the parent repo node")
    line_start: int = Field(..., description="Start line number")
    line_end: Optional[int] = Field(None, description="End line number")
    is_interface: bool = Field(default=False, description="Is this an interface?")
    is_abstract: bool = Field(default=False, description="Is this an abstract class?")
    parent_classes: List[str] = Field(default_factory=list, description="Parent class names")
    annotations: List[str] = Field(default_factory=list, description="Class annotations")
    
    @classmethod
    def create(cls, file_id: str, repo_id: str, full_name: str, **kwargs) -> "ClassNode":
        name = full_name.split('.')[-1] if '.' in full_name else full_name
        node_id = cls.generate_id("class", file_id, full_name)
        return cls(
            id=node_id,
            name=name,
            full_name=full_name,
            file_id=file_id,
            repo_id=repo_id,
            **{k: v for k, v in kwargs.items() if k != 'name'}
        )


class ConfigNode(BaseNode):
    node_type: NodeType = NodeType.CONFIG
    config_type: str = Field(..., description="Type of config (json, yaml, xml, properties)")
    key: str = Field(..., description="Configuration key")
    value: Any = Field(..., description="Configuration value")
    value_type: str = Field(..., description="Type of the value (string, number, boolean, etc.)")
    file_id: str = Field(..., description="ID of the file containing this config")
    repo_id: str = Field(..., description="ID of the parent repo node")
    is_api_related: bool = Field(default=False, description="Is this config API-related?")
    api_candidates: List[str] = Field(default_factory=list, description="Candidate API paths")
    context: Optional[str] = Field(None, description="Config context (service, route, gateway)")
    line_number: Optional[int] = Field(None, description="Line number in config file")
    
    @classmethod
    def create(cls, file_id: str, repo_id: str, key: str, value: Any, **kwargs) -> "ConfigNode":
        value_type = type(value).__name__
        name = f"{key} = {str(value)[:50]}"
        node_id = cls.generate_id("config", file_id, key, str(value)[:100])
        return cls(
            id=node_id,
            name=name,
            key=key,
            value=value,
            value_type=value_type,
            file_id=file_id,
            repo_id=repo_id,
            **{k: v for k, v in kwargs.items() if k != 'name'}
        )


class ServiceNode(BaseNode):
    node_type: NodeType = NodeType.SERVICE
    service_name: str = Field(..., description="Service name")
    service_type: Optional[str] = Field(None, description="Service type (microservice, gateway, etc.)")
    base_url: Optional[str] = Field(None, description="Base URL for the service")
    repo_id: str = Field(..., description="ID of the parent repo node")
    aliases: List[str] = Field(default_factory=list, description="Service name aliases")
    ports: List[int] = Field(default_factory=list, description="Service ports")
    health_check: Optional[str] = Field(None, description="Health check endpoint")
    api_count: int = Field(default=0, description="Number of APIs")
    
    @classmethod
    def create(cls, repo_id: str, service_name: str, **kwargs) -> "ServiceNode":
        node_id = cls.generate_id("service", repo_id, service_name)
        return cls(
            id=node_id,
            name=service_name,
            service_name=service_name,
            repo_id=repo_id,
            **{k: v for k, v in kwargs.items() if k != 'name'}
        )


class ExternalURLNode(BaseNode):
    node_type: NodeType = NodeType.EXTERNAL_URL
    url: str = Field(..., description="Full external URL")
    domain: str = Field(..., description="Domain name")
    path: Optional[str] = Field(None, description="URL path")
    protocol: str = Field(default="https", description="Protocol (http, https)")
    is_api: bool = Field(default=False, description="Is this an API endpoint?")
    api_method: Optional[str] = Field(None, description="HTTP method if API")
    source_file_id: str = Field(..., description="ID of the file containing this URL")
    source_repo_id: str = Field(..., description="ID of the parent repo node")
    
    @classmethod
    def create(cls, file_id: str, repo_id: str, url: str, **kwargs) -> "ExternalURLNode":
        from urllib.parse import urlparse
        parsed = urlparse(url)
        domain = parsed.netloc
        path = parsed.path
        protocol = parsed.scheme
        name = url[:100]
        node_id = cls.generate_id("external_url", file_id, url)
        return cls(
            id=node_id,
            name=name,
            url=url,
            domain=domain,
            path=path,
            protocol=protocol,
            source_file_id=file_id,
            source_repo_id=repo_id,
            **{k: v for k, v in kwargs.items() if k != 'name'}
        )
