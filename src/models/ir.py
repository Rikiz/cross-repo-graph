from typing import Optional, Dict, Any, List
from datetime import datetime
from pydantic import BaseModel, Field
from enum import Enum


class SourceLocation(BaseModel):
    file_path: str = Field(..., description="Absolute file path")
    relative_path: str = Field(..., description="Path relative to repo root")
    line_start: int = Field(..., description="Start line number")
    line_end: Optional[int] = Field(None, description="End line number")
    column_start: Optional[int] = Field(None, description="Start column")
    column_end: Optional[int] = Field(None, description="End column")
    
    def __str__(self) -> str:
        return f"{self.file_path}:{self.line_start}"


class CallInfo(BaseModel):
    caller_function: Optional[str] = Field(None, description="Function making the call")
    caller_class: Optional[str] = Field(None, description="Class making the call")
    callee_url: str = Field(..., description="URL being called")
    http_method: str = Field(default="GET", description="HTTP method")
    client_type: str = Field(..., description="HTTP client type")
    location: SourceLocation = Field(..., description="Source location")
    arguments: Optional[List[Any]] = Field(None, description="Call arguments")
    confidence: float = Field(default=1.0, description="Confidence score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")


class DefineInfo(BaseModel):
    function_name: str = Field(..., description="Function name")
    class_name: Optional[str] = Field(None, description="Class name if method")
    http_method: str = Field(..., description="HTTP method")
    api_path: str = Field(..., description="API path")
    annotations: List[str] = Field(default_factory=list, description="Annotations")
    parameters: List[Dict[str, Any]] = Field(default_factory=list, description="Parameters")
    location: SourceLocation = Field(..., description="Source location")
    confidence: float = Field(default=1.0, description="Confidence score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")


class ConfigInfo(BaseModel):
    key: str = Field(..., description="Configuration key")
    value: Any = Field(..., description="Configuration value")
    config_type: str = Field(..., description="Type of config file")
    location: SourceLocation = Field(..., description="Source location")
    is_api_related: bool = Field(default=False, description="Is this API-related?")
    context: Optional[str] = Field(None, description="Config context")
    confidence: float = Field(default=1.0, description="Confidence score")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")


class ImportInfo(BaseModel):
    module_name: str = Field(..., description="Module being imported")
    imported_names: List[str] = Field(default_factory=list, description="Names imported")
    alias: Optional[str] = Field(None, description="Import alias")
    location: SourceLocation = Field(..., description="Source location")
    is_relative: bool = Field(default=False, description="Is this a relative import?")


class ClassInfo(BaseModel):
    name: str = Field(..., description="Class name")
    full_name: str = Field(..., description="Fully qualified name")
    parent_classes: List[str] = Field(default_factory=list, description="Parent classes")
    annotations: List[str] = Field(default_factory=list, description="Annotations")
    location: SourceLocation = Field(..., description="Source location")
    methods: List[str] = Field(default_factory=list, description="Method names")
    fields: List[str] = Field(default_factory=list, description="Field names")


class FunctionInfo(BaseModel):
    name: str = Field(..., description="Function name")
    full_name: str = Field(..., description="Fully qualified name")
    class_name: Optional[str] = Field(None, description="Class name if method")
    signature: Optional[str] = Field(None, description="Function signature")
    parameters: List[Dict[str, Any]] = Field(default_factory=list, description="Parameters")
    return_type: Optional[str] = Field(None, description="Return type")
    decorators: List[str] = Field(default_factory=list, description="Decorators")
    location: SourceLocation = Field(..., description="Source location")
    is_async: bool = Field(default=False, description="Is async?")
    is_private: bool = Field(default=False, description="Is private?")


class IRNode(BaseModel):
    node_id: str = Field(..., description="Unique identifier")
    node_type: str = Field(..., description="Type of node")
    repo_id: str = Field(..., description="Repository ID")
    file_id: str = Field(..., description="File ID")
    name: str = Field(..., description="Node name")
    data: Dict[str, Any] = Field(default_factory=dict, description="Node data")
    location: Optional[SourceLocation] = Field(None, description="Source location")
    confidence: float = Field(default=1.0, description="Confidence score")
    created_at: datetime = Field(default_factory=datetime.utcnow)


class IREdge(BaseModel):
    edge_id: str = Field(..., description="Unique identifier")
    edge_type: str = Field(..., description="Type of edge")
    source_id: str = Field(..., description="Source node ID")
    target_id: str = Field(..., description="Target node ID")
    data: Dict[str, Any] = Field(default_factory=dict, description="Edge data")
    confidence: float = Field(default=1.0, description="Confidence score")
    created_at: datetime = Field(default_factory=datetime.utcnow)


class FileInfo(BaseModel):
    file_path: str = Field(..., description="Absolute file path")
    relative_path: str = Field(..., description="Relative path")
    language: Optional[str] = Field(None, description="Programming language")
    size: int = Field(default=0, description="File size in bytes")
    line_count: int = Field(default=0, description="Number of lines")
    checksum: Optional[str] = Field(None, description="File checksum")


class IntermediateRepresentation(BaseModel):
    repo_id: str = Field(..., description="Repository ID")
    repo_name: str = Field(..., description="Repository name")
    repo_path: str = Field(..., description="Repository path")
    files: List[FileInfo] = Field(default_factory=list, description="Files")
    imports: List[ImportInfo] = Field(default_factory=list, description="Imports")
    classes: List[ClassInfo] = Field(default_factory=list, description="Classes")
    functions: List[FunctionInfo] = Field(default_factory=list, description="Functions")
    calls: List[CallInfo] = Field(default_factory=list, description="API calls")
    defines: List[DefineInfo] = Field(default_factory=list, description="API definitions")
    configs: List[ConfigInfo] = Field(default_factory=list, description="Configurations")
    services: List[Dict[str, Any]] = Field(default_factory=list, description="Services")
    cross_repo_matches: List[Dict[str, Any]] = Field(default_factory=list, description="Cross-repo matches")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional metadata")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    def get_stats(self) -> Dict[str, int]:
        return {
            "files": len(self.files),
            "imports": len(self.imports),
            "classes": len(self.classes),
            "functions": len(self.functions),
            "calls": len(self.calls),
            "defines": len(self.defines),
            "configs": len(self.configs),
            "services": len(self.services),
        }
