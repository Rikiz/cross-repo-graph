from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from pathlib import Path
import structlog

from models.ir import (
    IntermediateRepresentation,
    FileInfo,
    CallInfo,
    DefineInfo,
    ConfigInfo,
    ImportInfo,
    ClassInfo,
    FunctionInfo,
    SourceLocation,
)

logger = structlog.get_logger()


class BaseParser(ABC):
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.logger = logger.bind(parser=self.__class__.__name__)
        
    @abstractmethod
    def can_parse(self, file_path: Path) -> bool:
        pass
    
    @abstractmethod
    def parse_file(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        pass
    
    def get_file_info(self, file_path: Path, relative_path: str) -> FileInfo:
        try:
            content = file_path.read_text(encoding='utf-8')
            lines = content.split('\n')
        except Exception as e:
            self.logger.warning(f"Failed to read file: {file_path}", error=str(e))
            lines = []
            
        return FileInfo(
            file_path=str(file_path),
            relative_path=relative_path,
            language=self.get_language(),
            size=file_path.stat().st_size if file_path.exists() else 0,
            line_count=len(lines),
            checksum=self._compute_checksum(file_path) if file_path.exists() else None,
        )
    
    @abstractmethod
    def get_language(self) -> str:
        pass
    
    @staticmethod
    def _compute_checksum(file_path: Path) -> Optional[str]:
        import hashlib
        try:
            content = file_path.read_bytes()
            return hashlib.sha256(content).hexdigest()[:16]
        except Exception:
            return None
    
    def should_exclude(self, relative_path: str) -> bool:
        exclude_patterns = self.config.get("exclude_patterns", [])
        for pattern in exclude_patterns:
            if pattern.replace("**/", "") in relative_path:
                return True
        return False
    
    def create_source_location(
        self,
        file_path: str,
        relative_path: str,
        line_start: int,
        line_end: Optional[int] = None,
        column_start: Optional[int] = None,
        column_end: Optional[int] = None,
    ) -> SourceLocation:
        return SourceLocation(
            file_path=file_path,
            relative_path=relative_path,
            line_start=line_start,
            line_end=line_end,
            column_start=column_start,
            column_end=column_end,
        )
    
    def normalize_path(self, path: str) -> str:
        import re
        normalized = re.sub(r'/+', '/', path)
        
        normalized = re.sub(r'/\d+(?=/|$)', '/{id}', normalized)
        normalized = re.sub(r'/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?=/|$)', '/{uuid}', normalized, flags=re.IGNORECASE)
        normalized = re.sub(r'/[a-zA-Z0-9_\-\.]+@[a-zA-Z0-9_\-\.]+\.[a-zA-Z]{2,}(?=/|$)', '/{email}', normalized)
        
        return normalized
