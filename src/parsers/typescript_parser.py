import re
from pathlib import Path
from typing import Optional, Dict, Any, List
import structlog

try:
    import tree_sitter_typescript as tstypescript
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


class TypeScriptParser(BaseParser):
    HTTP_CLIENTS = {
        "axios": {
            "methods": ["get", "post", "put", "delete", "patch", "request"],
            "method_map": {
                "get": "GET",
                "post": "POST",
                "put": "PUT",
                "delete": "DELETE",
                "patch": "PATCH",
            },
        },
        "fetch": {
            "methods": ["fetch"],
            "is_fetch": True,
        },
        "http": {
            "methods": ["get", "post", "put", "delete", "request"],
            "method_map": {},
        },
    }
    
    FRAMEWORK_DECORATORS = [
        "Get",
        "Post",
        "Put",
        "Delete",
        "Patch",
        "Controller",
        "RequestMapping",
        "router.get",
        "router.post",
        "router.put",
        "router.delete",
        "app.get",
        "app.post",
        "app.put",
        "app.delete",
    ]
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config)
        self.parser = None
        if TREE_SITTER_AVAILABLE:
            try:
                self.language = Language(tstypescript.language_typescript())
                self.parser = Parser(self.language)
            except Exception as e:
                self.logger.error(f"Failed to initialize tree-sitter TypeScript parser: {e}")
    
    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix in [".ts", ".tsx"]
    
    def get_language(self) -> str:
        return "typescript"
    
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
            
            functions = self._extract_functions(tree, file_path, relative_path, content)
            ir.functions.extend(functions)
            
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
        
        import_pattern = r'import\s+(?:\{[^}]+\}|\w+)\s+from\s+["\']([^"\']+)["\']'
        for match in re.finditer(import_pattern, content):
            module_name = match.group(1)
            ir.imports.append(ImportInfo(
                module_name=module_name,
                imported_names=[module_name],
                location=self.create_source_location(
                    str(file_path),
                    relative_path,
                    content[:match.start()].count('\n') + 1,
                ),
                is_relative=module_name.startswith('.'),
            ))
        
        calls = self._extract_api_calls_regex(content, file_path, relative_path)
        ir.calls.extend(calls)
        
        defines = self._extract_api_definitions_regex(content, file_path, relative_path)
        ir.defines.extend(defines)
        
        return ir
    
    def _extract_imports(self, tree, file_path: Path, relative_path: str, content: str) -> List[ImportInfo]:
        imports = []
        
        def traverse(node):
            if node.type == "import_statement":
                import_text = content[node.start_byte:node.end_byte]
                
                module_match = re.search(r'from\s+["\']([^"\']+)["\']', import_text)
                if module_match:
                    module_name = module_match.group(1)
                    
                    names_match = re.search(r'import\s+(?:\{([^}]+)\}|(\w+))\s+from', import_text)
                    imported_names = []
                    if names_match:
                        if names_match.group(1):
                            imported_names = [n.strip() for n in names_match.group(1).split(',')]
                        elif names_match.group(2):
                            imported_names = [names_match.group(2)]
                    
                    imports.append(ImportInfo(
                        module_name=module_name,
                        imported_names=imported_names,
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.start_point[0] + 1,
                            node.end_point[0] + 1,
                        ),
                        is_relative=module_name.startswith('.'),
                    ))
            
            for child in node.children:
                traverse(child)
        
        traverse(tree.root_node)
        return imports
    
    def _extract_classes(self, tree, file_path: Path, relative_path: str, content: str) -> List[ClassInfo]:
        classes = []
        
        def traverse(node):
            if node.type == "class_declaration":
                class_name = None
                parent_classes = []
                decorators = []
                
                for child in node.children:
                    if child.type == "type_identifier":
                        class_name = content[child.start_byte:child.end_byte]
                    elif child.type == "extends_clause":
                        for ec in child.children:
                            if ec.type == "type_identifier":
                                parent_classes.append(content[ec.start_byte:ec.end_byte])
                    elif child.type == "implements_clause":
                        for ic in child.children:
                            if ic.type == "type_identifier":
                                parent_classes.append(content[ic.start_byte:ic.end_byte])
                
                for sibling in node.parent.children if node.parent else []:
                    if sibling == node:
                        break
                    if sibling.type == "decorator":
                        dec_text = content[sibling.start_byte:sibling.end_byte]
                        decorators.append(dec_text)
                
                if class_name:
                    classes.append(ClassInfo(
                        name=class_name,
                        full_name=class_name,
                        parent_classes=parent_classes,
                        annotations=decorators,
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
    
    def _extract_functions(self, tree, file_path: Path, relative_path: str, content: str) -> List[FunctionInfo]:
        functions = []
        
        def traverse(node):
            if node.type in ["function_declaration", "method_definition", "arrow_function"]:
                func_name = None
                is_async = False
                decorators = []
                
                for child in node.children:
                    if child.type == "identifier":
                        func_name = content[child.start_byte:child.end_byte]
                    elif child.type == "async":
                        is_async = True
                
                if func_name:
                    functions.append(FunctionInfo(
                        name=func_name,
                        full_name=func_name,
                        decorators=decorators,
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.start_point[0] + 1,
                            node.end_point[0] + 1,
                        ),
                        is_async=is_async,
                    ))
            
            for child in node.children:
                traverse(child)
        
        traverse(tree.root_node)
        return functions
    
    def _extract_api_calls(self, tree, file_path: Path, relative_path: str, content: str) -> List[CallInfo]:
        calls = []
        
        def traverse(node):
            if node.type == "call_expression":
                call_text = content[node.start_byte:node.end_byte]
                
                call_info = self._analyze_http_call(call_text, node, content, file_path, relative_path)
                if call_info:
                    calls.append(call_info)
            
            for child in node.children:
                traverse(child)
        
        traverse(tree.root_node)
        return calls
    
    def _analyze_http_call(
        self, call_text: str, node, content: str, file_path: Path, relative_path: str
    ) -> Optional[CallInfo]:
        for client_name, client_info in self.HTTP_CLIENTS.items():
            pattern = rf'\b{client_name}\.(?:\.?\w+\()'
            if re.search(pattern, call_text) or f"{client_name}." in call_text or f"{client_name}(" in call_text:
                if client_name == "fetch":
                    url = self._extract_url_from_fetch(call_text)
                    http_method = self._extract_method_from_fetch(call_text)
                    
                    return CallInfo(
                        callee_url=url or "{unknown}",
                        http_method=http_method or "GET",
                        client_type="fetch",
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.start_point[0] + 1,
                        ),
                        confidence=0.75,
                    )
                else:
                    method_map = client_info.get("method_map", {})
                    
                    for method, mapped in method_map.items():
                        if f".{method}(" in call_text:
                            url = self._extract_url_from_axios(call_text)
                            
                            return CallInfo(
                                callee_url=url or "{unknown}",
                                http_method=mapped,
                                client_type=client_name,
                                location=self.create_source_location(
                                    str(file_path),
                                    relative_path,
                                    node.start_point[0] + 1,
                                ),
                                confidence=0.8,
                            )
        
        if "axios" in call_text or "http" in call_text:
            url = self._extract_url_from_generic_call(call_text)
            http_method = self._extract_method_generic(call_text)
            
            if url:
                return CallInfo(
                    callee_url=url,
                    http_method=http_method or "GET",
                    client_type="unknown",
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        node.start_point[0] + 1,
                    ),
                    confidence=0.6,
                )
        
        return None
    
    def _extract_api_calls_regex(self, content: str, file_path: Path, relative_path: str) -> List[CallInfo]:
        calls = []
        
        axios_pattern = r'axios\.(get|post|put|delete|patch)\s*\(\s*[`"\']([^`"\']+)[`"\']'
        for match in re.finditer(axios_pattern, content):
            method = match.group(1).upper()
            url = match.group(2)
            
            calls.append(CallInfo(
                callee_url=url,
                http_method=method,
                client_type="axios",
                location=self.create_source_location(
                    str(file_path),
                    relative_path,
                    content[:match.start()].count('\n') + 1,
                ),
                confidence=0.85,
            ))
        
        fetch_pattern = r'fetch\s*\(\s*[`"\']([^`"\']+)[`"\']'
        for match in re.finditer(fetch_pattern, content):
            url = match.group(1)
            
            method = "GET"
            method_match = re.search(r'method\s*:\s*["\'](\w+)["\']', content[match.start():match.start() + 500])
            if method_match:
                method = method_match.group(1).upper()
            
            calls.append(CallInfo(
                callee_url=url,
                http_method=method,
                client_type="fetch",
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
            if node.type == "decorator":
                dec_text = content[node.start_byte:node.end_byte]
                
                define_info = self._parse_decorator(dec_text, node, content, file_path, relative_path)
                if define_info:
                    defines.append(define_info)
            
            if node.type in ["call_expression", "member_expression"]:
                call_text = content[node.start_byte:node.end_byte]
                
                define_info = self._parse_route_call(call_text, node, content, file_path, relative_path)
                if define_info:
                    defines.append(define_info)
            
            for child in node.children:
                traverse(child)
        
        traverse(tree.root_node)
        return defines
    
    def _parse_decorator(
        self, dec_text: str, node, content: str, file_path: Path, relative_path: str
    ) -> Optional[DefineInfo]:
        method_annotations = {
            "@Get": "GET",
            "@Post": "POST",
            "@Put": "PUT",
            "@Delete": "DELETE",
            "@Patch": "PATCH",
        }
        
        for ann, method in method_annotations.items():
            if ann in dec_text:
                path_match = re.search(rf'{ann}\s*\(["\']([^"\']+)["\']', dec_text)
                path = path_match.group(1) if path_match else "/"
                
                func_match = self._find_function_after(node, content)
                
                return DefineInfo(
                    function_name=func_match or "unknown",
                    http_method=method,
                    api_path=path,
                    annotations=[ann.replace("@", "")],
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        node.start_point[0] + 1,
                        node.end_point[0] + 1,
                    ),
                    confidence=0.9,
                )
        
        return None
    
    def _parse_route_call(
        self, call_text: str, node, content: str, file_path: Path, relative_path: str
    ) -> Optional[DefineInfo]:
        route_patterns = [
            (r'(?:router|app)\.(get)\s*\(\s*["\']([^"\']+)["\']', "GET"),
            (r'(?:router|app)\.(post)\s*\(\s*["\']([^"\']+)["\']', "POST"),
            (r'(?:router|app)\.(put)\s*\(\s*["\']([^"\']+)["\']', "PUT"),
            (r'(?:router|app)\.(delete)\s*\(\s*["\']([^"\']+)["\']', "DELETE"),
            (r'(?:router|app)\.(patch)\s*\(\s*["\']([^"\']+)["\']', "PATCH"),
        ]
        
        for pattern, method in route_patterns:
            match = re.search(pattern, call_text, re.IGNORECASE)
            if match:
                path = match.group(2)
                
                return DefineInfo(
                    function_name="route_handler",
                    http_method=method,
                    api_path=path,
                    annotations=[f"router.{match.group(1)}"],
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        node.start_point[0] + 1,
                        node.end_point[0] + 1,
                    ),
                    confidence=0.85,
                )
        
        return None
    
    def _extract_api_definitions_regex(self, content: str, file_path: Path, relative_path: str) -> List[DefineInfo]:
        defines = []
        
        decorator_patterns = [
            (r'@Get\s*\(["\']([^"\']+)["\']\)', "GET"),
            (r'@Post\s*\(["\']([^"\']+)["\']\)', "POST"),
            (r'@Put\s*\(["\']([^"\']+)["\']\)', "PUT"),
            (r'@Delete\s*\(["\']([^"\']+)["\']\)', "DELETE"),
            (r'@Patch\s*\(["\']([^"\']+)["\']\)', "PATCH"),
        ]
        
        for pattern, method in decorator_patterns:
            for match in re.finditer(pattern, content):
                path = match.group(1)
                
                func_match = re.search(r'(\w+)\s*\([^)]*\)\s*(?::\s*\w+)?\s*\{', content[match.end():match.end() + 200])
                func_name = func_match.group(1) if func_match else "unknown"
                
                defines.append(DefineInfo(
                    function_name=func_name,
                    http_method=method,
                    api_path=path,
                    annotations=[method],
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        content[:match.start()].count('\n') + 1,
                    ),
                    confidence=0.85,
                ))
        
        route_patterns = [
            (r'(?:router|app)\.get\s*\(\s*["\']([^"\']+)["\']', "GET"),
            (r'(?:router|app)\.post\s*\(\s*["\']([^"\']+)["\']', "POST"),
            (r'(?:router|app)\.put\s*\(\s*["\']([^"\']+)["\']', "PUT"),
            (r'(?:router|app)\.delete\s*\(\s*["\']([^"\']+)["\']', "DELETE"),
            (r'(?:router|app)\.patch\s*\(\s*["\']([^"\']+)["\']', "PATCH"),
        ]
        
        for pattern, method in route_patterns:
            for match in re.finditer(pattern, content, re.IGNORECASE):
                path = match.group(1)
                
                defines.append(DefineInfo(
                    function_name="route_handler",
                    http_method=method,
                    api_path=path,
                    annotations=[f"router.{method.lower()}"],
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        content[:match.start()].count('\n') + 1,
                    ),
                    confidence=0.8,
                ))
        
        return defines
    
    def _find_function_after(self, node, content: str) -> Optional[str]:
        if not node.parent:
            return None
        
        found_current = False
        for sibling in node.parent.children:
            if sibling == node:
                found_current = True
                continue
            
            if found_current:
                if sibling.type in ["function_declaration", "method_definition"]:
                    for child in sibling.children:
                        if child.type == "identifier":
                            return content[child.start_byte:child.end_byte]
                break
        
        return None
    
    def _extract_url_from_axios(self, call_text: str) -> Optional[str]:
        url_match = re.search(r'[`"\']([^`"\']*(?:https?://[^`"\']+|/[^`"\']+))[`"\']', call_text)
        return url_match.group(1) if url_match else None
    
    def _extract_url_from_fetch(self, call_text: str) -> Optional[str]:
        url_match = re.search(r'fetch\s*\(\s*[`"\']([^`"\']+)[`"\']', call_text)
        return url_match.group(1) if url_match else None
    
    def _extract_method_from_fetch(self, call_text: str) -> Optional[str]:
        method_match = re.search(r'method\s*:\s*["\'](\w+)["\']', call_text)
        return method_match.group(1).upper() if method_match else "GET"
    
    def _extract_url_from_generic_call(self, call_text: str) -> Optional[str]:
        url_match = re.search(r'[`"\']([^`"\']*(?:https?://[^`"\']+|/[^`"\']+))[`"\']', call_text)
        return url_match.group(1) if url_match else None
    
    def _extract_method_generic(self, call_text: str) -> Optional[str]:
        method_indicators = {
            'GET': ['.get(', 'method: "GET"', "method: 'GET'"],
            'POST': ['.post(', 'method: "POST"', "method: 'POST'"],
            'PUT': ['.put(', 'method: "PUT"', "method: 'PUT'"],
            'DELETE': ['.delete(', 'method: "DELETE"', "method: 'DELETE'"],
            'PATCH': ['.patch(', 'method: "PATCH"', "method: 'PATCH'"],
        }
        
        for method, indicators in method_indicators.items():
            for indicator in indicators:
                if indicator in call_text:
                    return method
        
        return None
