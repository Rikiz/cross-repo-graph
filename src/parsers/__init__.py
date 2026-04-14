from typing import List, Dict, Any, Optional, Type
from pathlib import Path
import structlog

from parsers.base import BaseParser
from parsers.python_parser import PythonParser
from parsers.java_parser import JavaParser
from parsers.typescript_parser import TypeScriptParser
from parsers.config_parser import ConfigParser
from models.ir import IntermediateRepresentation

logger = structlog.get_logger()


class ParserManager:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.parsers: List[BaseParser] = []
        self._initialize_parsers()
    
    def _initialize_parsers(self):
        parser_configs = self.config.get("parsers", {})
        
        if parser_configs.get("python", {}).get("enabled", True):
            self.parsers.append(PythonParser(parser_configs.get("python", {})))
        
        if parser_configs.get("java", {}).get("enabled", True):
            self.parsers.append(JavaParser(parser_configs.get("java", {})))
        
        if parser_configs.get("typescript", {}).get("enabled", True):
            self.parsers.append(TypeScriptParser(parser_configs.get("typescript", {})))
        
        if parser_configs.get("config", {}).get("enabled", True):
            self.parsers.append(ConfigParser(parser_configs.get("config", {})))
    
    def get_parser(self, file_path: Path) -> Optional[BaseParser]:
        for parser in self.parsers:
            if parser.can_parse(file_path):
                return parser
        return None
    
    def parse_file(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        parser = self.get_parser(file_path)
        
        if not parser:
            logger.debug(f"No parser available for {file_path}")
            return None
        
        try:
            return parser.parse_file(file_path, repo_id, relative_path)
        except Exception as e:
            logger.error(f"Failed to parse {file_path}: {e}", exc_info=True)
            return None
    
    def get_supported_extensions(self) -> List[str]:
        extensions = {
            ".py",
            ".java",
            ".ts", ".tsx",
            ".json", ".yaml", ".yml", ".xml", ".properties",
        }
        return list(extensions)
    
    def should_parse(self, file_path: Path) -> bool:
        return self.get_parser(file_path) is not None


__all__ = [
    "BaseParser",
    "PythonParser",
    "JavaParser",
    "TypeScriptParser",
    "ConfigParser",
    "ParserManager",
]
