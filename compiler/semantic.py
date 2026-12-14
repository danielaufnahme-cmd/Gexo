try:
    from compiler.ast_nodes import (
        ASTNode,
        ArrayLiteral,
        Assignment,
        BinaryOp,
        Break,
        ClassDef,
        Continue,
        Conversion,
        FieldAccess,
        FieldAssignment,
        FieldIncrement,
        For,
        ForEach,
        Index,
        IndexAssignment,
        IndexIncrement,
        MethodCall,
        NewArray,
        NewObject,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Import,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        This,
        UnaryOp,
        VariableDeclaration,
        While,
    )
    from compiler.diagnostics import MAIN_FILE, Diagnostic, Note, closest_name, make_error
    from compiler.lexer import char_source
    from compiler.array_types import BASE_NAMES, array_of, base_type, element_type, is_array, type_text
    from compiler.py_imports import PY_TYPE, PyConvert, PyImport, PySemantic
    from compiler.c_semantic import C_PTR_TYPE, CSemantic
except ImportError:
    from ast_nodes import (
        ASTNode,
        ArrayLiteral,
        Assignment,
        BinaryOp,
        Break,
        ClassDef,
        Continue,
        Conversion,
        FieldAccess,
        FieldAssignment,
        FieldIncrement,
        For,
        ForEach,
        Index,
        IndexAssignment,
        IndexIncrement,
        MethodCall,
        NewArray,
        NewObject,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Import,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        This,
        UnaryOp,
        VariableDeclaration,
        While,
    )
    from diagnostics import MAIN_FILE, Diagnostic, Note, closest_name, make_error
    from lexer import char_source
    from array_types import BASE_NAMES, array_of, base_type, element_type, is_array, type_text
    from py_imports import PY_TYPE, PyConvert, PyImport, PySemantic
    from c_semantic import C_PTR_TYPE, CSemantic


literal_to_type = {
    "INTEGER": "INT_TYPE",
    "FLOAT": "FLOAT_TYPE",
    "STRING": "STRING_TYPE",
    "CHAR": "CHAR_TYPE",
    "TRUE": "BOOL_TYPE",
    "FALSE": "BOOL_TYPE",
    "NULL": "NULL_TYPE",
}

# The type of `null`: it fits any class type.
NULL_TYPE = "NULL_TYPE"

numeric_types = ["INT_TYPE", "FLOAT_TYPE"]

math_operators = ["PLUS", "MINUS", "STAR", "SLASH", "PERCENT"]

ordering_operators = ["LESS", "GREATER", "LESS_EQUAL", "GREATER_EQUAL"]

equality_operators = ["EQUAL_EQUAL", "NOT_EQUAL"]

logic_operators = ["AND", "OR"]

compound_assignment_operators = [
    "PLUS_EQUALS",
    "MINUS_EQUALS",
    "STAR_EQUALS",
    "SLASH_EQUALS",
]



type_names = {
    "INT_TYPE": "int",
    "FLOAT_TYPE": "float",
    "STRING_TYPE": "string",
    "BOOL_TYPE": "bool",
    "CHAR_TYPE": "char",
    "VOID_TYPE": "void",
    "PY_TYPE": "py",
    "C_PTR_TYPE": "c.ptr",
}

# Conversions written like a call, `int(c)`: (to, from) pairs that exist.
conversions = {
    ("INT_TYPE", "CHAR_TYPE"),
    ("CHAR_TYPE", "INT_TYPE"),
    ("INT_TYPE", "INT_TYPE"),
    ("CHAR_TYPE", "CHAR_TYPE"),
}

sample_values = {
    "INT_TYPE": "5",
    "FLOAT_TYPE": "1.5",
    "STRING_TYPE": '"text"',
    "BOOL_TYPE": "true",
    "CHAR_TYPE": "'a'",
}

symbols = {
    "PLUS": "+",
    "MINUS": "-",
    "STAR": "*",
    "SLASH": "/",
    "PERCENT": "%",
    "LESS": "<",
    "GREATER": ">",
    "LESS_EQUAL": "<=",
    "GREATER_EQUAL": ">=",
    "EQUAL_EQUAL": "==",
    "NOT_EQUAL": "!=",
    "AND": "&&",
    "OR": "||",
    "NOT": "!",
    "EQUALS": "=",
    "PLUS_EQUALS": "+=",
    "MINUS_EQUALS": "-=",
    "STAR_EQUALS": "*=",
    "SLASH_EQUALS": "/=",
    "PLUS_PLUS": "++",
    "MINUS_MINUS": "--",
}

builtin_functions = ["print", "println", "len"]

array_methods = ["push", "pop"]


def type_name(type_token):
    if is_array(type_token):
        return type_text(type_token)
    if type_token == NULL_TYPE:
        return "null"
    return type_names.get(type_token, type_token)


def is_class_type(type_):
    """True for a class type (`Point`, `lib.shapes.Circle`), not an array."""
    return (isinstance(type_, str) and not is_array(type_) and type_ not in BASE_NAMES
            and type_ != NULL_TYPE)


def a_type(type_token):
    if type_token == "VOID_TYPE":
        return "nothing (void)"
    if type_token == NULL_TYPE:
        return "`null`"
    name = type_name(type_token)
    article = "an" if name[0].lower() in "aeiou" else "a"
    return f"{article} {name}"


def expression_text(node):
    """Source-like text of an expression, for help messages."""
    if isinstance(node, This):
        return "this"
    if isinstance(node, FieldAccess):
        return f"{expression_text(node.object)}.{node.name}"
    if isinstance(node, NewObject):
        arguments = ", ".join(expression_text(a) for a in node.arguments)
        return f"new {node.class_name}({arguments})"
    if isinstance(node, Literal):
        if node.type == "STRING":
            return f'"{node.value}"'
        if node.type == "CHAR":
            return char_source(node.value)
        return node.value
    if isinstance(node, Identifier):
        return node.name
    if isinstance(node, Conversion):
        return f"{type_name(node.type)}({expression_text(node.value)})"
    if isinstance(node, FunctionCall):
        arguments = ", ".join(expression_text(a) for a in node.arguments)
        return f"{node.name}({arguments})"
    if isinstance(node, UnaryOp):
        operand = expression_text(node.operand)
        if isinstance(node.operand, BinaryOp):
            operand = f"({operand})"
        return f"{symbols.get(node.operator, node.operator)}{operand}"
    if isinstance(node, Index):
        return f"{expression_text(node.array)}[{expression_text(node.index)}]"
    if isinstance(node, MethodCall):
        arguments = ", ".join(expression_text(a) for a in node.arguments)
        return f"{expression_text(node.object)}.{node.name}({arguments})"
    if isinstance(node, ArrayLiteral):
        return "[" + ", ".join(expression_text(e) for e in node.elements) + "]"
    if isinstance(node, NewArray):
        return f"new {type_name(node.element_type)}[{expression_text(node.size)}]"
    if isinstance(node, BinaryOp):
        left = expression_text(node.left)
        right = expression_text(node.right)
        if isinstance(node.left, BinaryOp):
            left = f"({left})"
        if isinstance(node.right, BinaryOp):
            right = f"({right})"
        return f"{left} {symbols.get(node.operator, node.operator)} {right}"
    return "..."


def location(node):
    """(line, column, length) of a node's source text; length covers the first line."""
    span = getattr(node, "span", None)
    if span is None:
        return (node.line, node.column, 1)
    line, column, end_line, end_column = span
    if end_line != line:
        return (line, column, 10**6)
    return (line, column, max(1, end_column - column))


def bool_help(type_token, node, keyword=None):
    """How to turn a non-bool into a bool, e.g. for an `if` condition."""
    text = expression_text(node)
    comparisons = {
        "INT_TYPE": f"{text} != 0",
        "FLOAT_TYPE": f"{text} != 0.0",
        "STRING_TYPE": f'{text} != ""',
    }
    if type_token not in comparisons:
        return None
    if keyword:
        return f"compare it to get a bool, for example `{keyword} ({comparisons[type_token]})`"
    return f"compare it to get a bool, for example `{comparisons[type_token]}`"


def mismatch_help(expected, actual, node, example_prefix=""):
    """A concrete fix for a value of type `actual` where `expected` is needed."""
    if actual == NULL_TYPE:
        return "`null` means \"no object\": it can only be stored where a class type such as `Point` is expected"
    if expected == C_PTR_TYPE:
        return ("a `c.ptr` is a C pointer: it comes from a C function or `c.box()`; "
                "`null` is the NULL pointer")
    if is_class_type(actual) and not is_class_type(expected):
        return None
    literal = node if isinstance(node, Literal) else None
    value = literal.value if literal else None
    if literal:
        if expected == "FLOAT_TYPE" and actual == "INT_TYPE":
            return f"write `{value}.0` to make it a float"
        if expected == "INT_TYPE" and actual == "FLOAT_TYPE":
            whole = value.split(".")[0] or "0"
            return f"write `{whole}`; Gexo does not turn floats into ints automatically"
        if expected in ("INT_TYPE", "FLOAT_TYPE") and actual == "STRING_TYPE":
            if value.strip().replace(".", "", 1).lstrip("-").isdigit():
                return f"remove the quotes: `{value.strip()}`"
        if expected == "STRING_TYPE" and actual in ("INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE"):
            return f'put it in quotes: `"{value}"`'
        if expected == "BOOL_TYPE" and actual == "STRING_TYPE" and value in ("true", "false"):
            return f"remove the quotes: `{value}`"
        if expected == "BOOL_TYPE" and actual == "INT_TYPE" and value in ("0", "1"):
            return "use `true` or `false`"
        if expected == "CHAR_TYPE" and actual == "STRING_TYPE" and len(value) == 1:
            return f"a char uses single quotes: `{char_source(value)}`"
        if expected == "STRING_TYPE" and actual == "CHAR_TYPE" and value.isprintable() and value not in '"\\':
            return f'a string uses double quotes: `"{value}"`'
    if expected == "INT_TYPE" and actual == "CHAR_TYPE":
        return f"write `int({expression_text(node)})` to get the character's code"
    if expected == "CHAR_TYPE" and actual == "INT_TYPE":
        return f"write `char({expression_text(node)})` to turn a code into a char"
    if expected == "STRING_TYPE" and actual == "CHAR_TYPE":
        return f'write `"" + {expression_text(node)}` to make a string from a char'
    if expected == "BOOL_TYPE":
        help = bool_help(actual, node)
        if help:
            return help
    if {expected, actual} == {"INT_TYPE", "FLOAT_TYPE"}:
        return (
            f"Gexo does not convert between int and float automatically; "
            f"use {a_type(expected)} value here"
        )
    if expected == "STRING_TYPE" and actual in numeric_types:
        return "Gexo does not turn numbers into strings automatically; use a string here"
    if expected in sample_values:
        return (
            f"use {a_type(expected)} value, for example "
            f"`{example_prefix}{sample_values[expected]}{';' if example_prefix else ''}`"
        )
    return None


