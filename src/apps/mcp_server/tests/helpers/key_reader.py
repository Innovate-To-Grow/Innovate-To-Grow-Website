"""Find the argument keys a tool's handler or preview reads, from their source (used by ``test_handler_keys``).

The reader parses each handler and preview, and the helpers in ``apps`` they hand the call's arguments to, and
collects the keys looked up there: ``arguments["key"]``, ``arguments.get("key")`` (``pop``, ``setdefault``),
``"key" in arguments`` and the fields given to ``check_fields``. A key held in a name is followed through constants,
loops over literal or module-level collections and constant arguments at the call site. What it cannot resolve is
left out, so it can miss a key but never reports one that is not read.
"""

import ast
import functools
import inspect
import textwrap
import types

LOOKUPS = frozenset({"get", "pop", "setdefault"})
FIELD_CHECKS = frozenset({"check_fields"})
POSITIONAL = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
MAX_DEPTH = 8
NOTHING = frozenset()


def strings(value) -> frozenset:
    """The texts a runtime value stands for: itself, a collection's items or a dict's keys."""
    if isinstance(value, dict):
        value = list(value)
    if isinstance(value, str):
        return frozenset({value})
    if isinstance(value, list | tuple | set | frozenset) and all(isinstance(item, str) for item in value):
        return frozenset(value)
    return NOTHING


@functools.cache
def function_tree(function):
    """The function's own definition (from its code object: ``getsource`` of a wrapper would give the wrapped one)."""
    try:
        node = ast.parse(textwrap.dedent(inspect.getsource(function.__code__))).body[0]
    except (OSError, TypeError, SyntaxError):
        return None
    return node if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) else None


def parameters_of(function):
    return inspect.signature(function, follow_wrapped=False).parameters


class KeyReads(ast.NodeVisitor):
    """The keys one function reads from its parameter ``alias``, and the calls that hand ``alias`` on."""

    def __init__(self, function, alias: str, names: dict):
        self.scope, self.alias, self.names = function.__globals__, alias, dict(names)
        self.keys: set[str] = set()
        self.calls: list[ast.Call] = []

    def resolve(self, node) -> frozenset:
        if isinstance(node, ast.Constant):
            return strings(node.value)
        if isinstance(node, ast.Name):
            return self.names[node.id] if node.id in self.names else strings(self.scope.get(node.id))
        if isinstance(node, ast.Attribute) and isinstance(self.target(node.value), types.ModuleType):
            return strings(getattr(self.target(node.value), node.attr, None))
        if isinstance(node, ast.Starred):
            return self.resolve(node.value)
        if isinstance(node, ast.Tuple | ast.List | ast.Set):
            return NOTHING.union(*(self.resolve(item) for item in node.elts))
        return NOTHING

    def target(self, node):
        """The module-level object a name (or ``module.name``) refers to, unless a local name hides it."""
        if isinstance(node, ast.Name) and node.id not in self.names:
            return self.scope.get(node.id)
        if isinstance(node, ast.Attribute) and isinstance(owner := self.target(node.value), types.ModuleType):
            return getattr(owner, node.attr, None)
        return None

    def is_alias(self, node) -> bool:
        return isinstance(node, ast.Name) and node.id == self.alias

    def bind(self, target, values):
        if isinstance(target, ast.Name):
            self.names[target.id] = values
        elif isinstance(target, ast.Tuple | ast.List):
            for item in target.elts:
                self.bind(item, NOTHING)

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets:
            self.bind(target, self.resolve(node.value))

    def visit_For(self, node):
        self.visit(node.iter)
        self.bind(node.target, self.resolve(node.iter))
        for child in node.body + node.orelse:
            self.visit(child)

    def visit_comprehension_owner(self, node):
        for generator in node.generators:
            self.visit(generator.iter)
            self.bind(generator.target, self.resolve(generator.iter))
            for condition in generator.ifs:
                self.visit(condition)
        for field in ("elt", "key", "value"):
            if hasattr(node, field):
                self.visit(getattr(node, field))

    visit_ListComp = visit_SetComp = visit_GeneratorExp = visit_DictComp = visit_comprehension_owner

    def visit_Subscript(self, node):
        if self.is_alias(node.value):
            self.keys |= self.resolve(node.slice)
        self.generic_visit(node)

    def visit_Compare(self, node):
        if isinstance(node.ops[0], ast.In | ast.NotIn) and self.is_alias(node.comparators[0]):
            self.keys |= self.resolve(node.left)
        self.generic_visit(node)

    def visit_Call(self, node):
        func, args = node.func, node.args
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if isinstance(func, ast.Attribute) and self.is_alias(func.value) and func.attr in LOOKUPS and args:
            self.keys |= self.resolve(args[0])
        elif name in FIELD_CHECKS and len(args) > 1 and self.is_alias(args[0]):
            self.keys |= self.resolve(args[1])
        elif any(self.is_alias(arg) for arg in args) or any(self.is_alias(kw.value) for kw in node.keywords):
            self.calls.append(node)
        self.generic_visit(node)


def call_bindings(reads: KeyReads, callee, node: ast.Call):
    """The callee's parameter that receives ``reads.alias`` at this call, and the texts its other parameters hold."""
    parameters = parameters_of(callee)
    alias, names = None, {}
    given = []
    for parameter, arg in zip(parameters.values(), node.args, strict=False):
        if isinstance(arg, ast.Starred) or parameter.kind not in POSITIONAL:
            break
        given.append((parameter.name, arg))
    given += [(kw.arg, kw.value) for kw in node.keywords if kw.arg in parameters]
    for name, arg in given:
        if reads.is_alias(arg):
            alias = name
        else:
            names[name] = reads.resolve(arg)
    for name, parameter in parameters.items():
        if name not in names and name != alias:
            names[name] = NOTHING if parameter.default is parameter.empty else strings(parameter.default)
    return alias, names


def keys_read(function, alias: str, names: dict, depth=0) -> set[str]:
    """What ``function`` (and the ``apps`` helpers it passes ``alias`` to) reads from its parameter ``alias``."""
    tree = function_tree(function)
    if tree is None or depth > MAX_DEPTH:
        return set()
    parameters = {name: names.get(name, NOTHING) for name in parameters_of(function)}
    reads = KeyReads(function, alias, {**parameters, **names})
    for statement in tree.body:
        reads.visit(statement)
    keys = set(reads.keys)
    for node in reads.calls:
        callee = reads.target(node.func)
        if isinstance(callee, types.FunctionType) and callee.__module__.startswith("apps."):
            callee = inspect.unwrap(callee)
            inner_alias, inner_names = call_bindings(reads, callee, node)
            if inner_alias is not None:
                keys |= keys_read(callee, inner_alias, inner_names, depth + 1)
    return keys


def handler_keys(handler) -> set[str]:
    """The keys a tool's ``handler(ctx, arguments)`` reads, through ``functools.partial`` and ``functools.wraps``."""
    offset = 0
    if isinstance(handler, functools.partial):
        handler, offset = handler.func, len(handler.args)
    keys, function = set(), handler
    while function is not None:
        positional = [p for p in parameters_of(function).values() if p.kind in POSITIONAL]
        if len(positional) > offset + 1:
            keys |= keys_read(function, positional[offset + 1].name, {})
        function = getattr(function, "__wrapped__", None)
    return keys


def tool_keys(tool) -> set[str]:
    """The keys a tool's handler and its preview read, together."""
    return set().union(*(handler_keys(function) for function in (tool.handler, tool.preview) if function))
