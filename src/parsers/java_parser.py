import re
from pathlib import Path
from typing import Optional, Dict, Any, List
import structlog

try:
    import tree_sitter_java as tsjava
    from tree_sitter import Language, Parser
    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False

from parsers.base import BaseParser
from models.ir import (
    IntermediateRepresentation,
    CallInfo,
    DefineInfo,
    ImportInfo,
    ClassInfo,
    FunctionInfo,
    SourceLocation,
)

logger = structlog.get_logger()


class JavaParser(BaseParser):
    HTTP_CLIENTS = {
        "RestTemplate": {
            "methods": ["getForObject", "postForObject", "put", "delete", "exchange", "execute"],
            "method_map": {
                "getForObject": "GET",
                "postForObject": "POST",
                "put": "PUT",
                "delete": "DELETE",
                "exchange": None,
            },
        },
        "WebClient": {
            "methods": ["get", "post", "put", "delete", "patch", "method"],
            "method_map": {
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
        "HttpClient": {
            "methods": ["execute", "send"],
            "method_map": {},
        },
        "OkHttpClient": {
            "methods": ["newCall", "execute"],
            "method_map": {},
        },
    }
    
    SPRING_ANNOTATIONS = [
        "RequestMapping",
        "GetMapping",
        "PostMapping",
        "PutMapping",
        "DeleteMapping",
        "PatchMapping",
        "RestController",
        "Controller",
    ]
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.parser = None
        if TREE_SITTER_AVAILABLE:
            try:
                self.language = Language(tsjava.language())
                self.parser = Parser(self.language)
            except Exception as e:
                self.logger.error(f"Failed to initialize tree-sitter Java parser: {e}")
    
    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix == ".java"
    
    def get_language(self) -> str:
        return "java"
    
    def parse_file(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        if self.should_exclude(relative_path):
            return None
        
        if not self.parser:
            return self._parse_with_regex(file_path, repo_id, relative_path)
        
        try:
            content = file_path.read_text(encoding='utf-8')
            tree = self.parser.parse(bytes(content, "utf8"))
            
            ir = IntermediateRepresentation(
                repo_id=repo_id,
                repo_name=repo_id,
                repo_path=str(file_path.parent),
            )
            
            ir.files.append(self.get_file_info(file_path, relative_path))
            
            imports = self._extract_imports(tree, file_path, relative_path, content)
            ir.imports.extend(imports)
            
            classes = self._extract_classes(tree, file_path, relative_path, content)
            ir.classes.extend(classes)
            
            calls = self._extract_api_calls(tree, file_path, relative_path, content)
            ir.calls.extend(calls)
            
            defines = self._extract_api_definitions(tree, file_path, relative_path, content)
            ir.defines.extend(defines)
            
            return ir
            
        except Exception as e:
            self.logger.error(f"Failed to parse {file_path}: {e}")
            return None
    
    def _parse_with_regex(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        try:
            content = file_path.read_text(encoding='utf-8')
        except Exception as e:
            self.logger.error(f"Failed to read file {file_path}: {e}")
            return None
        
        ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_id,
            repo_path=str(file_path.parent),
        )
        
        ir.files.append(self.get_file_info(file_path, relative_path))
        
        import_pattern = r'import\s+(?:static\s+)?([a-zA-Z_][\w\.]*);'
        for match in re.finditer(import_pattern, content):
            ir.imports.append(ImportInfo(
                module_name=match.group(1),
                imported_names=[match.group(1).split('.')[-1]],
                location=self.create_source_location(
                    str(file_path),
                    relative_path,
                    content[:match.start()].count('\n') + 1,
                ),
                is_relative=False,
            ))
        
        class_pattern = r'(?:@[\w]+\s+)*(?:public|private|protected)?\s*(?:abstract\s+)?class\s+(\w+)'
        for match in re.finditer(class_pattern, content):
            ir.classes.append(ClassInfo(
                name=match.group(1),
                full_name=match.group(1),
                location=self.create_source_location(
                    str(file_path),
                    relative_path,
                    content[:match.start()].count('\n') + 1,
                ),
            ))
        
        calls = self._extract_api_calls_regex(content, file_path, relative_path)
        ir.calls.extend(calls)
        
        defines = self._extract_api_definitions_regex(content, file_path, relative_path)
        ir.defines.extend(defines)
        
        return ir
    
    def _extract_imports(self, tree, file_path: Path, relative_path: str, content: str) -> List[ImportInfo]:
        imports = []
        
        def traverse(node, depth=0):
            if node.type == "import_declaration":
                import_text = content[node.start_byte:node.end_byte]
                match = re.search(r'import\s+(?:static\s+)?([a-zA-Z_][\w\.]*);', import_text)
                if match:
                    module_name = match.group(1)
                    imports.append(ImportInfo(
                        module_name=module_name,
                        imported_names=[module_name.split('.')[-1]],
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.start_point[0] + 1,
                            node.end_point[0] + 1,
                        ),
                        is_relative=False,
                    ))
            
            for child in node.children:
                traverse(child, depth + 1)
        
        traverse(tree.root_node)
        return imports
    
    def _extract_classes(self, tree, file_path: Path, relative_path: str, content: str) -> List[ClassInfo]:
        classes = []
        
        def traverse(node):
            if node.type == "class_declaration":
                class_name = None
                parent_classes = []
                annotations = []
                
                for child in node.children:
                    if child.type == "identifier":
                        class_name = content[child.start_byte:child.end_byte]
                    elif child.type == "superclass":
                        for sc in child.children:
                            if sc.type == "type_identifier":
                                parent_classes.append(content[sc.start_byte:sc.end_byte])
                    elif child.type == "interfaces":
                        for ic in child.children:
                            if ic.type == "type_list":
                                for tic in ic.children:
                                    if tic.type == "type_identifier":
                                        parent_classes.append(content[tic.start_byte:tic.end_byte])
                
                for sibling in node.parent.children if node.parent else []:
                    if sibling == node:
                        break
                    if sibling.type == "marker_annotation":
                        ann_name = content[sibling.start_byte:sibling.end_byte].replace("@", "")
                        annotations.append(ann_name)
                
                if class_name:
                    classes.append(ClassInfo(
                        name=class_name,
                        full_name=class_name,
                        parent_classes=parent_classes,
                        annotations=annotations,
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.start_point[0] + 1,
                            node.end_point[0] + 1,
                        ),
                    ))
            
            for child in node.children:
                traverse(child)
        
        traverse(tree.root_node)
        return classes
    
    def _extract_api_calls(self, tree, file_path: Path, relative_path: str, content: str) -> List[CallInfo]:
        calls = []
        
        def traverse(node):
            if node.type == "method_invocation":
                call_text = content[node.start_byte:node.end_byte]
                
                call_info = self._analyze_http_call_ast(node, content, file_path, relative_path)
                if call_info:
                    calls.append(call_info)
            
            for child in node.children:
                traverse(child)
        
        traverse(tree.root_node)
        return calls
    
    def _analyze_http_call_ast(self, node, content: str, file_path: Path, relative_path: str) -> Optional[CallInfo]:
        call_text = content[node.start_byte:node.end_byte]
        
        for client_name, client_info in self.HTTP_CLIENTS.items():
            if client_name in call_text:
                if client_name == "FeignClient":
                    continue
                
                method_map = client_info.get("method_map", {})
                
                http_method = None
                for method, mapped in method_map.items():
                    if f".{method}(" in call_text:
                        http_method = mapped
                        break
                
                if http_method is None:
                    http_method = self._extract_method_from_call(call_text)
                
                url = self._extract_url_from_java_call(call_text)
                
                if url or http_method:
                    return CallInfo(
                        callee_url=url or "{unknown}",
                        http_method=http_method or "GET",
                        client_type=client_name,
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.start_point[0] + 1,
                        ),
                        confidence=0.75,
                    )
        
        return None
    
    def _extract_api_calls_regex(self, content: str, file_path: Path, relative_path: str) -> List[CallInfo]:
        calls = []
        
        restTemplate_pattern = r'(?:restTemplate|RestTemplate)\s*\.\s*(\w+)\s*\(\s*["\']([^"\']+)["\']'
        for match in re.finditer(restTemplate_pattern, content):
            method_name = match.group(1)
            url = match.group(2)
            
            method_map = {
                "getForObject": "GET",
                "getForEntity": "GET",
                "postForObject": "POST",
                "postForEntity": "POST",
                "put": "PUT",
                "delete": "DELETE",
            }
            
            http_method = method_map.get(method_name, "GET")
            
            calls.append(CallInfo(
                callee_url=url,
                http_method=http_method,
                client_type="RestTemplate",
                location=self.create_source_location(
                    str(file_path),
                    relative_path,
                    content[:match.start()].count('\n') + 1,
                ),
                confidence=0.8,
            ))
        
        webclient_pattern = r'WebClient\s*\.\s*(?:create\s*\([^)]*\)\s*)?\.\s*(\w+)\s*\(\s*["\']([^"\']+)["\']'
        for match in re.finditer(webclient_pattern, content):
            method_name = match.group(1)
            url = match.group(2)
            
            http_method = method_name.upper() if method_name.lower() in ['get', 'post', 'put', 'delete', 'patch'] else 'GET'
            
            calls.append(CallInfo(
                callee_url=url,
                http_method=http_method,
                client_type="WebClient",
                location=self.create_source_location(
                    str(file_path),
                    relative_path,
                    content[:match.start()].count('\n') + 1,
                ),
                confidence=0.75,
            ))
        
        return calls
    
    def _extract_api_definitions(self, tree, file_path: Path, relative_path: str, content: str) -> List[DefineInfo]:
        defines = []
        
        def traverse(node):
            if node.type == "method_declaration":
                annotations = []
                
                for sibling in node.parent.children if node.parent else []:
                    if sibling == node:
                        break
                    if sibling.type in ["marker_annotation", "annotation"]:
                        ann_text = content[sibling.start_byte:sibling.end_byte]
                        annotations.append(ann_text)
                
                method_name = None
                for child in node.children:
                    if child.type == "identifier":
                        method_name = content[child.start_byte:child.end_byte]
                
                define_info = self._parse_spring_annotations(
                    annotations, method_name, node, file_path, relative_path, content
                )
                if define_info:
                    defines.append(define_info)
            
            for child in node.children:
                traverse(child)
        
        traverse(tree.root_node)
        return defines
    
    def _parse_spring_annotations(
        self, annotations: List[str], method_name: Optional[str], node, 
        file_path: Path, relative_path: str, content: str
    ) -> Optional[DefineInfo]:
        http_method = None
        api_path = None
        
        for ann in annotations:
            ann_clean = ann.replace("@", "")
            
            if ann_clean in ["GetMapping", "getMapping"]:
                http_method = "GET"
                path_match = re.search(r'\(["\']([^"\']+)["\']', ann)
                if path_match:
                    api_path = path_match.group(1)
            elif ann_clean in ["PostMapping", "postMapping"]:
                http_method = "POST"
                path_match = re.search(r'\(["\']([^"\']+)["\']', ann)
                if path_match:
                    api_path = path_match.group(1)
            elif ann_clean in ["PutMapping", "putMapping"]:
                http_method = "PUT"
                path_match = re.search(r'\(["\']([^"\']+)["\']', ann)
                if path_match:
                    api_path = path_match.group(1)
            elif ann_clean in ["DeleteMapping", "deleteMapping"]:
                http_method = "DELETE"
                path_match = re.search(r'\(["\']([^"\']+)["\']', ann)
                if path_match:
                    api_path = path_match.group(1)
            elif ann_clean in ["PatchMapping", "patchMapping"]:
                http_method = "PATCH"
                path_match = re.search(r'\(["\']([^"\']+)["\']', ann)
                if path_match:
                    api_path = path_match.group(1)
            elif ann_clean in ["RequestMapping", "requestMapping"]:
                path_match = re.search(r'(?:value|path)\s*=\s*["\']([^"\']+)["\']', ann)
                if path_match:
                    api_path = path_match.group(1)
                
                method_match = re.search(r'method\s*=\s*(?:RequestMethod\.)?(\w+)', ann)
                if method_match:
                    http_method = method_match.group(1).upper()
                else:
                    http_method = "GET"
        
        if http_method and api_path:
            return DefineInfo(
                function_name=method_name or "unknown",
                http_method=http_method,
                api_path=api_path,
                annotations=[ann.replace("@", "") for ann in annotations],
                location=self.create_source_location(
                    str(file_path),
                    relative_path,
                    node.start_point[0] + 1,
                    node.end_point[0] + 1,
                ),
                confidence=0.9,
            )
        
        return None
    
    def _extract_api_definitions_regex(self, content: str, file_path: Path, relative_path: str) -> List[DefineInfo]:
        defines = []
        
        patterns = [
            (r'@(?:GetMapping|getMapping)\s*(?:\(["\']([^"\']+)["\']\))?', 'GET'),
            (r'@(?:PostMapping|postMapping)\s*(?:\(["\']([^"\']+)["\']\))?', 'POST'),
            (r'@(?:PutMapping|putMapping)\s*(?:\(["\']([^"\']+)["\']\))?', 'PUT'),
            (r'@(?:DeleteMapping|deleteMapping)\s*(?:\(["\']([^"\']+)["\']\))?', 'DELETE'),
            (r'@(?:PatchMapping|patchMapping)\s*(?:\(["\']([^"\']+)["\']\))?', 'PATCH'),
        ]
        
        for pattern, method in patterns:
            for match in re.finditer(pattern, content):
                path = match.group(1) if match.group(1) else "/"
                
                func_match = re.search(
                    r'(?:public|private|protected)?\s+(?:\w+(?:<[\w\s,<>]+>)?)\s+(\w+)\s*\([^)]*\)',
                    content[match.end():match.end() + 200]
                )
                
                func_name = func_match.group(1) if func_match else "unknown"
                
                defines.append(DefineInfo(
                    function_name=func_name,
                    http_method=method,
                    api_path=path,
                    annotations=[f"{method}Mapping"],
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        content[:match.start()].count('\n') + 1,
                    ),
                    confidence=0.85,
                ))
        
        return defines
    
    def _extract_url_from_java_call(self, call_text: str) -> Optional[str]:
        url_patterns = [
            r'["\']([^"\']*(?:https?://[^"\']+|/[^"\']+))["\']',
            r'["\'](/[\w/\-{}]+)["\']',
        ]
        
        for pattern in url_patterns:
            match = re.search(pattern, call_text)
            if match:
                return match.group(1)
        
        return None
    
    def _extract_method_from_call(self, call_text: str) -> Optional[str]:
        method_indicators = {
            'GET': ['.get(', '.getForObject(', '.getForEntity('],
            'POST': ['.post(', '.postForObject(', '.postForEntity('],
            'PUT': ['.put('],
            'DELETE': ['.delete('],
            'PATCH': ['.patch('],
        }
        
        for method, indicators in method_indicators.items():
            for indicator in indicators:
                if indicator in call_text:
                    return method
        
        return None