class SemanticError(Exception):
    pass


class SemanticAnalyzer(PySemantic, CSemantic):
    def __init__(self, path=None):
        # `path`: the file being checked; `import utils;` looks next to it
        # (without one: in the current folder).
        self.path = path
        self.main_module = None
        # The module whose code is being checked (compiler/modules.py).
        self.module = None
        self.functions = {}
        self.global_variables = {}
        self.scopes = []
        self.current_function_return_type = None
        # Positions for messages, kept apart from the tables above (they are printed).
        self.function_nodes = {}
        self.global_positions = {}
        self.scope_positions = []
        self.current_function = None
        self.declarations = []
        # How many loops the statement being checked is inside (in this function).
        self.loop_depth = 0
        # Classes by full name (`Point`, `lib.shapes.Circle`): see register_classes.
        self.classes = {}
        # The class whose method (or constructor) is being checked.
        self.current_class = None

    # ---------------------------------------------------------------- helpers

    def error(self, message, where=None, label=None, help=None, notes=None):
        if where is None:
            return SemanticError(message)
        if not isinstance(where, tuple):
            where = location(where)
        line, column, length = where
        if line is None:
            return SemanticError(message)
        return make_error(
            SemanticError,
            Diagnostic("semantic", message, line, column, length, label, help, notes),
        )

    def signature_note(self, name, message=None):
        node = self.function_nodes.get(name)
        c_note = self.c_signature_note(node, name) if node is not None else None
        if c_note is not None:
            return c_note
        if node is None or not hasattr(node, "signature_span"):
            return []
        line, column, end_line, end_column = node.signature_span
        length = end_column - column if end_line == line else 10**6
        return [Note(message or f"`{name}` is defined here", line, column, length,
                     file=self.note_file(node))]

    def note_file(self, node):
        """Note.file for a note on `node`: set when `node` is in another file
        (module) than the code being checked."""
        origin = getattr(node, "origin", None)
        if origin is None or origin is self.module:
            return None
        return MAIN_FILE if origin is self.main_module else origin.display

    def name_position(self, node):
        line = getattr(node, "name_line", node.line)
        column = getattr(node, "name_column", node.column)
        return (line, column, len(getattr(node, "local_name", node.name)))

    def collect_declarations(self, statements, function):
        """Every variable declaration in the program, for "declared later" hints."""
        for node in statements:
            if isinstance(node, VariableDeclaration):
                node.declared_in = self.module
                self.declarations.append((node, function))
            elif isinstance(node, FunctionDef):
                self.collect_declarations(node.body, node.name)
            elif isinstance(node, ClassDef):
                for member in self.members(node):
                    self.collect_declarations(member.body, member.name)
            elif isinstance(node, If):
                self.collect_declarations(node.body, function)
                if node.else_body is not None:
                    self.collect_declarations(node.else_body, function)
            elif isinstance(node, (While, ForEach)):
                self.collect_declarations(node.body, function)
            elif isinstance(node, For):
                self.collect_declarations([node.init], function)
                self.collect_declarations(node.body, function)

    def visible_variable_names(self):
        names = []
        prefix = self.module.prefix if self.module else ""
        for key in self.global_variables:
            if key.startswith(prefix) and "." not in key[len(prefix):]:
                names.append(key[len(prefix):])
        if self.module is not None:
            for alias, target in self.module.imports.items():
                for key in self.global_variables:
                    if key.startswith(target.prefix) and "." not in key[len(target.prefix):]:
                        names.append(alias + "." + key[len(target.prefix):])
        for scope in self.scopes:
            names.extend(scope)
        if self.current_class is not None:
            names.extend(self.classes[self.current_class]["fields"])
        return names

    @staticmethod
    def members(node):
        """The constructor (if any) and the methods of a ClassDef."""
        return ([node.constructor] if node.constructor is not None else []) + list(node.methods)

    # ------------------------------------------------------------ the checks

    def analyze(self, program):
        if not isinstance(program, Program):
            raise SemanticError("Expected a Program AST node")
        try:
            from compiler.modules import resolve_imports
        except ImportError:
            from modules import resolve_imports
        self.main_module = resolve_imports(program, self.path)
        for statement in program.statements:
            self.module = getattr(statement, "origin", self.main_module)
            self.collect_declarations([statement], None)
        with self.in_module():
            self.register_classes(program)
        self.resolve_program_types(program)
        with self.in_module():
            self.register_functions(program)
        for statement in program.statements:
            self.module = getattr(statement, "origin", self.main_module)
            with self.in_module():
                self.check_statement(statement)
        self.erase_c_types(program)  # `c.ptr` is an int from here on

    def in_module(self):
        """Marks an error raised in an imported module with its file."""
        analyzer = self

        class Marker:
            def __enter__(self):
                return self

            def __exit__(self, kind, error, traceback):
                module = analyzer.module
                if (error is not None and isinstance(error, (SyntaxError, SemanticError))
                        and module is not None and module is not analyzer.main_module
                        and not hasattr(error, "path")):
                    error.path = module.display
                return False

        return Marker()

    def parameter_types(self, statement, what=None):
        """The parameter types of a function, method or constructor (an
        error for two parameters with the same name)."""
        seen_names = []
        parameter_types = []
        positions = getattr(statement, "parameter_positions", None)
        for index, param in enumerate(statement.parameters):
            if param["name"] in seen_names:
                where = (statement.line, statement.column, 1)
                notes = []
                if positions:
                    where = positions[index]
                    first = positions[seen_names.index(param["name"])]
                    notes = [Note("first used here", *first)]
                raise self.error(
                    f"duplicate parameter `{param['name']}` in `{what or statement.name}`",
                    where,
                    "used again here",
                    "every parameter needs its own name",
                    notes,
                )
            seen_names.append(param["name"])
            parameter_types.append(param["type"])
        return parameter_types

    def register_functions(self, program):
        for statement in program.statements:
            self.module = getattr(statement, "origin", self.main_module)
            if isinstance(statement, ClassDef):
                self.register_class_members(statement)
            if isinstance(statement, FunctionDef):
                if statement.name in self.functions:
                    first = self.function_nodes[statement.name]
                    raise self.error(
                        f"function `{statement.name}` is already defined",
                        self.name_position(statement),
                        "defined again here",
                        "rename one of them; Gexo has no overloading "
                        "(two functions cannot share a name)",
                        [Note("first defined here", *self.name_position(first))],
                    )
                parameter_types = self.parameter_types(statement)
                self.functions[statement.name] = {
                    "param_types": parameter_types,
                    "return_type": statement.return_type,
                }
                self.function_nodes[statement.name] = statement

    # ---------------------------------------------------------------- classes

    def register_classes(self, program):
        """Every class's full name, before any type is looked at (a class
        can be used above its declaration, and in itself)."""
        for statement in program.statements:
            self.module = getattr(statement, "origin", self.main_module)
            if not isinstance(statement, ClassDef):
                continue
            if statement.name in self.classes:
                first = self.classes[statement.name]["node"]
                raise self.error(
                    f"class `{self.local_class_name(statement.name)}` is already defined",
                    self.name_position(statement),
                    "defined again here",
                    "rename one of them",
                    [Note("first defined here", *self.name_position(first))],
                )
            self.classes[statement.name] = {
                "node": statement,
                "fields": {},
                "field_nodes": {},
                "methods": {},
                "constructor": None,
            }

    def register_class_members(self, node):
        info = self.classes[node.name]
        shown = self.local_class_name(node.name)
        for field in node.fields:
            if field.name in info["fields"]:
                first = info["field_nodes"][field.name]
                raise self.error(
                    f"the class `{shown}` already has a field `{field.name}`",
                    self.name_position(field),
                    "declared again here",
                    "every field needs its own name",
                    [Note("first declared here", *self.name_position(first))],
                )
            info["fields"][field.name] = field.type
            info["field_nodes"][field.name] = field
        if node.constructor is not None:
            constructor = node.constructor
            info["constructor"] = {
                "param_types": self.parameter_types(constructor, f"the constructor of `{shown}`"),
                "node": constructor,
            }
            self.function_nodes[constructor.name] = constructor
        for method in node.methods:
            member = method.member_name
            where = self.name_position(method)
            if member in info["methods"]:
                first = info["methods"][member]["node"]
                raise self.error(
                    f"the class `{shown}` already has a method `{member}`",
                    where,
                    "defined again here",
                    "rename one of them; Gexo has no overloading "
                    "(two methods cannot share a name)",
                    [Note("first defined here", *self.name_position(first))],
                )
            if member in info["fields"]:
                raise self.error(
                    f"the class `{shown}` has a field and a method both called `{member}`",
                    where,
                    "a method with a field's name",
                    "rename the method or the field",
                    [Note("the field is declared here", *self.name_position(info["field_nodes"][member]))],
                )
            if method.name in self.functions:
                raise self.error(
                    f"the method `{shown}.{member}` has the same full name as a function of the "
                    f"module `{shown}`",
                    where,
                    "name clash",
                    "rename the class, the method or the module",
                )
            info["methods"][member] = {
                "param_types": self.parameter_types(method, f"{shown}.{member}"),
                "return_type": method.return_type,
                "node": method,
            }
            self.function_nodes[method.name] = method

    def local_class_name(self, key):
        """How a class is named in messages: `Point`, or `shapes.Circle`
        for a class of an imported module (as the code names it)."""
        info = self.classes.get(key)
        node = info["node"] if info else None
        local = getattr(node, "local_name", None)
        if local is None:
            return key
        origin = getattr(node, "origin", None)
        if origin is self.module:
            return local
        return f"{origin.name.split('.')[-1]}.{local}" if origin is not None else key

    def class_text(self, type_):
        """A type as written in messages, with module classes shortened."""
        base = base_type(type_)
        if base in self.classes:
            return self.local_class_name(base) + type_[len(base):]
        return type_name(type_)

    def resolve_program_types(self, program):
        """Gives every type written in the program its full name: `Point`
        in the module `lib.shapes` (or `shapes.Point` in a file that
        imports it) becomes `lib.shapes.Point`. Unknown types are errors."""
        if getattr(program, "types_resolved", False):
            return
        for statement in program.statements:
            self.module = getattr(statement, "origin", self.main_module)
            with self.in_module():
                self.resolve_types_in(statement)
        program.types_resolved = True

    def resolve_types_in(self, node):
        if isinstance(node, list):
            for item in node:
                self.resolve_types_in(item)
            return
        if not isinstance(node, ASTNode):
            return
        if isinstance(node, (VariableDeclaration, ForEach)):
            node.type = self.full_type(node.type, getattr(node, "type_position", None) or location(node))
        elif isinstance(node, FunctionDef):
            for param in node.parameters:
                param["type"] = self.full_type(param["type"], param.get("type_position") or location(node))
            node.return_type = self.full_type(node.return_type,
                                              getattr(node, "return_type_position", None) or location(node))
        elif isinstance(node, NewArray):
            node.element_type = self.full_type(node.element_type,
                                               getattr(node, "type_position", None) or location(node))
        elif isinstance(node, NewObject):
            node.class_name = self.class_key(node.class_name,
                                             getattr(node, "type_position", None) or location(node))
        for name, value in vars(node).items():
            if name != "origin" and isinstance(value, (list, ASTNode)):
                self.resolve_types_in(value)

    def full_type(self, type_, where):
        base = base_type(type_)
        if base == "c.ptr":
            return C_PTR_TYPE + type_[len(base):]
        if base in BASE_NAMES:
            return type_
        return self.class_key(base, where) + type_[len(base):]

    def visible_class_names(self):
        prefix = self.module.prefix if self.module else ""
        names = [k[len(prefix):] for k in self.classes
                 if k.startswith(prefix) and "." not in k[len(prefix):]]
        if self.module is not None:
            for alias, target in self.module.imports.items():
                names += [alias + "." + k[len(target.prefix):] for k in self.classes
                          if k.startswith(target.prefix) and "." not in k[len(target.prefix):]]
        return names

    def class_key(self, name, where):
        """The full name of the class `name` as the current module writes it."""
        if not isinstance(where, tuple):
            where = location(where)
        where = (where[0], where[1], len(name))
        if "." in name:
            alias, member = name.split(".", 1)
            target = self.module.imports.get(alias) if self.module is not None else None
            if target is None:
                help = f"add `import {alias};` at the top of the file"
                raise self.error(f"cannot find module `{alias}`", (where[0], where[1], len(alias)),
                                 "not imported", help)
            key = target.prefix + member
            if key in self.classes:
                return key
            members = [k[len(target.prefix):] for k in self.classes
                       if k.startswith(target.prefix) and "." not in k[len(target.prefix):]]
            suggestion = closest_name(member, members)
            if suggestion is not None:
                help = f"did you mean `{alias}.{suggestion}`?"
            elif members:
                help = f"the module `{alias}` has: " + ", ".join(f"`{m}`" for m in sorted(members))
            else:
                help = f"the module `{alias}` has no classes"
            raise self.error(f"the module `{alias}` has no class `{member}`", where, "not found", help)
        key = self.global_key(name)
        if key in self.classes:
            return key
        try:
            from compiler.parser import foreign_type_names
        except ImportError:
            from parser import foreign_type_names
        if name in foreign_type_names:
            help = f"write `{foreign_type_names[name]}`"
        else:
            visible = self.visible_class_names()
            in_modules = [n for n in visible if n.split(".")[-1] == name]
            suggestion = closest_name(name, visible)
            if in_modules:
                help = (f"did you mean `{in_modules[0]}`? A module's classes are used with the "
                        "module's name in front")
            elif suggestion is not None:
                help = f"did you mean `{suggestion}`?"
            else:
                help = ("Gexo's types are `int`, `float`, `string`, `char`, `bool`, arrays and "
                        f"classes; declare one with `class {name} {{ ... }}`")
        raise self.error(f"unknown type `{name}`", where, "not a type", help)

    def compatible(self, expected, actual):
        """True if a value of type `actual` can go where `expected` is
        needed: the same type, or `null` for a class type."""
        return expected == actual or (actual == NULL_TYPE and (is_class_type(expected) or expected in (PY_TYPE, C_PTR_TYPE)))

    def this_field(self, name):
        """The type of the field `name` of the current class (a bare field
        name inside a method), or None."""
        if self.current_class is None or "." in name:
            return None
        return self.classes[self.current_class]["fields"].get(name)

    def check_class(self, node):
        info = self.classes[node.name]
        outer = (self.current_class, self.current_function, self.scopes, self.scope_positions)
        self.current_class = node.name
        # Field initializers run in the constructor, before its body.
        self.current_function = node.name + ".new"
        self.scopes = [{}]
        self.scope_positions = [{}]
        for field in node.fields:
            if field.value is None:
                continue
            value_type = self.py_fit(field, "value", field.type)
            if not self.compatible(field.type, value_type):
                raise self.error(
                    f"mismatched types: the field `{field.name}` is declared as "
                    f"{self.class_text(field.type)}, but the value is {a_type(value_type)}",
                    field.value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(field.type, value_type, field.value,
                                  f"{type_name(field.type)} {field.name} = "),
                )
        self.current_class, self.current_function, self.scopes, self.scope_positions = outer
        self.current_class = node.name
        for member in self.members(node):
            self.check_function_def(member)
        self.current_class = outer[0]
        del info

    def check_this(self, node):
        if self.current_class is None:
            raise self.error(
                "`this` can only be used inside a method or a constructor",
                (node.line, node.column, 4),
                "not inside a class",
                "`this` is the object a method runs for; outside a class, use a variable",
            )
        return self.current_class

    def check_dotted_object(self, obj, member):
        """`name.member` where `name` is not a variable: a module that was
        not imported, or a class used like an object."""
        if not isinstance(obj, Identifier) or "." in obj.name or self.is_variable_name(obj.name):
            return
        if self.global_key(obj.name) in self.classes:
            raise self.error(
                f"`{obj.name}` is a class, not an object",
                (obj.line, obj.column, len(obj.name)),
                "a class",
                f"fields and methods belong to objects: make one with `new {obj.name}(...)` "
                "and use that (Gexo has no static members yet)",
            )
        self.module_member(f"{obj.name}.{member}", obj)

    def object_class(self, node, object_type, what):
        """The class of an object whose `what` (a field or method) is used."""
        if is_class_type(object_type):
            return object_type
        name = node.name
        where = (node.line, node.column, len(name))
        if object_type == NULL_TYPE:
            raise self.error(f"`null` has no {what}s", node.object, "this is `null`")
        if is_array(object_type):
            help = "arrays have the methods `push(value)` and `pop()`"
            if name in ("length", "size", "len", "count"):
                help = f"the length of an array is `len({expression_text(node.object)})`"
            raise self.error(f"arrays have no {what} `{name}`", where, "not found", help)
        if object_type == "STRING_TYPE" and isinstance(node.object, Identifier):
            alias = node.object.name
            raise self.error(
                f"`{alias}` is a variable, and Gexo has no `.` member access",
                (node.object.line, node.object.column, len(alias)),
                f"this is {a_type(object_type)}",
                f"functions are called with the value as an argument, for example "
                f"`strings.len({alias})` after `import strings;`",
            )
        raise self.error(
            f"{a_type(object_type)} has no {what}s; only objects of a class have them",
            node.object,
            f"this is {a_type(object_type)}",
        )

    def check_field_access(self, node):
        self.check_dotted_object(node.object, node.name)
        object_type = self.check_expression(node.object)
        if object_type == PY_TYPE:
            return self.check_py_attribute(node)
        key = self.object_class(node, object_type, "field")
        info = self.classes[key]
        if node.name not in info["fields"]:
            where = (node.line, node.column, len(node.name))
            shown = self.local_class_name(key)
            if node.name in info["methods"]:
                raise self.error(
                    f"`{node.name}` is a method of `{shown}`, not a field",
                    where,
                    "a method",
                    f"call it with parentheses: `{expression_text(node)}(...)`",
                )
            suggestion = closest_name(node.name, list(info["fields"]))
            if suggestion is not None:
                help = f"did you mean `{suggestion}`?"
            elif info["fields"]:
                help = f"the fields of `{shown}` are " + ", ".join(f"`{f}`" for f in info["fields"])
            else:
                help = f"`{shown}` has no fields"
            raise self.error(f"the class `{shown}` has no field `{node.name}`", where, "unknown field", help)
        node.class_key = key
        return info["fields"][node.name]

    def check_call_arguments(self, node, shown, call_text, key, parameter_types, definition):
        """Checks the number and the types of a call's arguments. `shown`
        names what is called in messages, `call_text` starts the example
        call, `key` is its entry in function_nodes."""
        if len(node.arguments) != len(parameter_types):
            expected = len(parameter_types)
            given = len(node.arguments)
            plural = "argument" if expected == 1 else "arguments"
            names = ", ".join(p["name"] for p in definition.parameters) if definition else ""
            raise self.error(
                f"{shown} expects {expected} {plural}, but {given} "
                f"{'was' if given == 1 else 'were'} given",
                node,
                f"{given} given here",
                f"call it like `{call_text}({names})`",
                self.signature_note(key) if definition else [],
            )
        positions = getattr(definition, "parameter_positions", None)
        for index, (argument, expected_type) in enumerate(zip(node.arguments, parameter_types)):
            actual_type = self.py_fit_item(node.arguments, index, expected_type)
            argument = node.arguments[index]
            if not self.compatible(expected_type, actual_type):
                parameter = definition.parameters[index]["name"]
                notes = []
                if positions:
                    notes = [Note(
                        f"parameter `{parameter}` is declared as {self.class_text(expected_type)} here",
                        *positions[index],
                        file=self.note_file(definition),
                    )]
                raise self.error(
                    f"mismatched types: {shown} expects {a_type(expected_type)} "
                    f"for `{parameter}`, but got {a_type(actual_type)}",
                    argument,
                    f"this is {a_type(actual_type)}",
                    mismatch_help(expected_type, actual_type, argument),
                    notes,
                )

    def check_new_object(self, node):
        key = node.class_name
        info = self.classes[key]
        shown = self.local_class_name(key)
        constructor = info["constructor"]
        if constructor is None:
            if node.arguments:
                raise self.error(
                    f"`new {shown}(...)` takes no arguments: the class `{shown}` has no constructor",
                    node,
                    f"{len(node.arguments)} given here",
                    f"write `new {shown}()` and set the fields afterwards, or add a constructor "
                    f"to the class: `{shown}(...) {{ ... }}`",
                    [Note(f"`{shown}` is declared here", *self.name_position(info["node"]),
                          file=self.note_file(info["node"]))],
                )
            return key
        definition = constructor["node"]
        self.check_call_arguments(node, f"the constructor of `{shown}`", f"new {shown}", definition.name,
                                  constructor["param_types"], definition)
        return key

    def check_object_method(self, node, key, allow_void):
        """`p.move(1)` (or `move(1)` inside a method of the same class)."""
        info = self.classes[key]
        shown = self.local_class_name(key)
        method = info["methods"].get(node.name)
        where = (node.line, node.column, len(node.name))
        if method is None:
            if node.name in info["fields"]:
                raise self.error(
                    f"`{node.name}` is a field of `{shown}`, not a method",
                    where,
                    "a field",
                    "use it without parentheses",
                )
            suggestion = closest_name(node.name, list(info["methods"]))
            if suggestion is not None:
                help = f"did you mean `{suggestion}`?"
            elif info["methods"]:
                help = f"the methods of `{shown}` are " + ", ".join(f"`{m}`" for m in info["methods"])
            else:
                help = f"`{shown}` has no methods"
            raise self.error(f"the class `{shown}` has no method `{node.name}`", where, "unknown method", help)
        definition = method["node"]
        if isinstance(node, MethodCall):
            call_text = f"{expression_text(node.object)}.{node.name}"
        else:
            call_text = node.name
        self.check_call_arguments(node, f"`{shown}.{node.name}`", call_text, definition.name,
                                  method["param_types"], definition)
        if method["return_type"] == "VOID_TYPE" and not allow_void:
            raise self.error(
                f"`{shown}.{node.name}` returns nothing (void), so it cannot be used as a value",
                node,
                "this call has no value",
                f"call it as a statement on its own line: `{expression_text(node)};`, "
                "or give the method a return type",
                self.signature_note(definition.name),
            )
        node.method_key = definition.name
        node.class_key = key
        return method["return_type"]

    def check_field_assignment(self, node):
        field_type = self.check_field_access(node.target)
        target_text = expression_text(node.target)
        self.py_no_update(node.target)
        value_type = self.py_fit(node, "value", field_type if node.operator == "EQUALS" else None)
        self.check_value_update(node, field_type, value_type, target_text)

    def check_value_update(self, node, target_type, value_type, target_text):
        """`target = value`, `target += value` and the like, for an element
        or a field."""
        symbol = symbols.get(node.operator, node.operator)
        if node.operator == "EQUALS":
            if not self.compatible(target_type, value_type):
                raise self.error(
                    f"mismatched types: cannot assign {a_type(value_type)} to `{target_text}`, "
                    f"which is {a_type(target_type)}",
                    node.value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(target_type, value_type, node.value, f"{target_text} = "),
                )
            return
        if node.operator == "PLUS_EQUALS" and target_type == "STRING_TYPE" and value_type in ("STRING_TYPE", "CHAR_TYPE"):
            return
        if target_type not in numeric_types:
            raise self.error(
                f"`{symbol}` only works on numbers, but `{target_text}` is {a_type(target_type)}",
                getattr(node, "operator_position", location(node)),
                f"`{target_text}` is {a_type(target_type)}",
                "`+=` also joins strings; `-=`, `*=` and `/=` need an int or a float",
            )
        if value_type != target_type:
            raise self.error(
                f"mismatched types: `{target_text}` is {a_type(target_type)}, but this is {a_type(value_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help(target_type, value_type, node.value, f"{target_text} {symbol} "),
            )

    def check_field_increment(self, node):
        field_type = self.check_field_access(node.target)
        if field_type not in numeric_types:
            symbol = symbols.get(node.operator, node.operator)
            target_text = expression_text(node.target)
            raise self.error(
                f"`{symbol}` only works on int and float, but `{target_text}` is {a_type(field_type)}",
                node,
                f"`{target_text}` is {a_type(field_type)}",
            )


    def check_block(self, body):
        self.scopes.append({})
        self.scope_positions.append({})
        for inner in body:
            self.check_statement(inner)
        self.scopes.pop()
        self.scope_positions.pop()

    def lookup_variable(self, name, node, where=None, assigned_value=None):
        if getattr(node, "resolved_name", None) == name and name in self.global_variables:
            return self.global_variables[name]
        if "." in name:
            target, member = self.module_member(name, node)
            key = target.prefix + member
            if key not in self.global_variables:
                raise self.unknown_member_error(name, node, target, member, "variable")
            self.resolve(node, name, key)
            return self.global_variables[key]
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        field_type = self.this_field(name)
        if field_type is not None:
            # A bare field name inside a method: `x` is `this.x`.
            if node is not None:
                node.field_of = self.current_class
            return field_type
        key = self.global_key(name)
        if key in self.global_variables:
            self.resolve(node, name, key)
            return self.global_variables[key]
        raise self.unknown_variable_error(name, node, where, assigned_value)

    # ------------------------------------------------------------- modules

    def global_key(self, name):
        """The full name of a global or function of the current module
        (`add` in the module `lib.utils` is `lib.utils.add`)."""
        return self.module.prefix + name if self.module is not None else name

    def resolve(self, node, name, key):
        """Gives a use of a name its full name, for the code generator."""
        if node is not None and getattr(node, "name", None) == name:
            node.name = key
            node.resolved_name = key

    def is_variable_name(self, name):
        return (name in self.global_variables or any(name in scope for scope in self.scopes)
                or self.global_key(name) in self.global_variables
                or self.this_field(name) is not None)

    def module_member(self, name, node):
        """For `module.member`: the imported module and the member's name."""
        alias, member = name.split(".", 1)
        target = self.module.imports.get(alias) if self.module is not None else None
        if target is not None:
            return target, member
        where = (node.line, node.column, len(alias))
        is_variable = alias in self.global_variables or any(alias in scope for scope in self.scopes) \
            or self.global_key(alias) in self.global_variables
        try:
            from compiler.modules import std_module_names
        except ImportError:
            from modules import std_module_names
        if is_variable:
            raise self.error(
                f"`{alias}` is a variable, and Gexo has no `.` member access",
                where,
                "a variable, not a module",
                "functions are called with the value as an argument, for example "
                f"`strings.len({alias})` after `import strings;`",
            )
        help = f"add `import {alias};` at the top of the file"
        if alias not in std_module_names():
            help += f" (the file {alias}.gx next to this one, or a standard module)"
        raise self.error(f"cannot find module `{alias}`", where, "not imported", help)

    def unknown_member_error(self, name, node, target, member, kind):
        alias = name.split(".", 1)[0]
        where = (node.line, node.column, len(name))
        key = target.prefix + member
        if kind == "variable" and key in self.functions:
            return self.error(
                f"`{name}` is a function, not a variable", where, "this is a function",
                f"call it with parentheses: `{name}(...)`",
            )
        if kind == "function" and key in self.global_variables:
            return self.error(
                f"`{name}` is a variable, not a function", where, "this is a variable",
                f"use it without parentheses: `{name}`",
            )
        table = self.functions if kind == "function" else self.global_variables
        members = [k[len(target.prefix):] for k in table
                   if k.startswith(target.prefix) and "." not in k[len(target.prefix):]]
        suggestion = closest_name(member, members)
        if suggestion is not None:
            help = f"did you mean `{alias}.{suggestion}`?"
        elif self.c_member_help(target, member):
            help = self.c_member_help(target, member)
        elif members:
            help = f"the module `{alias}` has: " + ", ".join(f"`{m}`" for m in sorted(members))
        else:
            help = f"the module `{alias}` has no {kind}s"
        return self.error(f"the module `{alias}` has no {kind} `{member}`", where, "not found", help)

    def unknown_variable_error(self, name, node, where, assigned_value):
        if where is None:
            where = (node.line, node.column, len(name))
        message = f"cannot find variable `{name}` in this scope"
        label = "not found"
        if name in ("True", "False", "TRUE", "FALSE"):
            return self.error(message, where, label, f"booleans are lowercase: `{name.lower()}`")
        if name in ("None", "NULL", "nil", "undefined", "nullptr", "Nothing"):
            return self.error(
                message, where, label,
                "Gexo writes \"no object\" as `null` (only for class types); "
                "other variables always hold a real value",
            )
        if self.global_key(name) in self.functions:
            return self.error(
                f"`{name}` is a function, not a variable",
                where,
                "this is a function",
                f"call it with parentheses: `{name}(...)`",
            )

        use = (where[0], where[1])
        same_function = [
            decl for decl, function in self.declarations
            if decl.name == name and function == self.current_function
            and getattr(decl, "declared_in", None) is self.module
        ]
        later = [d for d in same_function if self.name_position(d)[:2] > use]
        earlier = [d for d in same_function if self.name_position(d)[:2] < use]
        if later:
            decl = later[0]
            return self.error(
                f"variable `{name}` is used before it is declared",
                where,
                "used here",
                "move the declaration above this line",
                [Note(f"`{name}` is declared here, later", *self.name_position(decl))],
            )
        if earlier:
            decl = earlier[-1]
            return self.error(
                message,
                where,
                label,
                f"declare `{name}` before that block (outside its `{{ }}`) "
                "to use it here",
                [Note(
                    f"`{name}` was declared here, inside a block that has already ended",
                    *self.name_position(decl),
                )],
            )
        elsewhere = [
            (decl, function) for decl, function in self.declarations
            if decl.name == name and function != self.current_function and function
            and getattr(decl, "declared_in", None) is self.module
        ]
        if elsewhere and self.current_function is not None:
            decl, function = elsewhere[0]
            return self.error(
                message,
                where,
                label,
                "variables are local to their function; pass it as a parameter, "
                "or declare it at the top level with `global`",
                [Note(f"a `{name}` exists in the function `{function}`", *self.name_position(decl))],
            )

        suggestion = closest_name(name, self.visible_variable_names())
        if suggestion is not None:
            return self.error(message, where, label, f"did you mean `{suggestion}`?")
        if assigned_value is not None:
            try:
                value_type = self.check_expression(assigned_value)
            except SemanticError:
                value_type = None
            type_word = type_name(value_type) if value_type in sample_values else "int"
            return self.error(
                message,
                where,
                label,
                f"to create a new variable, give it a type: "
                f"`{type_word} {name} = {expression_text(assigned_value)};`",
            )
        return self.error(
            message, where, label, f"declare it first, for example `int {name} = 0;`"
        )

    def check_return_paths(self, body):
        for statement in body:
            if isinstance(statement, Return):
                return True
            elif isinstance(statement, If):
                if (
                    statement.else_body is not None
                    and self.check_return_paths(statement.body)
                    and self.check_return_paths(statement.else_body)
                ):
                    return True
        return False

    def check_function_call(self, node, allow_void):
        if (self.current_class is not None and "." not in node.name
                and getattr(node, "resolved_name", None) != node.name
                and node.name in self.classes[self.current_class]["methods"]):
            # `move(1)` inside a method: `this.move(1)`.
            node.method_of = self.current_class
            return self.check_object_method(node, self.current_class, allow_void)
        if getattr(node, "resolved_name", None) != node.name:
            node.written_length = len(node.name)  # for errors at C calls
            if "." in node.name:
                target, member = self.module_member(node.name, node)
                key = target.prefix + member
                if key not in self.functions:
                    raise self.unknown_member_error(node.name, node, target, member, "function")
                self.resolve(node, node.name, key)
            elif self.global_key(node.name) in self.functions:
                self.resolve(node, node.name, self.global_key(node.name))
        if node.name == "len" and "len" not in self.functions:
            return self.check_len(node)
        if node.name == "py" and "py" not in self.functions and not self.is_variable_name("py"):
            return self.check_py_from(node)
        if node.name not in self.functions and self.py_variable_call(node):
            return self.check_py_call(node, PY_TYPE)
        if node.name not in self.functions:
            where = (node.line, node.column, len(node.name))
            if self.global_key(node.name) in self.classes:
                raise self.error(
                    f"`{node.name}` is a class, not a function",
                    where,
                    "a class",
                    f"to make an object, write `new {expression_text(node)}`",
                )
            if node.name == "not":
                raise self.error(
                    "Gexo writes `not` as `!`", where, "use `!` here",
                    "write `!(...)`",
                )
            for scope in [self.global_variables] + self.scopes:
                if node.name in scope:
                    raise self.error(
                        f"`{node.name}` is a variable, not a function",
                        where,
                        "this is a variable",
                        f"use it without parentheses: `{node.name}`",
                    )
            prefix = self.module.prefix if self.module is not None else ""
            own = [k[len(prefix):] for k in self.functions
                   if k.startswith(prefix) and "." not in k[len(prefix):]]
            in_modules = []
            if self.module is not None:
                for alias, target in self.module.imports.items():
                    if target.prefix + node.name in self.functions:
                        in_modules.append(f"{alias}.{node.name}")
            suggestion = closest_name(node.name, own + builtin_functions)
            if in_modules:
                help = (f"did you mean `{in_modules[0]}`? A module's functions are "
                        "called with the module's name in front")
            elif suggestion is not None:
                help = f"did you mean `{suggestion}`?"
            else:
                help = (
                    "functions must be defined in this file, for example "
                    f"`int {node.name}(int a) {{ ... }}`"
                )
            raise self.error(
                f"cannot find function `{node.name}`", where, "not found", help
            )
        signature = self.functions[node.name]
        parameter_types = signature["param_types"]
        return_type = signature["return_type"]
        definition = self.function_nodes[node.name]
        self.check_c_call(node, definition)
        self.check_call_arguments(node, f"`{node.name}`", node.name, node.name, parameter_types, definition)

        if return_type == "VOID_TYPE" and not allow_void:
            raise self.error(
                f"`{node.name}` returns nothing (void), so it cannot be used as a value",
                node,
                "this call has no value",
                f"call it as a statement on its own line: `{expression_text(node)};`, "
                "or give the function a return type",
                self.signature_note(node.name),
            )

        return return_type

    def check_expression(self, node, allow_void=False, expected=None):
        """The type of an expression. `expected`: the type the value must
        have where it goes, if known (it gives `[]` its type)."""
        if isinstance(node, PyImport):
            return self.check_py_import(node)
        if isinstance(node, PyConvert):
            return node.target
        if isinstance(node, ArrayLiteral):
            return self.check_array_literal(node, expected)
        if isinstance(node, NewArray):
            return self.check_new_array(node)
        if isinstance(node, Index):
            return self.check_index(node)
        if isinstance(node, MethodCall):
            return self.check_method_call(node, allow_void)
        if isinstance(node, This):
            return self.check_this(node)
        if isinstance(node, FieldAccess):
            return self.check_field_access(node)
        if isinstance(node, NewObject):
            return self.check_new_object(node)

        if isinstance(node, Literal):
            return self.c_null(node, expected) or literal_to_type[node.type]

        if isinstance(node, Identifier):
            return self.lookup_variable(node.name, node)

        if isinstance(node, FunctionCall):
            return self.check_function_call(node, allow_void)

        if isinstance(node, Conversion):
            return self.check_conversion(node)

        if isinstance(node, UnaryOp):
            operand_type = self.check_expression(node.operand)
            if node.operator == "NOT":
                if operand_type != "BOOL_TYPE":
                    raise self.error(
                        f"`!` needs a bool, but this is {a_type(operand_type)}",
                        node.operand,
                        f"this is {a_type(operand_type)}",
                        bool_help(operand_type, node.operand),
                    )
                return "BOOL_TYPE"

            if node.operator == "MINUS":
                if operand_type not in numeric_types:
                    raise self.error(
                        f"`-` needs an int or a float, but this is {a_type(operand_type)}",
                        node.operand,
                        f"this is {a_type(operand_type)}",
                        "only numbers can be negated",
                    )
                return operand_type

            raise self.error(
                f"Unknown unary operator '{node.operator}'", node, "unknown operator"
            )

        if isinstance(node, BinaryOp):
            left_type = self.check_expression(node.left)
            right_type = self.check_expression(
                node.right, expected=left_type if is_array(left_type) else None
            )
            return self.check_binary(node, left_type, right_type)

        raise SemanticError(f"Unknown expression node: {node!r}")

    def check_conversion(self, node):
        value_type = self.check_expression(node.value)
        target = node.type
        if value_type == PY_TYPE:
            return self.check_py_conversion(node, value_type)
        if (target, value_type) in conversions:
            return target
        name = type_name(target)
        text = expression_text(node.value)
        if target == "STRING_TYPE" and value_type == "CHAR_TYPE":
            help = f'to make a string from a char, join it to one: `"" + {text}`'
        elif target == "STRING_TYPE":
            help = (
                "Gexo does not turn other values into strings yet; "
                "print the parts one after another instead"
            )
        elif {target, value_type} == {"INT_TYPE", "FLOAT_TYPE"}:
            help = "Gexo does not convert between int and float with `int(...)` or `float(...)` yet"
        else:
            help = "the conversions so far are `int(c)` for a char's code and `char(n)` for the char with code `n`"
        raise self.error(
            f"cannot convert {a_type(value_type)} to {a_type(target)} with `{name}(...)`",
            node,
            f"{name}({type_name(value_type)}) does not exist",
            help,
        )

    # ---------------------------------------------------------------- arrays

    def array_needed(self, node, array_type, what):
        """An error unless `array_type` is an array type."""
        if is_array(array_type):
            return
        raise self.error(
            f"{what} needs an array, but `{expression_text(node)}` is {a_type(array_type)}",
            node,
            f"this is {a_type(array_type)}",
            "make an array with `[1, 2, 3]` or `new int[size]`",
        )

    def int_needed(self, node, what):
        index_type = self.check_expression(node)
        if index_type != "INT_TYPE":
            raise self.error(
                f"{what} must be an int, but this is {a_type(index_type)}",
                node,
                f"this is {a_type(index_type)}",
                mismatch_help("INT_TYPE", index_type, node),
            )

    def check_array_literal(self, node, expected):
        element = element_type(expected) if is_array(expected) else None
        if not node.elements and element is None:
            raise self.error(
                "cannot tell the type of an empty array `[]` here",
                node,
                "type unknown",
                "store it in a variable first, for example `int[] values = [];`",
            )
        for index, item in enumerate(node.elements):
            item_type = self.check_expression(item, expected=element)
            if element is None:
                element = item_type
                if element == "VOID_TYPE":
                    raise self.error("an array cannot hold nothing (void)", item, "no value")
                if element == NULL_TYPE:
                    raise self.error(
                        "cannot tell the type of this array: its first element is `null`",
                        item,
                        "type unknown",
                        "store it in a variable first, for example `Point[] points = [null];`",
                    )
            elif not self.compatible(element, item_type):
                raise self.error(
                    f"mismatched types: the elements of this array are {type_name(element)}, "
                    f"but element {index + 1} is {a_type(item_type)}",
                    item,
                    f"this is {a_type(item_type)}",
                    mismatch_help(element, item_type, item),
                )
        node.resolved_type = array_of(element)
        return node.resolved_type

    def check_new_array(self, node):
        self.int_needed(node.size, "the size of an array")
        return array_of(node.element_type)

    def check_index(self, node):
        array_type = self.check_expression(node.array)
        if array_type == PY_TYPE:
            return self.check_py_index(node)
        self.array_needed(node.array, array_type, "`[...]`")
        self.int_needed(node.index, "an array index")
        return element_type(array_type)

    def check_len(self, node):
        where = (node.line, node.column, 3)
        if len(node.arguments) != 1:
            raise self.error(
                f"`len` expects 1 argument, but {len(node.arguments)} were given",
                node,
                f"{len(node.arguments)} given here",
                "call it like `len(values)`",
            )
        argument = node.arguments[0]
        argument_type = self.check_expression(argument)
        if argument_type == PY_TYPE:
            return self.check_py_len(node)
        if not is_array(argument_type):
            help = "`len(values)` is the number of elements of the array `values`"
            if argument_type == "STRING_TYPE":
                help = ("the length of a string is `strings.len(text)`, "
                        "after `import strings;`")
            raise self.error(
                f"`len` needs an array, but this is {a_type(argument_type)}",
                argument,
                f"this is {a_type(argument_type)}",
                help,
            )
        del where
        return "INT_TYPE"

    def check_method_call(self, node, allow_void):
        name_where = (node.line, node.column, len(node.name))
        # `strings.upper(s)` without `import strings;`, `Point.make()`.
        self.check_dotted_object(node.object, node.name)
        array_type = self.check_expression(node.object)
        if array_type == PY_TYPE:
            return self.check_py_method(node)
        if is_class_type(array_type):
            return self.check_object_method(node, array_type, allow_void)
        if array_type == NULL_TYPE:
            raise self.error("`null` has no methods", node.object, "this is `null`")
        if array_type == "STRING_TYPE" and isinstance(node.object, Identifier):
            alias = node.object.name
            help = (f"functions are called with the value as an argument, for example "
                    f"`strings.{node.name}({alias})` after `import strings;`")
            raise self.error(
                f"`{alias}` is a variable, and Gexo has no `.` member access",
                (node.object.line, node.object.column, len(alias)),
                f"this is {a_type(array_type)}",
                help,
            )
        if not is_array(array_type):
            raise self.error(
                f"{a_type(array_type)} has no methods; only arrays (`push`, `pop`) and "
                "objects of a class have them",
                node.object,
                f"this is {a_type(array_type)}",
            )
        element = element_type(array_type)
        if node.name not in array_methods:
            suggestion = closest_name(node.name, array_methods)
            help = f"did you mean `{suggestion}`?" if suggestion else "arrays have `push(value)` and `pop()`"
            if node.name in ("length", "size", "len", "count"):
                help = f"the length of an array is `len({expression_text(node.object)})`"
            raise self.error(f"arrays have no method `{node.name}`", name_where, "unknown method", help)
        expected_count = 1 if node.name == "push" else 0
        if len(node.arguments) != expected_count:
            example = "push(value)" if node.name == "push" else "pop()"
            raise self.error(
                f"`{node.name}` expects {expected_count} argument{'s' if expected_count != 1 else ''}, "
                f"but {len(node.arguments)} {'was' if len(node.arguments) == 1 else 'were'} given",
                node,
                f"{len(node.arguments)} given here",
                f"call it like `{expression_text(node.object)}.{example}`",
            )
        if node.name == "push":
            value = node.arguments[0]
            value_type = self.check_expression(value, expected=element)
            if not self.compatible(element, value_type):
                raise self.error(
                    f"mismatched types: `{expression_text(node.object)}` holds {type_name(element)} "
                    f"values, but this is {a_type(value_type)}",
                    value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(element, value_type, value),
                )
            if not allow_void:
                raise self.error(
                    "`push` gives nothing (void), so it cannot be used as a value",
                    node,
                    "this call has no value",
                    f"call it as a statement on its own line: `{expression_text(node)};`",
                )
            return "VOID_TYPE"
        return element

    def check_index_assignment(self, node):
        element = self.check_index(node.target)
        target_text = expression_text(node.target)
        self.py_no_update(node.target)
        value_type = self.py_fit(node, "value", element if node.operator == "EQUALS" else None)
        symbol = symbols.get(node.operator, node.operator)
        if node.operator == "EQUALS":
            if not self.compatible(element, value_type):
                raise self.error(
                    f"mismatched types: cannot assign {a_type(value_type)} to `{target_text}`, "
                    f"which is {a_type(element)}",
                    node.value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(element, value_type, node.value, f"{target_text} = "),
                )
            return
        if node.operator == "PLUS_EQUALS" and element == "STRING_TYPE" and value_type in ("STRING_TYPE", "CHAR_TYPE"):
            return
        if element not in numeric_types:
            raise self.error(
                f"`{symbol}` only works on numbers, but `{target_text}` is {a_type(element)}",
                getattr(node, "operator_position", location(node)),
                f"`{target_text}` is {a_type(element)}",
                "`+=` also joins strings; `-=`, `*=` and `/=` need an int or a float",
            )
        if value_type != element:
            raise self.error(
                f"mismatched types: `{target_text}` is {a_type(element)}, but this is {a_type(value_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help(element, value_type, node.value, f"{target_text} {symbol} "),
            )

    def check_index_increment(self, node):
        element = self.check_index(node.target)
        if element not in numeric_types:
            symbol = symbols.get(node.operator, node.operator)
            target_text = expression_text(node.target)
            raise self.error(
                f"`{symbol}` only works on int and float, but `{target_text}` is {a_type(element)}",
                node,
                f"`{target_text}` is {a_type(element)}",
            )

    def check_for_each(self, node):
        iterable_type = self.check_expression(node.iterable)
        if iterable_type == PY_TYPE:
            return self.check_py_for_each(node)
        self.array_needed(node.iterable, iterable_type, "a for-each loop")
        element = element_type(iterable_type)
        where = self.name_position(node)
        if node.type != element:
            raise self.error(
                f"mismatched types: `{expression_text(node.iterable)}` holds {type_name(element)} "
                f"values, but `{node.name}` is declared as {type_name(node.type)}",
                where,
                f"declared as {type_name(node.type)}",
                f"write `for ({type_name(element)} {node.name} : {expression_text(node.iterable)})`",
            )
        for scope in self.scopes:
            if node.name in scope:
                raise self.error(
                    f"variable `{node.name}` is already declared",
                    where,
                    "declared again here",
                    "pick another name for the loop variable",
                )
        self.scopes.append({node.name: node.type})
        self.scope_positions.append({node.name: where + ("the loop variable",)})
        self.loop_depth += 1
        self.check_block(node.body)
        self.loop_depth -= 1
        self.scopes.pop()
        self.scope_positions.pop()

    def check_binary(self, node, left_type, right_type):
        py_result = self.check_py_binary(node, left_type, right_type)
        if py_result is not None:
            return py_result
        symbol = symbols.get(node.operator, node.operator)
        label = f"{type_name(left_type)} {symbol} {type_name(right_type)}"
        left_text = expression_text(node.left)
        right_text = expression_text(node.right)

        if node.operator in math_operators:
            if node.operator == "PLUS" and (
                (left_type == "STRING_TYPE" and right_type in ("STRING_TYPE", "CHAR_TYPE"))
                or (left_type == "CHAR_TYPE" and right_type == "STRING_TYPE")
            ):
                return "STRING_TYPE"
            if left_type in numeric_types and right_type in numeric_types:
                if left_type == "FLOAT_TYPE" or right_type == "FLOAT_TYPE":
                    return "FLOAT_TYPE"
                return "INT_TYPE"
            if "CHAR_TYPE" in (left_type, right_type):
                if left_type == right_type == "CHAR_TYPE" and node.operator == "PLUS":
                    help = (
                        f'to join two chars into a string, start with a string: '
                        f'`"" + {left_text} + {right_text}`'
                    )
                elif left_type == "CHAR_TYPE" and right_type == "INT_TYPE":
                    help = (
                        f"a char is not a number; to move to another character, write "
                        f"`char(int({left_text}) {symbol} {right_text})`"
                    )
                else:
                    help = (
                        "a char is not a number; use `int(c)` for its code "
                        "(`+` joins a char to a string)"
                    )
            elif node.operator == "PLUS" and "STRING_TYPE" in (left_type, right_type):
                help = (
                    "Gexo does not turn other values into strings automatically; "
                    f"print the parts one after another: `print({left_text}); "
                    f"println({right_text});`"
                )
            elif left_type == "STRING_TYPE" and right_type == "STRING_TYPE":
                help = "the only math on strings is `+`, which joins them"
            else:
                help = "math works on int and float values (and `+` joins two strings)"
            left_words, right_words = a_type(left_type), a_type(right_type)
            phrases = {
                "PLUS": f"add {left_words} and {right_words}",
                "MINUS": f"subtract {right_words} from {left_words}",
                "STAR": f"multiply {left_words} by {right_words}",
                "SLASH": f"divide {left_words} by {right_words}",
                "PERCENT": f"use `%` on {left_words} and {right_words}",
            }
            raise self.error(
                f"mismatched types: cannot {phrases[node.operator]}",
                node,
                label,
                help,
            )

        if node.operator in ordering_operators:
            if left_type in numeric_types and right_type in numeric_types:
                return "BOOL_TYPE"
            if left_type == right_type == "CHAR_TYPE":
                return "BOOL_TYPE"
            help = f"`{symbol}` compares numbers and chars only"
            if {left_type, right_type} == {"INT_TYPE", "CHAR_TYPE"}:
                char_text = left_text if left_type == "CHAR_TYPE" else right_text
                help += f"; to compare a char's code with a number, use `int({char_text})`"
            if left_type == right_type:
                help += "; to check if two values are equal, use `==`"
            raise self.error(
                f"cannot compare {a_type(left_type)} and {a_type(right_type)} with `{symbol}`",
                node,
                label,
                help,
            )

        if node.operator in equality_operators:
            if C_PTR_TYPE in (left_type, right_type):
                left_type = self.c_null(node.left, right_type) or left_type
                right_type = self.c_null(node.right, left_type) or right_type
            if left_type == right_type or (
                left_type in numeric_types and right_type in numeric_types
            ) or self.compatible(left_type, right_type) or self.compatible(right_type, left_type):
                return "BOOL_TYPE"
            help = mismatch_help(left_type, right_type, node.right)
            if help is None or "for example" in help:
                help = mismatch_help(right_type, left_type, node.left)
            if help is None or "for example" in help:
                help = f"both sides of `{symbol}` must have the same type"
            raise self.error(
                f"mismatched types: cannot compare {a_type(left_type)} with "
                f"{a_type(right_type)} using `{symbol}`",
                node,
                label,
                help,
            )

        if node.operator in logic_operators:
            if left_type == "BOOL_TYPE" and right_type == "BOOL_TYPE":
                return "BOOL_TYPE"
            if left_type != "BOOL_TYPE":
                side, side_type, side_node = "left", left_type, node.left
            else:
                side, side_type, side_node = "right", right_type, node.right
            raise self.error(
                f"`{symbol}` needs a bool on both sides, but the {side} side is "
                f"{a_type(side_type)}",
                side_node,
                f"this is {a_type(side_type)}",
                bool_help(side_type, side_node),
            )

        raise self.error(
            f"Unknown binary operator '{node.operator}'", node, "unknown operator"
        )

    def check_condition(self, keyword, node):
        condition_type = self.check_expression(node.condition)
        if condition_type != "BOOL_TYPE":
            raise self.error(
                f"the `{keyword}` condition must be a bool, but this is "
                f"{a_type(condition_type)}",
                node.condition,
                f"this is {a_type(condition_type)}",
                bool_help(condition_type, node.condition, keyword),
            )

    def declared_at(self, name):
        for positions in reversed(self.scope_positions):
            if name in positions:
                return positions[name]
        return self.global_positions.get(name)

    def check_declaration(self, node):
        if node.value is not None:
            value_type = self.py_fit(node, "value", node.type)
            if not self.compatible(node.type, value_type):
                raise self.error(
                    f"mismatched types: `{node.name}` is declared as "
                    f"{type_name(node.type)}, but the value is {a_type(value_type)}",
                    node.value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(
                        node.type,
                        value_type,
                        node.value,
                        f"{type_name(node.type)} {node.name} = ",
                    ),
                )

        if node.is_global or not self.scopes:
            visible_scopes = [self.global_variables]
            visible_positions = [self.global_positions]
            key = self.global_key(node.name)
            if key != node.name and getattr(node, "resolved_name", None) != node.name:
                node.local_name = node.name
                node.name = key
                node.resolved_name = key
        else:
            visible_scopes = self.scopes
            visible_positions = self.scope_positions

        for index, scope in enumerate(visible_scopes):
            if node.name in scope:
                first = visible_positions[index].get(node.name)
                notes = []
                if first is not None:
                    notes = [Note(first[3], *first[:3])]
                if index == len(visible_scopes) - 1:
                    help = (
                        f"to change its value, leave out the type: `{node.name} = ...;`, "
                        "or pick another name"
                    )
                else:
                    help = (
                        "a block cannot reuse a name from an outer block of the same "
                        "function; pick another name"
                    )
                raise self.error(
                    f"variable `{node.name}` is already declared",
                    self.name_position(node),
                    "declared again here",
                    help,
                    notes,
                )
        visible_scopes[-1][node.name] = node.type
        # The fifth item says whether the variable is a constant.
        visible_positions[-1][node.name] = self.name_position(node) + (
            "first declared here",
            getattr(node, "is_const", False),
        )

    def check_not_const(self, name, where, what):
        """Stops a change to a constant. `what` says how it is changed."""
        declared = self.declared_at(name)
        if declared is None or len(declared) < 5 or not declared[4]:
            return
        raise self.error(
            f"cannot {what} `{name}`, because it is a constant",
            where,
            "a constant cannot change",
            f"if `{name}` needs to change, declare it without `const`",
            [Note(f"`{name}` is declared as a constant here", *declared[:3])],
        )

    def check_assignment(self, node):
        name_where = (node.line, node.column, len(node.name))
        var_type = self.lookup_variable(
            node.name,
            node,
            name_where,
            node.value if node.operator == "EQUALS" else None,
        )
        symbol = symbols.get(node.operator, node.operator)
        is_field = getattr(node, "field_of", None) is not None
        if is_field:
            pass  # a field of `this`: never a constant
        elif node.operator == "EQUALS":
            self.check_not_const(node.name, name_where, "assign to")
        else:
            self.check_not_const(node.name, name_where, f"use `{symbol}` on")
        value_type = self.py_fit(node, "value", var_type if node.operator == "EQUALS" else None)
        declared = None if is_field else self.declared_at(node.name)
        notes = []
        if is_field:
            field = self.classes[node.field_of]["field_nodes"][node.name]
            notes = [Note(f"`{node.name}` is a field, declared as {self.class_text(var_type)} here",
                          *self.name_position(field))]
        if declared is not None:
            notes = [Note(
                f"`{node.name}` is declared as {type_name(var_type)} here", *declared[:3]
            )]

        if node.operator == "EQUALS":
            if not self.compatible(var_type, value_type):
                raise self.error(
                    f"mismatched types: cannot assign {a_type(value_type)} to "
                    f"`{node.name}`, which is {a_type(var_type)}",
                    node.value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(var_type, value_type, node.value, f"{node.name} = "),
                    notes,
                )
            return

        if node.operator not in compound_assignment_operators:
            raise self.error(
                f"Unknown assignment operator '{node.operator}'", node, "unknown operator"
            )

        if node.operator == "PLUS_EQUALS" and var_type == "STRING_TYPE":
            if value_type in ("STRING_TYPE", "CHAR_TYPE"):
                return
            raise self.error(
                f"mismatched types: `+=` on the string `{node.name}` needs a string, "
                f"but this is {a_type(value_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help("STRING_TYPE", value_type, node.value),
                notes,
            )
        if var_type not in numeric_types:
            operator_where = getattr(node, "operator_position", name_where)
            raise self.error(
                f"`{symbol}` only works on numbers, but `{node.name}` is {a_type(var_type)}",
                operator_where,
                f"`{node.name}` is {a_type(var_type)}",
                "`+=` also joins strings; `-=`, `*=` and `/=` need an int or a float",
                notes,
            )
        if value_type != var_type:
            value_words = a_type(value_type)
            phrases = {
                "PLUS_EQUALS": f"add {value_words} to `{node.name}`",
                "MINUS_EQUALS": f"subtract {value_words} from `{node.name}`",
                "STAR_EQUALS": f"multiply `{node.name}` by {value_words}",
                "SLASH_EQUALS": f"divide `{node.name}` by {value_words}",
            }
            raise self.error(
                f"mismatched types: cannot {phrases[node.operator]} with `{symbol}`, "
                f"because `{node.name}` is {a_type(var_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help(var_type, value_type, node.value, f"{node.name} {symbol} "),
                notes,
            )

    def check_function_def(self, node):
        if getattr(node, "builtin", False):
            return  # provided by the GVM: only its signature is declared
        if getattr(node, "extern", None) is not None:
            return self.check_extern_def(node)  # a C function
        if self.current_function_return_type is not None:
            outer = self.function_nodes.get(self.current_function)
            notes = []
            if outer is not None:
                notes = [Note(f"inside `{outer.name}`, defined here", *self.name_position(outer))]
            raise self.error(
                "functions cannot be defined inside other functions",
                self.name_position(node),
                "nested function",
                f"move `{node.name}` out of `{self.current_function}`, to the top "
                "level of the file",
                notes,
            )
        outer_scopes = self.scopes
        outer_positions = self.scope_positions
        self.current_function_return_type = node.return_type
        self.current_function = node.name
        outer_loop_depth = self.loop_depth
        self.loop_depth = 0
        self.scopes = [{}]
        self.scope_positions = [{}]
        positions = getattr(node, "parameter_positions", None)
        for index, param in enumerate(node.parameters):
            self.scopes[0][param["name"]] = param["type"]
            if positions:
                self.scope_positions[0][param["name"]] = positions[index] + (
                    f"`{param['name']}` is a parameter of `{node.name}`",
                )
        for inner in node.body:
            self.check_statement(inner)
        self.scopes = outer_scopes
        self.scope_positions = outer_positions
        self.loop_depth = outer_loop_depth
        self.current_function_return_type = None
        self.current_function = None
        if node.return_type != "VOID_TYPE" and not self.check_return_paths(node.body):
            raise self.missing_return_error(node)

    def missing_return_error(self, node):
        notes = []
        help = f"add `return ...;` at the end of `{node.name}`"
        last = node.body[-1] if node.body else None
        if isinstance(last, If) and last.else_body is None and self.check_return_paths(last.body):
            help = (
                "this `if` has no `else`, so the function can get past it without "
                "returning; add a `return` after it, or an `else` that returns"
            )
            notes.append(Note("returns only when this condition is true", *location(last.condition)))
        elif isinstance(last, (While, For)):
            help = (
                "a loop might stop (or never run) without returning; "
                f"add a `return` after the loop"
            )
        if hasattr(node, "close_line"):
            notes.append(Note(
                "the function can reach its end here without a `return`",
                node.close_line,
                node.close_column,
                1,
            ))
        return self.error(
            f"function `{node.name}` must return a value on all paths",
            self.name_position(node),
            f"must return {a_type(node.return_type)}",
            help,
            notes,
        )

    def check_return(self, node):
        keyword_where = (node.line, node.column, 6)
        if self.current_function_return_type is None:
            raise self.error(
                "`return` outside of a function",
                keyword_where,
                "not inside a function",
                "`return` can only be used inside a function body",
            )
        name = self.current_function
        definition = self.function_nodes.get(name)
        if getattr(definition, "is_constructor", False) and node.value is not None:
            raise self.error(
                "a constructor cannot return a value",
                node.value,
                "remove this value",
                "a constructor only sets up the new object; write `return;` to leave it early",
            )
        if getattr(definition, "member_name", None) is not None:
            name = self.local_class_name(self.current_class) + "." + definition.member_name
        if self.current_function_return_type == "VOID_TYPE":
            if node.value is not None:
                try:
                    value_type = self.check_expression(node.value, allow_void=True)
                except SemanticError:
                    value_type = None
                if value_type in sample_values:
                    help = (
                        f"write `return;`, or change the return type of `{name}` "
                        f"to {type_name(value_type)}"
                    )
                else:
                    help = "write `return;`"
                raise self.error(
                    f"`{name}` returns nothing (void), so `return` cannot give a value",
                    node.value,
                    "remove this value",
                    help,
                    self.signature_note(self.current_function),
                )
            return
        expected = self.current_function_return_type
        if node.value is None:
            raise self.error(
                f"`{name}` must return {a_type(expected)}, but this `return` has no value",
                keyword_where,
                "no value",
                f"write `return {sample_values.get(expected, '...')};` "
                "(with the value you want to return)",
                self.signature_note(self.current_function),
            )
        value_type = self.py_fit(node, "value", expected)
        if not self.compatible(expected, value_type):
            raise self.error(
                f"mismatched types: `{name}` returns {a_type(expected)}, but this is "
                f"{a_type(value_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help(expected, value_type, node.value, "return "),
                self.signature_note(self.current_function, "the return type is set here"),
            )

    def check_statement(self, node):
        if isinstance(node, VariableDeclaration):
            self.check_declaration(node)
            return

        if isinstance(node, Assignment):
            self.check_assignment(node)
            return

        if isinstance(node, Increment):
            var_type = self.lookup_variable(
                node.name, node, (node.line, node.column, len(node.name))
            )
            if getattr(node, "field_of", None) is None:
                self.check_not_const(
                    node.name,
                    (node.line, node.column, len(node.name)),
                    f"use `{symbols.get(node.operator, node.operator)}` on",
                )
            if var_type not in numeric_types:
                symbol = symbols.get(node.operator, node.operator)
                raise self.error(
                    f"`{symbol}` only works on int and float, but `{node.name}` is "
                    f"{a_type(var_type)}",
                    node,
                    f"`{node.name}` is {a_type(var_type)}",
                    None,
                )
            return

        if isinstance(node, Print):
            if node.value is not None:
                if self.check_expression(node.value) == C_PTR_TYPE:
                    raise self.error(
                        "a `c.ptr` cannot be printed", node.value, "this is a C pointer",
                        "check whether it is set with `== null` or `!= null`",
                    )
            return

        if isinstance(node, FunctionCall):
            self.check_expression(node, allow_void=True)
            return

        if isinstance(node, IndexAssignment):
            self.check_index_assignment(node)
            return

        if isinstance(node, IndexIncrement):
            self.check_index_increment(node)
            return

        if isinstance(node, FieldAssignment):
            self.check_field_assignment(node)
            return

        if isinstance(node, FieldIncrement):
            self.check_field_increment(node)
            return

        if isinstance(node, NewObject):
            self.check_expression(node)
            return

        if isinstance(node, ClassDef):
            self.check_class(node)
            return

        if isinstance(node, MethodCall):
            self.check_expression(node, allow_void=True)
            return

        if isinstance(node, ForEach):
            self.check_for_each(node)
            return

        if isinstance(node, If):
            self.check_condition("if", node)
            self.check_block(node.body)
            if node.else_body is not None:
                self.check_block(node.else_body)
            return

        if isinstance(node, While):
            self.check_condition("while", node)
            self.loop_depth += 1
            self.check_block(node.body)
            self.loop_depth -= 1
            return

        if isinstance(node, For):
            self.scopes.append({})
            self.scope_positions.append({})
            self.check_statement(node.init)
            self.check_condition("for", node)
            self.check_statement(node.update)
            self.loop_depth += 1
            self.check_block(node.body)
            self.loop_depth -= 1
            self.scopes.pop()
            self.scope_positions.pop()
            return

        if isinstance(node, (Break, Continue)):
            if self.loop_depth == 0:
                word = "break" if isinstance(node, Break) else "continue"
                if self.current_function is not None:
                    help = (
                        f"`{word}` only works inside a `while` or `for` loop of the same "
                        f"function; to leave `{self.current_function}`, use `return`"
                    )
                else:
                    help = f"`{word}` only works inside a `while` or `for` loop"
                raise self.error(
                    f"`{word}` outside of a loop",
                    (node.line, node.column, len(word)),
                    "not inside a loop",
                    help,
                )
            return

        if isinstance(node, FunctionDef):
            self.check_function_def(node)
            return

        if isinstance(node, Return):
            self.check_return(node)
            return

        if isinstance(node, Import):
            # The parser only makes these for `import gexo.zen;` at the top level.
            if node.module != "gexo.zen" or self.scopes:
                raise SemanticError(f"Unknown import: {node.module}")
            return

        raise SemanticError(f"Unknown statement node: {node!r}")


if __name__ == "__main__":
    from lexer import lex_example
    from parser import Parser

    tokens = lex_example()
    parser = Parser(tokens)
    try:
        program = parser.parse_program()
        analyzer = SemanticAnalyzer()
        analyzer.analyze(program)
        print("Semantic check passed")
        print(f"functions: {analyzer.functions}")
        print(f"global variables: {analyzer.global_variables}")
    except SyntaxError as error:
        print(f"Syntax error: {error}")
    except SemanticError as error:
        print(f"Semantic error: {error}")
