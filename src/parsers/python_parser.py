import ast
import re
from pathlib import Path
from typing import Optional, Dict, Any, List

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


class PythonParser(BaseParser):
    HTTP_CLIENTS = {
        "requests": ["get", "post", "put", "delete", "patch", "request"],
        "httpx": ["get", "post", "put", "delete", "patch", "request"],
        "aiohttp": ["get", "post", "put", "delete", "patch", "request"],
        "urllib": ["urlopen", "request"],
        "http": ["request"],
    }
    
    FRAMEWORK_ANNOTATIONS = {
        "flask": ["route", "get", "post", "put", "delete", "patch"],
        "fastapi": ["get", "post", "put", "delete", "patch", "api_route"],
        "django": ["route", "path"],
    }
    
    def can_parse(self, file_path: Path) -> bool:
        return file_path.suffix == ".py"
    
    def get_language(self) -> str:
        return "python"
    
    def parse_file(
        self,
        file_path: Path,
        repo_id: str,
        relative_path: str,
    ) -> Optional[IntermediateRepresentation]:
        if self.should_exclude(relative_path):
            return None
            
        try:
            content = file_path.read_text(encoding='utf-8')
            tree = ast.parse(content)
        except SyntaxError as e:
            self.logger.warning(f"Syntax error in {file_path}: {e}")
            return None
        except Exception as e:
            self.logger.error(f"Failed to parse {file_path}: {e}")
            return None
            
        ir = IntermediateRepresentation(
            repo_id=repo_id,
            repo_name=repo_id,
            repo_path=str(file_path.parent),
        )
        
        ir.files.append(self.get_file_info(file_path, relative_path))
        
        imports = self._extract_imports(tree, file_path, relative_path)
        ir.imports.extend(imports)
        
        classes = self._extract_classes(tree, file_path, relative_path)
        ir.classes.extend(classes)
        
        functions = self._extract_functions(tree, file_path, relative_path)
        ir.functions.extend(functions)
        
        calls = self._extract_api_calls(tree, file_path, relative_path, imports)
        ir.calls.extend(calls)
        
        defines = self._extract_api_definitions(tree, file_path, relative_path, content)
        ir.defines.extend(defines)
        
        return ir
    
    def _extract_imports(
        self,
        tree: ast.AST,
        file_path: Path,
        relative_path: str,
    ) -> List[ImportInfo]:
        imports = []
        
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(ImportInfo(
                        module_name=alias.name,
                        imported_names=[alias.asname or alias.name.split('.')[0]],
                        alias=alias.asname,
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.lineno,
                        ),
                        is_relative=False,
                    ))
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    imports.append(ImportInfo(
                        module_name=f"{module}.{alias.name}" if module else alias.name,
                        imported_names=[alias.name],
                        alias=alias.asname,
                        location=self.create_source_location(
                            str(file_path),
                            relative_path,
                            node.lineno,
                        ),
                        is_relative=node.level > 0,
                    ))
        
        return imports
    
    def _extract_classes(
        self,
        tree: ast.AST,
        file_path: Path,
        relative_path: str,
    ) -> List[ClassInfo]:
        classes = []
        
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                parent_classes = []
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        parent_classes.append(base.id)
                    elif isinstance(base, ast.Attribute):
                        parent_classes.append(f"{base.value.id}.{base.attr}" if isinstance(base.value, ast.Name) else base.attr)
                
                methods = [n.name for n in node.body if isinstance(n, ast.FunctionDef)]
                fields = []
                
                for item in node.body:
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        fields.append(item.target.id)
                
                classes.append(ClassInfo(
                    name=node.name,
                    full_name=node.name,
                    parent_classes=parent_classes,
                    annotations=[d.id if isinstance(d, ast.Name) else d.attr for d in node.decorator_list],
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        node.lineno,
                        node.end_lineno,
                    ),
                    methods=methods,
                    fields=fields,
                ))
        
        return classes
    
    def _extract_functions(
        self,
        tree: ast.AST,
        file_path: Path,
        relative_path: str,
    ) -> List[FunctionInfo]:
        functions = []
        
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_method = False
                class_name = None
                
                decorators = []
                for d in node.decorator_list:
                    if isinstance(d, ast.Name):
                        decorators.append(d.id)
                    elif isinstance(d, ast.Attribute):
                        decorators.append(d.attr)
                    elif isinstance(d, ast.Call):
                        if isinstance(d.func, ast.Name):
                            decorators.append(d.func.id)
                        elif isinstance(d.func, ast.Attribute):
                            decorators.append(d.func.attr)
                
                is_private = node.name.startswith('_') and not node.name.startswith('__')
                
                parameters = []
                for arg in node.args.args:
                    param_type = None
                    if arg.annotation:
                        if isinstance(arg.annotation, ast.Name):
                            param_type = arg.annotation.id
                        elif isinstance(arg.annotation, ast.Constant):
                            param_type = str(arg.annotation.value)
                    parameters.append({
                        "name": arg.arg,
                        "type": param_type,
                    })
                
                return_type = None
                if node.returns:
                    if isinstance(node.returns, ast.Name):
                        return_type = node.returns.id
                    elif isinstance(node.returns, ast.Constant):
                        return_type = str(node.returns.value)
                
                functions.append(FunctionInfo(
                    name=node.name,
                    full_name=node.name,
                    class_name=class_name,
                    parameters=parameters,
                    return_type=return_type,
                    decorators=decorators,
                    location=self.create_source_location(
                        str(file_path),
                        relative_path,
                        node.lineno,
                        node.end_lineno,
                    ),
                    is_async=isinstance(node, ast.AsyncFunctionDef),
                    is_private=is_private,
                ))
        
        return functions
    
    def _extract_api_calls(
        self,
        tree: ast.AST,
        file_path: Path,
        relative_path: str,
        imports: List[ImportInfo],
    ) -> List[CallInfo]:
        calls = []
        imported_modules = {imp.module_name.split('.')[0] for imp in imports}
        
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                call_info = self._analyze_http_call(node, imported_modules, file_path, relative_path)
                if call_info:
                    calls.append(call_info)
        
        return calls
    
    def _analyze_http_call(
        self,
        node: ast.Call,
        imported_modules: set,
        file_path: Path,
        relative_path: str,
    ) -> Optional[CallInfo]:
        method_name = None
        module_name = None
        
        if isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name):
                module_name = node.func.value.id
                method_name = node.func.attr
            elif isinstance(node.func.value, ast.Attribute):
                method_name = node.func.attr
        elif isinstance(node.func, ast.Name):
            method_name = node.func.id
        
        is_http_call = False
        http_method = "GET"
        url = None
        client_type = None
        
        for module, methods in self.HTTP_CLIENTS.items():
            if module in imported_modules or module == module_name:
                if method_name and method_name.upper() in [m.upper() for m in methods]:
                    is_http_call = True
                    http_method = method_name.upper()
                    client_type = module
                    break
                if method_name == "request":
                    is_http_call = True
                    client_type = module
                    if node.args:
                        if isinstance(node.args[0], ast.Constant):
                            http_method = str(node.args[0].value).upper()
        
        if not is_http_call:
            return None
        
        url = self._extract_url_from_call(node, http_method)
        
        if not url:
            return None
        
        caller_function = self._find_caller_function(node)
        
        return CallInfo(
            caller_function=caller_function,
            callee_url=url,
            http_method=http_method,
            client_type=client_type or "unknown",
            location=self.create_source_location(
                str(file_path),
                relative_path,
                node.lineno,
            ),
            confidence=0.8 if url.startswith("http") else 0.6,
        )
    
    def _extract_url_from_call(self, node: ast.Call, method: str) -> Optional[str]:
        if method == "REQUEST":
            if len(node.args) >= 2:
                url_arg = node.args[1]
            else:
                return None
        else:
            if node.args:
                url_arg = node.args[0]
            else:
                for keyword in node.keywords:
                    if keyword.arg in ["url", "uri"]:
                        url_arg = keyword.value
                        break
                else:
                    return None
        
        if isinstance(url_arg, ast.Constant):
            return str(url_arg.value)
        elif isinstance(url_arg, ast.JoinedStr):
            parts = []
            for value in url_arg.values:
                if isinstance(value, ast.Constant):
                    parts.append(str(value.value))
                elif isinstance(value, ast.FormattedValue):
                    parts.append("{param}")
            return "".join(parts)
        elif isinstance(url_arg, ast.BinOp):
            return self._extract_url_from_binop(url_arg)
        
        return None
    
    def _extract_url_from_binop(self, node: ast.BinOp) -> Optional[str]:
        parts = []
        
        if isinstance(node.left, ast.Constant):
            parts.append(str(node.left.value))
        elif isinstance(node.left, ast.BinOp):
            left_url = self._extract_url_from_binop(node.left)
            if left_url:
                parts.append(left_url)
        
        if isinstance(node.right, ast.Constant):
            parts.append(str(node.right.value))
        else:
            parts.append("{param}")
        
        return "".join(parts)
    
    def _find_caller_function(self, node: ast.AST) -> Optional[str]:
        current = node
        while hasattr(current, 'parent'):
            current = current.parent
            if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return current.name
        return None
    
    def _extract_api_definitions(
        self,
        tree: ast.AST,
        file_path: Path,
        relative_path: str,
        content: str,
    ) -> List[DefineInfo]:
        defines = []
        
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for decorator in node.decorator_list:
                    define_info = self._analyze_route_decorator(node, decorator, file_path, relative_path)
                    if define_info:
                        defines.append(define_info)
        
        return defines
    
    def _analyze_route_decorator(
        self,
        func_node: ast.FunctionDef,
        decorator: ast.AST,
        file_path: Path,
        relative_path: str,
    ) -> Optional[DefineInfo]:
        decorator_name = None
        path = None
        methods = ["GET"]
        
        if isinstance(decorator, ast.Name):
            decorator_name = decorator.id
        elif isinstance(decorator, ast.Attribute):
            decorator_name = decorator.attr
        elif isinstance(decorator, ast.Call):
            if isinstance(decorator.func, ast.Name):
                decorator_name = decorator.func.id
            elif isinstance(decorator.func, ast.Attribute):
                decorator_name = decorator.func.attr
            
            for arg in decorator.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    if arg.value.startswith('/'):
                        path = arg.value
            
            for keyword in decorator.keywords:
                if keyword.arg == "path" and isinstance(keyword.value, ast.Constant):
                    path = str(keyword.value.value)
                elif keyword.arg == "methods":
                    if isinstance(keyword.value, ast.List):
                        methods = []
                        for elt in keyword.value.elts:
                            if isinstance(elt, ast.Constant):
                                methods.append(str(elt.value).upper())
        
        http_methods_map = {
            "get": "GET",
            "post": "POST",
            "put": "PUT",
            "delete": "DELETE",
            "patch": "PATCH",
            "route": None,
        }
        
        if decorator_name and decorator_name.lower() in http_methods_map:
            method = http_methods_map[decorator_name.lower()]
            if method:
                methods = [method]
        
        if not path:
            return None
        
        annotations = []
        if isinstance(decorator, ast.Call):
            annotations.append(f"@{decorator_name}")
        
        return DefineInfo(
            function_name=func_node.name,
            http_method=methods[0] if methods else "GET",
            api_path=path,
            annotations=annotations,
            location=self.create_source_location(
                str(file_path),
                relative_path,
                func_node.lineno,
                func_node.end_lineno,
            ),
            confidence=0.85,
        )
