import ast
import re

from app.analyzers.base import AnalysisResult, Component


def expression(node: ast.AST | None) -> str:
    return ast.unparse(node)[:500] if node is not None else ""


def literal_string(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def symbol_name(node: ast.AST | None, aliases: dict[str, str]) -> str:
    name = expression(node).split(".")[-1]
    return aliases.get(name, name)


def annotation_source(
    annotation: ast.AST | None, models: set[str], aliases: dict[str, str]
) -> tuple[str, str]:
    if annotation is None:
        return "query", "unannotated_parameter"
    name = symbol_name(annotation, aliases)
    if name in models:
        return "body", "local_pydantic_model"
    if name in {"str", "int", "float", "bool", "bytes", "UUID", "datetime", "date", "Decimal"}:
        return "query", "scalar_annotation"
    if name in {"Request", "Response", "BackgroundTasks", "WebSocket"}:
        return "injected", "framework_annotation"
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        options = [annotation.left, annotation.right]
    elif isinstance(annotation, ast.Subscript):
        container = symbol_name(annotation.value, aliases)
        if container in {"list", "List", "dict", "Dict", "set", "Set", "tuple", "Tuple"}:
            return "body", "collection_annotation"
        if container not in {"Optional", "Union"}:
            return "unknown", "unresolved_annotation"
        options = (
            annotation.slice.elts if isinstance(annotation.slice, ast.Tuple) else [annotation.slice]
        )
    else:
        return "unknown", "unresolved_annotation"
    bindings = {
        annotation_source(option, models, aliases)[0]
        for option in options
        if not (isinstance(option, ast.Constant) and option.value is None)
    }
    return (
        (next(iter(bindings)), "union_annotation")
        if len(bindings) == 1 and "unknown" not in bindings
        else ("unknown", "unresolved_annotation")
    )


def request_parameters(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    route_path: str | None,
    models: set[str],
    aliases: dict[str, str],
) -> list[dict[str, object]]:
    positional = [*node.args.posonlyargs, *node.args.args]
    defaults: list[ast.expr | None] = [None] * (len(positional) - len(node.args.defaults))
    defaults.extend(node.args.defaults)
    arguments = [*positional, *node.args.kwonlyargs]
    defaults.extend(node.args.kw_defaults)
    path_names = set(re.findall(r"\{([^}:]+)(?::[^}]+)?\}", route_path or ""))
    markers = {
        "Path": "path",
        "Query": "query",
        "Body": "body",
        "Header": "header",
        "Cookie": "cookie",
        "Form": "form",
        "File": "file",
        "Depends": "dependency",
        "Security": "security",
    }
    result: list[dict[str, object]] = []
    for argument, default in zip(arguments, defaults, strict=True):
        annotation = argument.annotation
        metadata: list[ast.expr] = []
        if (
            isinstance(annotation, ast.Subscript)
            and symbol_name(annotation.value, aliases) == "Annotated"
            and isinstance(annotation.slice, ast.Tuple)
            and annotation.slice.elts
        ):
            metadata = list(annotation.slice.elts[1:])
            annotation = annotation.slice.elts[0]
        candidates = [*metadata, *([default] if default is not None else [])]
        marker = next(
            (
                value
                for value in candidates
                if isinstance(value, ast.Call) and symbol_name(value.func, aliases) in markers
            ),
            None,
        )
        source, basis = annotation_source(annotation, models, aliases)
        effective_default = default
        alias: str | None = None
        dependency: str | None = None
        required: bool | None = default is None or (
            isinstance(default, ast.Constant) and default.value is Ellipsis
        )
        if marker is not None:
            source, basis = markers[symbol_name(marker.func, aliases)], "explicit_fastapi_marker"
            keywords = {item.arg: item.value for item in marker.keywords if item.arg}
            alias = literal_string(keywords.get("alias"))
            if source in {"dependency", "security"}:
                dependency = expression(
                    marker.args[0] if marker.args else keywords.get("dependency")
                ) or expression(annotation)
                effective_default, required = None, None
            else:
                marker_default = marker.args[0] if marker.args else keywords.get("default")
                if default is marker or marker_default is not None:
                    effective_default = marker_default
                required = effective_default is None or (
                    isinstance(effective_default, ast.Constant)
                    and effective_default.value is Ellipsis
                )
                if "default_factory" in keywords:
                    required = False
        elif argument.arg in path_names:
            source, basis, required = "path", "route_template", True
        if source == "path":
            required = True
        if source == "injected":
            required = None
        result.append(
            {
                "name": argument.arg,
                "annotation": expression(argument.annotation),
                "source": source,
                "basis": basis,
                "required": required,
                "default": expression(effective_default) if effective_default is not None else None,
                "alias": alias,
                "dependency": dependency,
            }
        )
    return result


def resolve_route_paths(
    owner: str,
    path: str | None,
    definition_line: int,
    routers: dict[str, str | None],
    applications: set[str],
    mounts: dict[str, list[tuple[str, str | None, int]]],
) -> list[tuple[str | None, str]]:
    pending = [(owner, path, definition_line, frozenset[str]())]
    resolved: list[tuple[str | None, str]] = []
    visited_count = 0
    while pending and visited_count < 128:
        current, suffix, after_line, ancestors = pending.pop()
        visited_count += 1
        if current in ancestors:
            resolved.append((None, "unresolved"))
            continue
        prefix = routers[current]
        combined = prefix + suffix if prefix is not None and suffix is not None else None
        if current in applications:
            resolved.append((combined, "application" if combined is not None else "unresolved"))
            continue
        parents = [item for item in mounts.get(current, []) if item[2] > after_line]
        if not parents:
            resolved.append((combined, "router" if combined is not None else "unresolved"))
        for parent, mount_prefix, mount_line in parents:
            if len(pending) + len(resolved) >= 128:
                resolved.append((None, "unresolved"))
                break
            mounted = (
                mount_prefix + combined
                if mount_prefix is not None and combined is not None
                else None
            )
            pending.append((parent, mounted, mount_line, ancestors | {current}))
    if pending:
        resolved.append((None, "unresolved"))
    return list(dict.fromkeys(resolved))


class PythonAnalyzer:
    def analyze(self, content: str, relative_path: str) -> AnalysisResult:
        result = AnalysisResult(
            language="python",
            limitations=[
                "Static syntax analysis only; code is never executed.",
                "Only module-level, same-file router inclusions are resolved; "
                "cross-module wiring, dynamic paths, and runtime behavior remain uncertain.",
                "Call and validation classifications are syntactic candidates, "
                "not proven semantics.",
            ],
        )
        if len(content) > 2_000_000:
            result.limitations.append("File exceeds the bounded Python parser size.")
            return result
        try:
            tree = ast.parse(content)
        except (SyntaxError, ValueError, RecursionError):
            result.limitations.append(
                "Python syntax could not be parsed; retain text evidence only."
            )
            return result
        aliases: dict[str, str] = {}
        routers: dict[str, str | None] = {}
        applications: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for imported in node.names:
                    aliases[imported.asname or imported.name] = imported.name
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                constructor = expression(node.value.func).split(".")[-1]
                constructor = aliases.get(constructor, constructor)
                if constructor in {"FastAPI", "APIRouter"}:
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            prefix = next(
                                (
                                    literal_string(item.value)
                                    for item in node.value.keywords
                                    if item.arg == "prefix"
                                ),
                                "",
                            )
                            routers[target.id] = prefix
                            if constructor == "FastAPI":
                                applications.add(target.id)
                            result.components.append(
                                Component(
                                    kind="application" if constructor == "FastAPI" else "router",
                                    name=target.id,
                                    start_line=node.lineno,
                                    end_line=node.end_lineno or node.lineno,
                                    details={"prefix": prefix},
                                )
                            )
        models = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
            and any(symbol_name(base, aliases) == "BaseModel" for base in node.bases)
        }
        mounts: dict[str, list[tuple[str, str | None, int]]] = {}
        for statement in tree.body:
            if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
                continue
            call = statement.value
            if not isinstance(call.func, ast.Attribute) or call.func.attr != "include_router":
                continue
            parent = expression(call.func.value)
            keywords = {item.arg: item.value for item in call.keywords if item.arg}
            child = expression(call.args[0] if call.args else keywords.get("router"))
            if parent not in routers or child not in routers:
                continue
            mount_prefix = literal_string(keywords["prefix"]) if "prefix" in keywords else ""
            mounts.setdefault(child, []).append((parent, mount_prefix, statement.lineno))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                bases = [expression(base) for base in node.bases]
                kind = (
                    "pydantic_model"
                    if any(aliases.get(base, base).split(".")[-1] == "BaseModel" for base in bases)
                    else "class"
                )
                result.components.append(
                    Component(
                        kind=kind,
                        name=node.name,
                        start_line=self.start(node),
                        end_line=node.end_lineno or node.lineno,
                        details={
                            "bases": bases,
                            "fields": [
                                expression(item.target)
                                for item in node.body
                                if isinstance(item, ast.AnnAssign)
                            ],
                        },
                    )
                )
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                calls = list(
                    dict.fromkeys(
                        expression(item.func)
                        for item in ast.walk(node)
                        if isinstance(item, ast.Call)
                    )
                )
                validations = [
                    expression(item.test)
                    for item in ast.walk(node)
                    if isinstance(item, (ast.If, ast.Assert))
                ]
                exceptions = [
                    expression(item.exc) for item in ast.walk(node) if isinstance(item, ast.Raise)
                ]
                details: dict[str, object] = {
                    "parameters": {
                        argument.arg: expression(argument.annotation)
                        for argument in [
                            *node.args.posonlyargs,
                            *node.args.args,
                            *node.args.kwonlyargs,
                        ]
                    },
                    "return_annotation": expression(node.returns),
                    "calls": calls[:100],
                    "validation_candidates": validations[:50],
                    "exceptions": exceptions[:50],
                    "database_call_candidates": [
                        call
                        for call in calls
                        if any(
                            part in call.lower() for part in ("session.", "db.", "execute", "query")
                        )
                    ],
                    "external_call_candidates": [
                        call
                        for call in calls
                        if any(part in call.lower() for part in ("httpx", "requests.", "client."))
                    ],
                }
                result.components.append(
                    Component(
                        kind="function",
                        name=node.name,
                        start_line=self.start(node),
                        end_line=node.end_lineno or node.lineno,
                        details=details,
                    )
                )
                for decorator in node.decorator_list:
                    if not isinstance(decorator, ast.Call) or not isinstance(
                        decorator.func, ast.Attribute
                    ):
                        continue
                    method = decorator.func.attr.lower()
                    if method not in {
                        "get",
                        "post",
                        "put",
                        "patch",
                        "delete",
                        "options",
                        "head",
                        "api_route",
                    }:
                        continue
                    owner = expression(decorator.func.value)
                    if owner not in routers:
                        continue
                    path = literal_string(decorator.args[0]) if decorator.args else None
                    keywords = {item.arg: item.value for item in decorator.keywords if item.arg}
                    path = path if path is not None else literal_string(keywords.get("path"))
                    declared_path = path
                    paths = resolve_route_paths(
                        owner,
                        path,
                        node.end_lineno or node.lineno,
                        routers,
                        applications,
                        mounts if node in tree.body else {},
                    )
                    path = paths[0][0] if len(paths) == 1 else None
                    bindings = request_parameters(
                        node, path if path is not None else declared_path, models, aliases
                    )
                    methods = [method.upper()]
                    if method == "api_route":
                        method_nodes = keywords.get("methods")
                        methods = (
                            [
                                value
                                for item in method_nodes.elts
                                if (value := literal_string(item)) is not None
                            ]
                            if isinstance(method_nodes, (ast.List, ast.Tuple))
                            else []
                        )
                    endpoint = {
                        **details,
                        "path": path,
                        "path_scope": paths[0][1] if len(paths) == 1 else "multiple",
                        "registered_paths": [
                            {"path": resolved, "scope": scope} for resolved, scope in paths
                        ],
                        "http_methods": methods,
                        "path_parameters": re.findall(r"\{([^}:]+)(?::[^}]+)?\}", path or ""),
                        "response_model": expression(keywords.get("response_model")),
                        "request_parameters": bindings,
                        "status_code": expression(keywords.get("status_code")),
                        "dependencies": expression(keywords.get("dependencies")),
                        "parameter_defaults": [
                            expression(item)
                            for item in [*node.args.defaults, *node.args.kw_defaults]
                            if item is not None
                        ],
                        "authentication_candidates": [
                            call
                            for call in calls
                            if any(
                                part in call.lower()
                                for part in ("auth", "current_user", "security")
                            )
                        ]
                        + [
                            str(binding["dependency"])
                            for binding in bindings
                            if binding["dependency"]
                            and (
                                binding["source"] == "security"
                                or any(
                                    part in str(binding["dependency"]).lower()
                                    for part in ("auth", "current_user", "security")
                                )
                            )
                        ],
                    }
                    result.components.append(
                        Component(
                            kind="endpoint",
                            name=node.name,
                            start_line=self.start(node),
                            end_line=node.end_lineno or node.lineno,
                            details=endpoint,
                        )
                    )
        return result

    @staticmethod
    def start(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
        return min([node.lineno, *(item.lineno for item in node.decorator_list)])
