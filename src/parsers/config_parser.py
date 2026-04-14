import json
import re
from pathlib import Path
from typing import Optional, Dict, Any, List
import structlog

import yaml
try:
    from lxml import etree
    XML_AVAILABLE = True
except ImportError:
    XML_AVAILABLE = False

from parsers.base import BaseParser
from models.ir import (
    IntermediateRepresentation,
    ConfigInfo,
    SourceLocation,
)

logger = structlog.get_logger()


class ConfigParser(BaseParser):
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
        r'^/[\w/\-{}:.]+$',
        r'^https?://',
        r'^\$\{[\w.]+\}$',
        r'\{[\w-]+\}',
    ]
    
    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix in [".json", ".yaml", ".yml", ".xml", ".properties"]
    
    def get_language(self) -> str:
        return "config"
    
    def parse_file(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        if self.should_exclude(relative_path):
            return None
        
        suffix = file_path.suffix.lower()
        
        try:
            if suffix == ".json":
                return self._parse_json(file_path, repo_id, relative_path)
            elif suffix in [".yaml", ".yml"]:
                return self._parse_yaml(file_path, repo_id, relative_path)
            elif suffix == ".xml":
                return self._parse_xml(file_path, repo_id, relative_path)
            elif suffix == ".properties":
                return self._parse_properties(file_path, repo_id, relative_path)
        except Exception as e:
            self.logger.error(f"Failed to parse config file {file_path}: {e}")
            return None
        
        return None
    
    def _parse_json(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        try:
            content = file_path.read_text(encoding='utf-8')
            data = json.loads(content)
        except Exception as e:
            self.logger.warning(f"Invalid JSON in {file_path}: {e}")
            return None
        
        ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_id,
            repo_path=str(file_path.parent),
        )
        
        ir.files.append(self.get_file_info(file_path, relative_path))
        
        configs = self._extract_configs_recursive(
            data, [], file_path, relative_path, "json"
        )
        ir.configs.extend(configs)
        
        return ir
    
    def _parse_yaml(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        try:
            content = file_path.read_text(encoding='utf-8')
            data = yaml.safe_load(content)
        except Exception as e:
            self.logger.warning(f"Invalid YAML in {file_path}: {e}")
            return None
        
        ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_id,
            repo_path=str(file_path.parent),
        )
        
        ir.files.append(self.get_file_info(file_path, relative_path))
        
        configs = self._extract_configs_recursive(
            data, [], file_path, relative_path, "yaml"
        )
        ir.configs.extend(configs)
        
        return ir
    
    def _parse_xml(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        if not XML_AVAILABLE:
            return self._parse_xml_regex(file_path, repo_id, relative_path)
        
        try:
            content = file_path.read_text(encoding='utf-8')
            tree = etree.fromstring(content.encode('utf-8'))
        except Exception as e:
            self.logger.warning(f"Invalid XML in {file_path}: {e}")
            return None
        
        ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_id,
            repo_path=str(file_path.parent),
        )
        
        ir.files.append(self.get_file_info(file_path, relative_path))
        
        configs = self._extract_xml_configs(tree, file_path, relative_path)
        ir.configs.extend(configs)
        
        return ir
    
    def _parse_xml_regex(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        try:
            content = file_path.read_text(encoding='utf-8')
        except Exception as e:
            self.logger.error(f"Failed to read XML file {file_path}: {e}")
            return None
        
        ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_id,
            repo_path=str(file_path.parent),
        )
        
        ir.files.append(self.get_file_info(file_path, relative_path))
        
        tag_pattern = r'<(\w+)[^>]*>([^<]+)</\1>'
        for match in re.finditer(tag_pattern, content):
            tag_name = match.group(1)
            tag_value = match.group(2).strip()
            
            if self._is_api_related_key(tag_name, tag_value):
                line_num = content[:match.start()].count('\n') + 1
                
                ir.configs.append(ConfigInfo(
                    key=tag_name,
                    value=tag_value,
                    config_type="xml",
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        line_num,
                    ),
                    is_api_related=True,
                    context=self._determine_context_from_key(tag_name),
                    confidence=0.7,
                ))
        
        return ir
    
    def _parse_properties(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        try:
            content = file_path.read_text(encoding='utf-8')
        except Exception as e:
            self.logger.error(f"Failed to read properties file {file_path}: {e}")
            return None
        
        ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_id,
            repo_path=str(file_path.parent),
        )
        
        ir.files.append(self.get_file_info(file_path, relative_path))
        
        for line in content.split('\n'):
            line = line.strip()
            if not line or line.startswith('#') or line.startswith('!'):
                continue
            
            if '=' in line:
                key, value = line.split('=', 1)
            elif ':' in line:
                key, value = line.split(':', 1)
            else:
                continue
            
            key = key.strip()
            value = value.strip()
            
            if self._is_api_related_key(key, value):
                line_num = content[:content.index(line)].count('\n') + 1
                
                ir.configs.append(ConfigInfo(
                    key=key,
                    value=value,
                    config_type="properties",
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        line_num,
                    ),
                    is_api_related=True,
                    context=self._determine_context_from_key(key),
                    confidence=0.7,
                ))
        
        return ir
    
    def _extract_configs_recursive(
        self,
        data: Any,
        path: List[str],
        file_path: Path,
        relative_path: str,
        config_type: str,
    ) -> List[ConfigInfo]:
        configs = []
        
        if isinstance(data, dict):
            for key, value in data.items():
                current_path = path + [key]
                full_key = ".".join(current_path)
                
                if isinstance(value, (str, int, float, bool)):
                    if self._is_api_related_key(key, value):
                        configs.append(ConfigInfo(
                            key=full_key,
                            value=str(value),
                            config_type=config_type,
                            location=self.create_source_location(
                                str(file_path),
                                relative_path,
                                1,
                            ),
                            is_api_related=True,
                            context=self._determine_context(current_path),
                            confidence=self._calculate_config_confidence(key, str(value)),
                        ))
                elif isinstance(value, (dict, list)):
                    configs.extend(
                        self._extract_configs_recursive(
                            value, current_path, file_path, relative_path, config_type
                        )
                    )
        
        elif isinstance(data, list):
            for idx, item in enumerate(data):
                current_path = path + [str(idx)]
                if isinstance(item, (dict, list)):
                    configs.extend(
                        self._extract_configs_recursive(
                            item, current_path, file_path, relative_path, config_type
                        )
                    )
        
        return configs
    
    def _extract_xml_configs(
        self,
        element,
        file_path: Path,
        relative_path: str,
        path: List[str] = None,
    ) -> List[ConfigInfo]:
        if path is None:
            path = []
        
        configs = []
        tag = element.tag.split('}')[-1] if '}' in element.tag else element.tag
        current_path = path + [tag]
        
        if element.text and element.text.strip():
            value = element.text.strip()
            if self._is_api_related_key(tag, value):
                configs.append(ConfigInfo(
                    key=".".join(current_path),
                    value=value,
                    config_type="xml",
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        element.sourceline or 1,
                    ),
                    is_api_related=True,
                    context=self._determine_context_from_key(tag),
                    confidence=self._calculate_config_confidence(tag, value),
                ))
        
        for attr_name, attr_value in element.attrib.items():
            if self._is_api_related_key(attr_name, attr_value):
                configs.append(ConfigInfo(
                    key=f"{'.'.join(current_path)}@{attr_name}",
                    value=attr_value,
                    config_type="xml",
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        element.sourceline or 1,
                    ),
                    is_api_related=True,
                    context=self._determine_context_from_key(attr_name),
                    confidence=self._calculate_config_confidence(attr_name, attr_value),
                ))
        
        for child in element:
            configs.extend(self._extract_xml_configs(child, file_path, relative_path, current_path))
        
        return configs
    
    def _is_api_related_key(self, key: str, value: Any) -> bool:
        key_lower = key.lower()
        
        for forbidden in self.FORBIDDEN_KEYS:
            if forbidden in key_lower:
                return False
        
        is_api_key = False
        for api_key in self.API_KEYS_JSON | self.API_KEYS_YAML | self.GATEWAY_KEYS:
            if api_key.lower() in key_lower:
                is_api_key = True
                break
        
        matches_pattern = False
        value_str = str(value)
        for pattern in self.API_PATTERNS:
            if re.search(pattern, value_str):
                matches_pattern = True
                break
        
        return is_api_key or matches_pattern
    
    def _determine_context(self, path: List[str]) -> Optional[str]:
        path_lower = [p.lower() for p in path]
        
        if "gateway" in path_lower or any(gk in path_lower for gk in ["x-backend-gateway", "x-forward-url"]):
            return "gateway"
        if "route" in path_lower or "routes" in path_lower:
            return "route"
        if "service" in path_lower:
            return "service"
        if "proxy" in path_lower or "upstream" in path_lower:
            return "proxy"
        
        return None
    
    def _determine_context_from_key(self, key: str) -> Optional[str]:
        key_lower = key.lower()
        
        if "gateway" in key_lower:
            return "gateway"
        if "route" in key_lower:
            return "route"
        if "service" in key_lower:
            return "service"
        if "proxy" in key_lower or "upstream" in key_lower:
            return "proxy"
        
        return None
    
    def _calculate_config_confidence(self, key: str, value: str) -> float:
        confidence = 0.6
        
        key_lower = key.lower()
        
        if any(gk in key_lower for gk in self.GATEWAY_KEYS):
            confidence += 0.15
        
        if value.startswith("http://") or value.startswith("https://"):
            confidence += 0.2
        elif value.startswith("/"):
            confidence += 0.15
        
        if re.search(r'\$\{[\w.]+\}', value):
            confidence -= 0.1
        
        return min(1.0, confidence)
    
    def get_api_candidates(self, configs: List[ConfigInfo]) -> List[Dict[str, Any]]:
        candidates = []
        
        for config in configs:
            if config.is_api_related:
                value = str(config.value)
                
                if value.startswith('/') and not re.match(r'^/[^/\s]+$', value) or '/' in value[1:]:
                    candidates.append({
                        "key": config.key,
                        "value": value,
                        "context": config.context,
                        "confidence": config.confidence,
                        "location": config.location,
                    })
                elif value.startswith('http'):
                    candidates.append({
                        "key": config.key,
                        "value": value,
                        "context": config.context,
                        "confidence": config.confidence,
                        "location": config.location,
                    })
        
        return candidates
