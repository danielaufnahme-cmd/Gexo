"""Turns the checked AST into GVM bytecode (format version 7).

The GVM is a register machine. Every function has a fixed number of numbered
registers: first its parameters and local variables, then temporaries for the
parts of an expression. An instruction names its registers directly, so
`x = y + 1` is one instruction, `ADD_INT_K [x, y, 1]`, instead of four pushes
and pops on a stack.

The program is statically typed, so the generator knows the type of every
expression and picks a typed instruction (`ADD_INT`, `ADD_FLOAT`, `CONCAT`).
The GVM then does not have to work out at run time which kind of `+` it is.

In `<main>` the global variables are the first registers. Functions reach
them with `GET_GLOBAL` and `SET_GLOBAL`.

Every instruction that can fail at run time (int maths, division, calls,
`ERROR`) remembers where it came from in the source (a "site"). After the
optimizer, the sites become each function's line table (`"lines"`), which
the GVM uses to say where a runtime error happened.
"""

try:
    from compiler.ast_nodes import FunctionDef, Program
    from compiler import codegen_arrays, codegen_objects
    from compiler.array_types import base_type, is_array
    from compiler import codegen_py
except ImportError:
    from ast_nodes import FunctionDef, Program
    import codegen_arrays
    import codegen_objects
    from array_types import base_type, is_array
    import codegen_py


DEFAULT_VALUES = {
    "INT_TYPE": 0,
    "FLOAT_TYPE": 0.0,
    "STRING_TYPE": "",
    "BOOL_TYPE": False,
    "CHAR_TYPE": 0,  # a char is its code point; 0 is '\\0'
}

LITERAL_TYPES = {
    "INTEGER": "INT_TYPE",
    "FLOAT": "FLOAT_TYPE",
    "STRING": "STRING_TYPE",
    "CHAR": "CHAR_TYPE",
    "TRUE": "BOOL_TYPE",
    "FALSE": "BOOL_TYPE",
}

ARITH_OPS = {
    "PLUS": "ADD",
    "MINUS": "SUB",
    "STAR": "MUL",
    "SLASH": "DIV",
    "PERCENT": "MOD",
}

COMPARE_OPS = {
    "EQUAL_EQUAL": "EQ",
    "NOT_EQUAL": "NE",
    "LESS": "LT",
    "GREATER": "GT",
    "LESS_EQUAL": "LE",
    "GREATER_EQUAL": "GE",
}

COMPOUND_OPS = {
    "PLUS_EQUALS": "PLUS",
    "MINUS_EQUALS": "MINUS",
    "STAR_EQUALS": "STAR",
    "SLASH_EQUALS": "SLASH",
}

# a > b is b < a, and a >= b is b <= a (also true for floats and NaN).
SWAPPED = {"GT": "LT", "GE": "LE"}
# Opposite comparisons. Only used for ints: with NaN, !(a < b) is not a >= b.
NEGATED = {"LT": "GE", "GE": "LT", "LE": "GT", "GT": "LE", "EQ": "NE", "NE": "EQ"}

INT_MIN = -(2**63)
INT_MAX = 2**63 - 1
OVERFLOW = "integer overflow"

ZEN_OF_GEXO = """The Zen of Gexo

Types are decided once.
An error before running beats a surprise while running.
Say what you mean: braces, semicolons, no guessing.
Readable beats clever.
One clear way is better than three clever ones.
Fast should be the default, not a trick.
Error messages are part of the language.
Small is a feature.
Every program starts with hello.
"""


class _Instr(tuple):
    """An instruction (op, arg) that remembers its source site:
    (function, line, column, length, zero, inlined, file) where `zero` is
    (line, column, length, text) of a divisor or None, `inlined` lists
    (function, line, column, length, file) of the calls it was inlined
    through, innermost first, and `file` is the imported module's file the
    code comes from (None: the main file). Compares equal to the plain tuple."""

    site = None


def _at(instr, site):
    if site is None:
        return instr
    new = _Instr(instr)
    new.site = site
    return new


def _site_of(instr):
    return getattr(instr, "site", None)


def _keep(old, new):
    """`new` with the site of the instruction it replaces."""
    if _site_of(new) is None and _site_of(old) is not None:
        return _at(new, old.site)
    return new


def _span(node):
    span = getattr(node, "span", None)
    if span is None and getattr(node, "line", None) is not None:
        span = (node.line, node.column, node.line, node.column + 1)
    return span


def _place(span):
    """(line, column, length) of a span; one character if it spans lines."""
    line, column, end_line, end_column = span
    return line, column, max(1, end_column - column) if end_line == line else 1


def _line_entry(pc, site):
    """One entry of a function's line table (see docs/language/bytecode.md)."""
    _, line, column, length, zero, inlined, file = site
    entry = [pc, line, column, length]
    extra = {}
    if zero is not None:
        extra["zero"] = list(zero)
    if inlined:
        # A call in an imported module's file names it as a fifth item.
        extra["inlined"] = [list(i[:4]) + ([i[4]] if i[4] else []) for i in inlined]
    if file:
        extra["file"] = file
    if extra:
        entry.append(extra)
    return entry


class _Node:
    """A tiny stand-in AST node, used to rewrite `x += e` as `x = x + e`.
    `span` (if given) is the whole statement's, for the line table."""

    def __init__(self, kind, **fields):
        self.kind = kind
        self.__dict__.update(fields)


def _kind(node):
    return node.kind if isinstance(node, _Node) else type(node).__name__


codegen_arrays.DEFAULTS = DEFAULT_VALUES
codegen_arrays.COMPOUND = COMPOUND_OPS
codegen_arrays.Node = _Node
codegen_objects.COMPOUND = COMPOUND_OPS
codegen_objects.Node = _Node

ARRAY_EXPRESSIONS = ("ArrayLiteral", "NewArray", "Index", "MethodCall", "_Reg")


class CodeGenerator(codegen_arrays.ArrayCodegen, codegen_objects.ObjectCodegen, codegen_py.PyCodegen):
    def __init__(self, optimize=True):
        # optimize=False gives the plain translation, without the passes in
        # optimize_program() (used by tests that check the translation).
        self.optimize = optimize
        self.functions = {}
        self.function_types = {}  # name -> (param types, return type)
        self.global_types = {}
        self.global_registers = {}
        self.current_function = None
        self.zen_printed = False
        # Global constants whose value is known: name -> value. Reading one
        # uses the value directly.
        self.global_consts = {}
        # The imported module's file being translated (None: the main file).
        self.current_file = None
        # Functions the GVM provides (`builtin` in the standard library):
        # called with BUILTIN instead of CALL.
        self.builtins = set()
        # C functions (`extern`, compiler/c_imports.py): name -> their
        # "c_functions" entry; called with C_CALL.
        self.c_functions = {}
        # Classes by full name (see codegen_objects.py), and the class whose
        # method is being generated (None: none).
        self.classes = {}
        self.current_class = None
        self.in_constructor = False

    def generate(self, program):
        if not isinstance(program, Program):
            # tolerate dual-import (script vs package) class identity mismatch
            if type(program).__name__ != "Program" or not hasattr(program, "statements"):
                raise TypeError("generate() expects a Program AST node")

        main_module = getattr(program, "main_module", None)
        self.collect_classes(program.statements)
        for stmt in program.statements:
            if type(stmt).__name__ == "FunctionDef":
                self.function_types[stmt.name] = (
                    [p["type"] for p in stmt.parameters],
                    stmt.return_type,
                )
                if getattr(stmt, "builtin", False):
                    self.builtins.add(stmt.name)
                if getattr(stmt, "extern", None) is not None:
                    self.c_functions[stmt.name] = stmt.extern

        # Every global exists from the start with its default value, even one
        # declared inside a function that has not run yet. In <main> the
        # globals are registers 0, 1, 2, ...
        const_nodes = {}
        self.global_types = self.collect_globals(program.statements, True, None, const_nodes)
        self.global_registers = {name: i for i, name in enumerate(self.global_types)}

        top_level = [s for s in program.statements if type(s).__name__ not in ("FunctionDef", "ClassDef")]
        self.begin_function("<main>", [], list(self.global_types), top_level)
        self.global_consts = {}
        for name, node in const_nodes.items():
            value = self.constant(node.value)
            if value is not None and not (type(value[0]) is int and not INT_MIN <= value[0] <= INT_MAX):
                self.global_consts[name] = value[0]
        # A constant holds its value from the start, even before its
        # declaration runs (a function called earlier sees it too).
        for name, var_type in self.global_types.items():
            if name in self.global_consts:
                self.emit_constant(self.global_registers[name], self.global_consts[name])
            else:
                self.emit_default(self.global_registers[name], var_type)

        for stmt in program.statements:
            origin = getattr(stmt, "origin", None)
            self.current_file = origin.display if origin is not None and origin is not main_module else None
            if getattr(stmt, "builtin", False) or getattr(stmt, "extern", None) is not None:
                continue
            if isinstance(stmt, FunctionDef) or type(stmt).__name__ == "FunctionDef":
                saved = self.save_function()
                self.generate_function(stmt)
                self.restore_function(saved)
            elif type(stmt).__name__ == "ClassDef":
                saved = self.save_function()
                self.generate_class(stmt)
                self.restore_function(saved)
            else:
                self.generate_statement(stmt)
        self.current_file = None
        self.emit("HALT")
        main = self.end_function([])
        main["globals"] = len(self.global_types)
        self.functions["<main>"] = main
        self.current_function = None
        if self.optimize:
            optimize_program(self.functions, len(self.global_types), self.global_registers)
            _drop_unused_module_functions(self.functions, program, main_module)
        for fn in self.functions.values():
            fn["lines"] = [_line_entry(pc, _site_of(instr)) for pc, instr in enumerate(fn["code"])
                           if _site_of(instr) is not None]
        result = codegen_objects.Bytecode(self.functions)
        result.classes = self.class_table() or None
        result.python = self.python_section(program, main_module)
        called = {arg[0] for fn in self.functions.values() for op, arg in fn["code"] if op == "C_CALL"}
        result.c_functions = {name: self.c_functions[name] for name in sorted(called)} or None
        return result

    # ---- helpers ----

    def emit(self, op, arg=None, site=None):
        self.code.append(_at((op, arg), site))
        return len(self.code) - 1

    def site(self, node, zero=None):
        """Where `node` is in the source, for an instruction that can fail.
        `zero`: the divisor of a division, shown when it is 0."""
        span = _span(node)
        if span is None:
            return None
        divisor = None
        if zero is not None and _span(zero) is not None:
            text = zero.name if _kind(zero) == "Identifier" else ""
            divisor = _place(_span(zero)) + (text,)
        return (self.current_function,) + _place(span) + (divisor, (), self.current_file)

    def label(self):
        return len(self.code)

    def patch(self, index, target):
        # The jump target is always the last item of the argument.
        op, arg = self.code[index]
        if isinstance(arg, list):
            arg = arg[:-1] + [target]
        else:
            arg = target
        self.code[index] = _keep(self.code[index], (op, arg))

    def save_function(self):
        return (self.current_function, self.code, self.scopes, self.registers,
                self.names, self.temp_top, self.max_registers, self.loops,
                self.current_class, self.in_constructor)

    def restore_function(self, saved):
        (self.current_function, self.code, self.scopes, self.registers,
         self.names, self.temp_top, self.max_registers, self.loops,
         self.current_class, self.in_constructor) = saved

    def begin_function(self, name, params, fixed_names, body):
        """Gives every named variable of a function its own register.

        `fixed_names` come first (parameters, or the globals for <main>),
        then each local variable name declared anywhere in the body.
        Two variables with the same name in different blocks share a register.
        Temporaries go above all of them.
        """
        self.current_function = name
        self.code = []
        # The loops being generated, innermost last: the `break` and
        # `continue` jumps of each, patched when the loop is done.
        self.loops = []
        # Functions always have a scope for their parameters, so their
        # declarations are local. Top-level declarations in <main> are global.
        self.scopes = [] if name == "<main>" else [dict(params)]
        self.registers = {}
        self.names = list(fixed_names)
        if name != "<main>":
            self.registers = {n: i for i, n in enumerate(fixed_names)}
        for local in self.collect_locals(body, in_block=name != "<main>"):
            if local not in self.registers:
                self.registers[local] = len(self.names)
                self.names.append(local)
        self.temp_top = len(self.names)
        self.max_registers = self.temp_top

    def end_function(self, params):
        return {
            "params": params,
            "locals": self.names,
            "registers": self.max_registers,
            "code": self.code,
        }

    def collect_locals(self, statements, in_block, found=None):
        """Names of local variables, in the order they are declared."""
        if found is None:
            found = []
        for stmt in statements:
            kind = type(stmt).__name__
            if kind == "VariableDeclaration":
                if in_block and not stmt.is_global and stmt.name not in found:
                    found.append(stmt.name)
            elif kind == "If":
                self.collect_locals(stmt.body, True, found)
                if stmt.else_body is not None:
                    self.collect_locals(stmt.else_body, True, found)
            elif kind == "While":
                self.collect_locals(stmt.body, True, found)
            elif kind == "ForEach":
                if stmt.name not in found:
                    found.append(stmt.name)
                self.collect_locals(stmt.body, True, found)
            elif kind == "For":
                self.collect_locals([stmt.init], True, found)
                self.collect_locals(stmt.body, True, found)
        return found

    def collect_globals(self, statements, top_level, found=None, consts=None):
        """Names and types of the global variables. `consts` (if given)
        gets the declaration of each global constant."""
        if found is None:
            found = {}
        for stmt in statements:
            kind = type(stmt).__name__
            if kind == "VariableDeclaration":
                if (stmt.is_global or top_level) and stmt.name not in found:
                    found[stmt.name] = stmt.type
                    if consts is not None and getattr(stmt, "is_const", False):
                        consts[stmt.name] = stmt
            elif kind == "FunctionDef":
                self.collect_globals(stmt.body, False, found, consts)
            elif kind == "ClassDef":
                for member in ([stmt.constructor] if stmt.constructor else []) + stmt.methods:
                    self.collect_globals(member.body, False, found, consts)
            elif kind == "If":
                self.collect_globals(stmt.body, False, found, consts)
                if stmt.else_body is not None:
                    self.collect_globals(stmt.else_body, False, found, consts)
            elif kind in ("While", "ForEach"):
                self.collect_globals(stmt.body, False, found, consts)
            elif kind == "For":
                self.collect_globals([stmt.init], False, found, consts)
                self.collect_globals(stmt.body, False, found, consts)
        return found

    def temp(self):
        register = self.temp_top
        self.temp_top += 1
        self.max_registers = max(self.max_registers, self.temp_top)
        return register

    # ---- names ----

    def lookup(self, name):
        """Where a variable lives: ("reg", register, type) or ("global", name, type)."""
        for scope in reversed(self.scopes):
            if name in scope:
                return "reg", self.registers[name], scope[name]
        if name not in self.global_types:
            raise ValueError(f"Unknown variable: {name}")
        if self.current_function == "<main>":
            return "reg", self.global_registers[name], self.global_types[name]
        return "global", name, self.global_types[name]

    def store(self, name, var_type, is_global):
        """Declares a variable; returns where it lives, like lookup()."""
        if is_global or not self.scopes:
            return self.lookup_global(name)
        self.scopes[-1][name] = var_type
        return "reg", self.registers[name], var_type

    def lookup_global(self, name):
        if self.current_function == "<main>":
            return "reg", self.global_registers[name], self.global_types[name]
        return "global", name, self.global_types[name]

    # ---- types ----

    def type_of(self, node):
        kind = _kind(node)
        py_type = self.py_type_of(node)
        if py_type is not None:
            return py_type
        object_type = self.object_type_of(node, kind)
        if object_type is not None:
            return object_type
        array_type = self.array_type_of(node)
        if array_type is not None:
            return array_type
        if kind == "Literal":
            return LITERAL_TYPES[node.type]
        if kind == "Identifier":
            return self.lookup(node.name)[2]
        if kind == "FunctionCall":
            if node.name not in self.function_types:
                raise ValueError(f"Unknown function: {node.name}")
            return self.function_types[node.name][1]
        if kind == "Conversion":
            return node.type
        if kind == "UnaryOp":
            return "BOOL_TYPE" if node.operator == "NOT" else self.type_of(node.operand)
        if kind in ("BinaryOp", "_Binary"):
            if node.operator in ARITH_OPS:
                left, right = self.type_of(node.left), self.type_of(node.right)
                if "STRING_TYPE" in (left, right):
                    return "STRING_TYPE"
                if "FLOAT_TYPE" in (left, right):
                    return "FLOAT_TYPE"
                return "INT_TYPE"
            return "BOOL_TYPE"
        raise ValueError(f"Unknown expression node: {node!r}")

    def has_call(self, node):
        kind = _kind(node)
        if kind == "FunctionCall" or self.is_py_expression(node):
            return True
        if self.is_object_expression(node, kind):
            return self.object_has_call(node, kind)
        if kind == "UnaryOp":
            return self.has_call(node.operand)
        if kind == "Conversion":
            return self.has_call(node.value)
        if kind in ("BinaryOp", "_Binary"):
            return self.has_call(node.left) or self.has_call(node.right)
        return self.array_has_call(node, kind)

    # ---- constants ----

    def literal_value(self, node):
        if node.type == "INTEGER":
            return int(node.value)
        if node.type == "FLOAT":
            return float(node.value)
        if node.type == "STRING":
            return node.value
        if node.type == "CHAR":
            return ord(node.value)  # a char is its code point
        if node.type == "TRUE":
            return True
        if node.type == "FALSE":
            return False
        raise ValueError(f"Unknown literal type: {node.type}")

    def constant(self, node):
        """The value of a literal, a negated number literal or a global
        constant with a known value, else None."""
        kind = _kind(node)
        if kind == "Literal":
            if node.type == "NULL":
                return None
            return (self.literal_value(node),)
        if kind == "Identifier" and node.name in self.global_consts and getattr(node, "field_of", None) is None:
            if not any(node.name in scope for scope in self.scopes):
                return (self.global_consts[node.name],)
        if kind == "UnaryOp" and node.operator == "MINUS" and _kind(node.operand) == "Literal":
            value = self.literal_value(node.operand)
            if not isinstance(value, bool) and isinstance(value, (int, float)):
                return (-value,)
        return None

    def int_constant(self, node):
        value = self.constant(node)
        if value is not None and type(value[0]) is int and INT_MIN <= value[0] <= INT_MAX:
            return value[0]
        return None

    def float_constant(self, node):
        """A number literal used where a float is needed, as a float."""
        value = self.constant(node)
        if value is not None and type(value[0]) in (int, float):
            if type(value[0]) is int and not INT_MIN <= value[0] <= INT_MAX:
                return None
            return float(value[0])
        return None

    def emit_constant(self, dst, value, site=None):
        if type(value) is int and not INT_MIN <= value <= INT_MAX:
            self.emit("ERROR", OVERFLOW, site)
        else:
            self.emit("LOAD_CONST", [dst, value])

    # ---- functions ----

    def generate_function(self, node):
        params = [p["name"] for p in node.parameters]
        self.begin_function(
            node.name,
            [(p["name"], p["type"]) for p in node.parameters],
            params,
            node.body,
        )
        for stmt in node.body:
            self.generate_statement(stmt)
        if node.return_type == "VOID_TYPE":
            # Implicit return if control can fall off the end: the last
            # instruction goes on, or a jump goes to the end.
            end = len(self.code)
            if (not self.code or self.code[-1][0] != "RETURN"
                    or any(_jump_target(instr) == end for instr in self.code)):
                self.emit("RETURN", None)
        self.functions[node.name] = self.end_function(params)

    # ---- expressions ----

    def expression(self, node, dst=None):
        """Emits code for an expression and returns the register holding it.

        With `dst`, the value ends up in that register. Without it, a plain
        local variable is used where it is, and anything else goes into a new
        temporary register.
        """
        kind = _kind(node)

        if self.is_py_expression(node):
            return self.py_expression(node, dst)

        if self.is_object_expression(node, kind):
            return self.object_expression(node, kind, dst)

        if kind == "Identifier" and self.constant(node) is None:
            where, place, _ = self.lookup(node.name)
            if where == "reg":
                if dst is None or dst == place:
                    return place
                self.emit("MOVE", [dst, place])
                return dst
            dst = self.temp() if dst is None else dst
            self.emit("GET_GLOBAL", [dst, place])
            return dst

        value = self.constant(node)
        if value is not None:
            dst = self.temp() if dst is None else dst
            self.emit_constant(dst, value[0], self.site(node))
            return dst

        if kind == "UnaryOp":
            mark = self.temp_top
            operand = self.expression(node.operand)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            if node.operator == "NOT":
                self.emit("NOT", [dst, operand])
            elif node.operator == "MINUS":
                if self.type_of(node.operand) == "FLOAT_TYPE":
                    self.emit("NEG_FLOAT", [dst, operand])
                else:
                    self.emit("NEG_INT", [dst, operand], self.site(node))
            else:
                raise ValueError(f"Unknown unary operator: {node.operator}")
            return dst

        if kind in ("BinaryOp", "_Binary"):
            if node.operator in ("AND", "OR"):
                return self.logic_value(node, dst)
            if node.operator in ARITH_OPS:
                return self.arithmetic(node, dst)
            if node.operator in COMPARE_OPS:
                return self.comparison_value(node, dst)
            raise ValueError(f"Unknown binary operator: {node.operator}")

        if kind in ARRAY_EXPRESSIONS or (kind == "FunctionCall" and self.is_len(node)):
            return self.array_expression(node, kind, dst)

        if kind == "FunctionCall":
            return self.call(node, dst, keep_result=True)

        if kind == "Conversion":
            return self.conversion(node, dst)

        raise ValueError(f"Unknown expression node: {node!r}")

    def conversion(self, node, dst):
        """`int(c)` and `char(n)`. A char is its code point in a register,
        so `int(c)` costs nothing; `char(n)` checks that `n` is a valid
        code point."""
        source = self.type_of(node.value)
        if node.type == source or (node.type, source) == ("INT_TYPE", "CHAR_TYPE"):
            return self.expression(node.value, dst)
        if (node.type, source) == ("CHAR_TYPE", "INT_TYPE"):
            mark = self.temp_top
            register = self.expression(node.value)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("INT_TO_CHAR", [dst, register], self.site(node))
            return dst
        raise ValueError(f"Unknown conversion: {source} to {node.type}")

    def string_constant(self, node):
        """The text of a string or char constant, else None."""
        value = self.constant(node)
        if value is None:
            return None
        if self.type_of(node) == "CHAR_TYPE":
            return chr(value[0])
        return value[0] if isinstance(value[0], str) else None

    def string_operand(self, node):
        """Evaluates a string or a char into a register holding a string."""
        if self.type_of(node) != "CHAR_TYPE":
            return self.expression(node)
        text = self.string_constant(node)
        register = self.temp()
        if text is not None:
            self.emit("LOAD_CONST", [register, text])
            return register
        mark = self.temp_top
        char = self.expression(node)
        self.temp_top = mark
        self.emit("CHAR_TO_STRING", [register, char])
        return register

    def operands(self, left, right, as_float):
        """Evaluates both sides into registers, left first."""
        a = self.operand(left, as_float)
        in_main_global = self.current_function == "<main>" and a < len(self.global_types)
        if in_main_global and self.has_call(right):
            # A call on the right could change a global that `a` names, so
            # copy the left value first: it must be read before the call.
            copy = self.temp()
            self.emit("MOVE", [copy, a])
            a = copy
        b = self.operand(right, as_float)
        return a, b

    def operand(self, node, as_float):
        if as_float:
            k = self.float_constant(node)
            if k is not None:
                register = self.temp()
                self.emit("LOAD_CONST", [register, k])
                return register
            register = self.expression(node)
            if self.type_of(node) == "INT_TYPE":
                converted = self.temp()
                self.emit("INT_TO_FLOAT", [converted, register])
                return converted
            return register
        return self.expression(node)

    def arithmetic(self, node, dst):
        op = ARITH_OPS[node.operator]
        left_type, right_type = self.type_of(node.left), self.type_of(node.right)
        mark = self.temp_top
        site = self.site(node, node.right if op in ("DIV", "MOD") else None)

        if "STRING_TYPE" in (left_type, right_type):
            # `+` joins strings; a char on either side becomes a string first.
            k = self.string_constant(node.right)
            if k is not None:
                a = self.string_operand(node.left)
                self.temp_top = mark
                dst = self.temp() if dst is None else dst
                self.emit("CONCAT_K", [dst, a, k])
                return dst
            a = self.string_operand(node.left)
            if (self.current_function == "<main>" and a < len(self.global_types)
                    and self.has_call(node.right)):
                # As in operands(): read a global before a call can change it.
                copy = self.temp()
                self.emit("MOVE", [copy, a])
                a = copy
            b = self.string_operand(node.right)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("CONCAT", [dst, a, b])
            return dst

        if left_type == "INT_TYPE" and right_type == "INT_TYPE":
            left, right = node.left, node.right
            k = self.int_constant(right)
            if k is None and op in ("ADD", "MUL"):
                k = self.int_constant(left)
                if k is not None:
                    left, right = right, left
            if k is not None:
                a = self.expression(left)
                self.temp_top = mark
                dst = self.temp() if dst is None else dst
                self.emit(op + "_INT_K", [dst, a, k], site)
                return dst
            a, b = self.operands(left, right, False)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit(op + "_INT", [dst, a, b], site)
            return dst

        # Floats; an int side is turned into a float first.
        k = self.float_constant(node.right)
        if k is not None and op != "MOD":
            a = self.operand(node.left, True)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit(op + "_FLOAT_K", [dst, a, k], site)
            return dst
        k = self.float_constant(node.left)
        if k is not None and op != "MOD":
            # k + x is x + k; k - x and k / x have their own instructions.
            a = self.operand(node.right, True)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            name = {"SUB": "RSUB", "DIV": "RDIV"}.get(op, op)
            self.emit(name + "_FLOAT_K", [dst, a, k], site)
            return dst
        a, b = self.operands(node.left, node.right, True)
        self.temp_top = mark
        dst = self.temp() if dst is None else dst
        self.emit(op + "_FLOAT", [dst, a, b], site)
        return dst

    def comparison_kind(self, node):
        left_type, right_type = self.type_of(node.left), self.type_of(node.right)
        if left_type == right_type and left_type in ("INT_TYPE", "CHAR_TYPE"):
            return "INT"  # chars compare by code point
        if left_type in ("INT_TYPE", "FLOAT_TYPE") and right_type in ("INT_TYPE", "FLOAT_TYPE"):
            return "FLOAT"
        return None  # strings and bools: only == and !=

    def comparison_value(self, node, dst):
        op = COMPARE_OPS[node.operator]
        kind = self.comparison_kind(node)
        mark = self.temp_top
        a, b = self.operands(node.left, node.right, kind == "FLOAT")
        self.temp_top = mark
        dst = self.temp() if dst is None else dst
        if op in SWAPPED:
            op, a, b = SWAPPED[op], b, a
        self.emit(f"{op}_{kind}" if kind else op, [dst, a, b])
        return dst

    def logic_value(self, node, dst):
        dst = self.temp() if dst is None else dst
        false_jumps = []
        self.condition(node, False, false_jumps)
        self.emit("LOAD_CONST", [dst, True])
        end = self.emit("JUMP", None)
        for jump in false_jumps:
            self.patch(jump, self.label())
        self.emit("LOAD_CONST", [dst, False])
        self.patch(end, self.label())
        return dst

    def condition(self, node, when, jumps):
        """Emits code that jumps if `node` is `when` and goes on otherwise.

        The jump instructions are added to `jumps`, to be patched with the
        target later.
        """
        kind = _kind(node)
        mark = self.temp_top

        if kind == "Literal" and node.type in ("TRUE", "FALSE"):
            if (node.type == "TRUE") == when:
                jumps.append(self.emit("JUMP", None))
            return

        if kind == "UnaryOp" and node.operator == "NOT":
            self.condition(node.operand, not when, jumps)
            return

        if kind == "BinaryOp" and node.operator in ("AND", "OR"):
            # a && b jumps on true only if both are true; on false if either is.
            all_needed = (node.operator == "AND") == when
            if all_needed:
                skip = []
                self.condition(node.left, not when, skip)
                self.condition(node.right, when, jumps)
                for jump in skip:
                    self.patch(jump, self.label())
            else:
                self.condition(node.left, when, jumps)
                self.condition(node.right, when, jumps)
            return

        if kind == "BinaryOp" and node.operator in COMPARE_OPS and self.comparison_kind(node) == "INT":
            op = COMPARE_OPS[node.operator]
            if not when:
                op = NEGATED[op]  # exact for ints
            left, right = node.left, node.right
            k = self.int_constant(right)
            if k is None:
                k = self.int_constant(left)
                if k is not None:
                    left, right = right, left
                    op = {"LT": "GT", "GT": "LT", "LE": "GE", "GE": "LE"}.get(op, op)
            if k is not None:
                a = self.expression(left)
                self.temp_top = mark
                jumps.append(self.emit(f"JUMP_IF_{op}_INT_K", [a, k, None]))
                return
            a, b = self.operands(left, right, False)
            self.temp_top = mark
            if op in SWAPPED:
                op, a, b = SWAPPED[op], b, a
            jumps.append(self.emit(f"JUMP_IF_{op}_INT", [a, b, None]))
            return

        register = self.expression(node)
        self.temp_top = mark
        jumps.append(self.emit("JUMP_IF_TRUE" if when else "JUMP_IF_FALSE", [register, None]))

    def call(self, node, dst, keep_result):
        """Calls a function. The arguments go into the registers right above
        everything in use, where they become the called function's parameters
        without being copied again."""
        mark = self.temp_top
        first = self.temp_top
        for _ in node.arguments:
            self.temp()
        for i, arg in enumerate(node.arguments):
            self.expression(arg, first + i)
        if not keep_result:
            result = None
        elif dst is not None:
            result = dst
        else:
            self.temp_top = mark
            result = self.temp()
        op = "BUILTIN" if node.name in self.builtins else "CALL"
        if node.name in self.c_functions:
            op = "C_CALL"
        self.emit(op, [node.name, first, len(node.arguments), result], self.site(node))
        if dst is None and keep_result:
            self.temp_top = mark + 1
        else:
            self.temp_top = mark
        return result

    # ---- statements ----

    def generate_statement(self, node):
        mark = self.temp_top
        n = type(node).__name__
        handler = {
            "VariableDeclaration": self.generate_var_decl,
            "Assignment": self.generate_assignment,
            "Increment": self.generate_increment,
            "Print": self.generate_print,
            "If": self.generate_if,
            "While": self.generate_while,
            "For": self.generate_for,
            "FunctionCall": self.generate_call_statement,
            "Return": self.generate_return,
            "Import": self.generate_import,
            "Break": self.generate_break,
            "Continue": self.generate_continue,
            "IndexAssignment": self.generate_index_assignment,
            "IndexIncrement": self.generate_index_increment,
            "MethodCall": self.generate_method_call,
            "ForEach": self.generate_for_each,
            "FieldAssignment": self.generate_field_assignment,
            "FieldIncrement": self.generate_field_increment,
            "NewObject": self.generate_new_object_statement,
        }.get(n)
        if n in ("Assignment", "Increment") and getattr(node, "field_of", None) is not None:
            handler = self.generate_this_field_update
        if getattr(node, "py", None) is not None:
            handler = self.generate_py_for_each if n == "ForEach" else self.generate_py_statement
        if n == "ClassDef":
            saved = self.save_function()
            self.generate_class(node)
            self.restore_function(saved)
            return
        if n == "FunctionDef":
            saved = self.save_function()
            self.generate_function(node)
            self.restore_function(saved)
            return
        if handler is None:
            raise ValueError(f"Unknown statement node: {node!r}")
        handler(node)
        self.temp_top = mark

    def assign(self, where, value):
        """Evaluates `value` into a variable."""
        kind, place, _ = where
        if kind == "reg":
            self.expression(value, place)
        else:
            register = self.expression(value)
            self.emit("SET_GLOBAL", [place, register])

    def generate_var_decl(self, node):
        if node.value is not None:
            # The new name is not visible inside its own initial value.
            if node.is_global or not self.scopes:
                where = self.lookup_global(node.name)
            else:
                where = ("reg", self.registers[node.name], node.type)
            self.assign(where, node.value)
            self.store(node.name, node.type, node.is_global)
            return
        where = self.store(node.name, node.type, node.is_global)
        if where[0] == "reg":
            self.emit_default(where[1], node.type)
        else:
            register = self.temp()
            self.emit_default(register, node.type)
            self.emit("SET_GLOBAL", [where[1], register])

    def generate_assignment(self, node):
        where = self.lookup(node.name)
        if node.operator == "EQUALS":
            self.assign(where, node.value)
            return
        if node.operator in COMPOUND_OPS:
            identifier = _Node("Identifier", name=node.name)
            value = _Node("_Binary", operator=COMPOUND_OPS[node.operator],
                          left=identifier, right=node.value, span=_span(node))
            self.assign(where, value)
            return
        raise ValueError(f"Unknown assignment operator: {node.operator}")

    def generate_increment(self, node):
        if node.operator not in ("PLUS_PLUS", "MINUS_MINUS"):
            raise ValueError(f"Unknown increment operator: {node.operator}")
        one = _Node("Literal", type="INTEGER", value="1")
        identifier = _Node("Identifier", name=node.name)
        operator = "PLUS" if node.operator == "PLUS_PLUS" else "MINUS"
        value = _Node("_Binary", operator=operator, left=identifier, right=one, span=_span(node))
        self.assign(self.lookup(node.name), value)

    def generate_print(self, node):
        if node.value is None:
            # println() with no argument
            self.emit("PRINTLN_EMPTY")
            return
        value_type = self.type_of(node.value)
        if is_array(value_type) and base_type(value_type) == "CHAR_TYPE":
            self.print_char_array(node.value, node.newline)
            return
        if value_type == "CHAR_TYPE":
            register = self.string_operand(node.value)
        else:
            register = self.expression(node.value)
        self.emit("PRINTLN" if node.newline else "PRINT", register)

    def block(self, statements):
        self.scopes.append({})
        for stmt in statements:
            self.generate_statement(stmt)
        self.scopes.pop()

    def generate_if(self, node):
        to_else = []
        self.condition(node.condition, False, to_else)
        self.block(node.body)
        if node.else_body is not None:
            jump_end = self.emit("JUMP", None)
            for jump in to_else:
                self.patch(jump, self.label())
            self.block(node.else_body)
            self.patch(jump_end, self.label())
        else:
            for jump in to_else:
                self.patch(jump, self.label())

    def loop_body(self, statements):
        """Generates a loop's body. Returns its `break` and `continue`
        jumps, for the caller to patch."""
        loop = {"break": [], "continue": []}
        self.loops.append(loop)
        self.block(statements)
        self.loops.pop()
        return loop

    def generate_break(self, node):
        self.loops[-1]["break"].append(self.emit("JUMP", None))

    def generate_continue(self, node):
        self.loops[-1]["continue"].append(self.emit("JUMP", None))

    def patch_all(self, jumps, target):
        for jump in jumps:
            self.patch(jump, target)

    def generate_while(self, node):
        # The test sits at the bottom, so each round costs one jump.
        to_test = self.emit("JUMP", None)
        body = self.label()
        loop = self.loop_body(node.body)
        test = self.label()
        self.patch(to_test, test)
        self.patch_all(loop["continue"], test)
        to_body = []
        self.condition(node.condition, True, to_body)
        self.patch_all(to_body, body)
        self.patch_all(loop["break"], self.label())

    def counting_loop(self, node):
        """For `for (...; i < n; i++)` and the like: the update and test as
        one instruction, e.g. `INC_JUMP_IF_LT_INT_K [i, n, body]`. Returns
        (op, register, limit) or None if the loop does not have that shape.
        `i` must be an int in a register; `n` a constant or a register."""
        update, test = node.update, node.condition
        if type(update).__name__ != "Increment" or type(test).__name__ != "BinaryOp":
            return None
        where, counter, var_type = self.lookup(update.name)
        if where != "reg" or var_type != "INT_TYPE":
            return None
        op = COMPARE_OPS.get(test.operator)
        left, right = test.left, test.right
        if _kind(right) == "Identifier" and right.name == update.name:
            left, right = right, left
            op = {"LT": "GT", "GT": "LT", "LE": "GE", "GE": "LE"}.get(op, op)
        if _kind(left) != "Identifier" or left.name != update.name:
            return None
        step = "INC" if update.operator == "PLUS_PLUS" else "DEC"
        if (step, op) not in (("INC", "LT"), ("INC", "LE"), ("DEC", "GT"), ("DEC", "GE")):
            return None
        k = self.int_constant(right)
        if k is not None:
            return f"{step}_JUMP_IF_{op}_INT_K", counter, k
        if _kind(right) == "Identifier":
            where, limit, limit_type = self.lookup(right.name)
            if where == "reg" and limit_type == "INT_TYPE":
                return f"{step}_JUMP_IF_{op}_INT", counter, limit
        return None

    def generate_for(self, node):
        self.scopes.append({})
        self.generate_statement(node.init)
        fused = self.counting_loop(node)
        if fused is not None:
            op, counter, limit = fused
            to_end = []
            self.condition(node.condition, False, to_end)
            body = self.label()
            loop = self.loop_body(node.body)
            # `continue` goes to the counting jump, which does the update.
            self.patch_all(loop["continue"], self.label())
            self.emit(op, [counter, limit, body], self.site(node.update))
            self.patch_all(to_end + loop["break"], self.label())
            self.scopes.pop()
            return
        to_test = self.emit("JUMP", None)
        body = self.label()
        loop = self.loop_body(node.body)
        # `continue` runs the update, then the test.
        self.patch_all(loop["continue"], self.label())
        self.generate_statement(node.update)
        self.patch(to_test, self.label())
        to_body = []
        self.condition(node.condition, True, to_body)
        self.patch_all(to_body, body)
        self.patch_all(loop["break"], self.label())
        self.scopes.pop()

    def generate_call_statement(self, node):
        if getattr(node, "method_of", None) is not None:
            self.expression(node)  # `move(1)` inside a method
            return
        if self.is_len(node):
            self.expression(node)  # len(xs); on its own: its value is unused
            return
        returns_value = self.function_types.get(node.name, (None, None))[1] != "VOID_TYPE"
        self.call(node, None, keep_result=returns_value)

    def generate_import(self, node):
        # `import gexo.zen;` prints the Zen of Gexo, once (like `import this`).
        if self.zen_printed:
            return
        self.zen_printed = True
        register = self.temp()
        self.emit("LOAD_CONST", [register, ZEN_OF_GEXO])
        self.emit("PRINT", register)

    def generate_return(self, node):
        if node.value is None:
            # A constructor hands back the new object (`this`, register 0).
            self.emit("RETURN", 0 if self.in_constructor else None)
            return
        self.emit("RETURN", self.expression(node.value))


# ---------------------------------------------------------------- optimizer
#
# optimize_program() improves the finished bytecode without changing what a
# program does: the same output and the same runtime errors at the same
# point. It works on the instruction lists:
#
# * inlining: a call to a small function that makes no calls itself is
#   replaced by the function's code, when that call can never be the one
#   that goes past the call depth limit (see inline_calls);
# * constant folding and propagation: `2 * 3` becomes 6, and an operand that
#   is a known constant turns `ADD_INT` into `ADD_INT_K`. Anything that could
#   fail (int overflow, division by zero) is left for the GVM to do;
# * copy propagation: a register that is just a copy of another is read
#   from the original, so the copy can go;
# * dead code: instructions that are never reached, and results nobody
#   reads (only for instructions that can never fail);
# * jumps: a jump to a jump goes straight to the end target, a jump to the
#   next instruction goes away, and `if x jump A; jump B; A:` becomes
#   `if not x jump B`;
# * peephole: `ADD_INT [t, a, b]; MOVE [d, t]` becomes `ADD_INT [d, a, b]`
#   when `t` is not used afterwards.

# Instruction shapes (how the argument list is laid out).
SHAPE = {}
for _op in ("ADD_INT", "SUB_INT", "MUL_INT", "DIV_INT", "MOD_INT", "ADD_FLOAT", "SUB_FLOAT",
            "MUL_FLOAT", "DIV_FLOAT", "MOD_FLOAT", "CONCAT", "LT_INT", "LE_INT", "EQ_INT",
            "NE_INT", "LT_FLOAT", "LE_FLOAT", "EQ_FLOAT", "NE_FLOAT", "EQ", "NE"):
    SHAPE[_op] = "drr"  # [d, a, b]
for _op in ("ADD_INT_K", "SUB_INT_K", "MUL_INT_K", "DIV_INT_K", "MOD_INT_K", "ADD_FLOAT_K",
            "SUB_FLOAT_K", "MUL_FLOAT_K", "DIV_FLOAT_K", "RSUB_FLOAT_K", "RDIV_FLOAT_K", "CONCAT_K"):
    SHAPE[_op] = "drk"  # [d, a, k]
for _op in ("MOVE", "NEG_INT", "NEG_FLOAT", "NOT", "INT_TO_FLOAT", "INT_TO_CHAR", "CHAR_TO_STRING"):
    SHAPE[_op] = "dr"  # [d, s]
for _op in ("JUMP_IF_LT_INT", "JUMP_IF_LE_INT", "JUMP_IF_EQ_INT", "JUMP_IF_NE_INT"):
    SHAPE[_op] = "rrt"  # [a, b, t]
for _op in ("JUMP_IF_LT_INT_K", "JUMP_IF_LE_INT_K", "JUMP_IF_GT_INT_K", "JUMP_IF_GE_INT_K",
            "JUMP_IF_EQ_INT_K", "JUMP_IF_NE_INT_K"):
    SHAPE[_op] = "rkt"  # [a, k, t]
for _op in ("INC_JUMP_IF_LT_INT_K", "INC_JUMP_IF_LE_INT_K", "DEC_JUMP_IF_GT_INT_K",
            "DEC_JUMP_IF_GE_INT_K"):
    SHAPE[_op] = "loopk"  # [a, k, t], also writes a
for _op in ("INC_JUMP_IF_LT_INT", "INC_JUMP_IF_LE_INT", "DEC_JUMP_IF_GT_INT", "DEC_JUMP_IF_GE_INT"):
    SHAPE[_op] = "loopr"  # [a, b, t], also writes a
SHAPE.update({
    "LOAD_CONST": "dk", "GET_GLOBAL": "dg", "SET_GLOBAL": "gr", "JUMP": "t",
    "JUMP_IF_TRUE": "rt", "JUMP_IF_FALSE": "rt", "CALL": "call", "RETURN": "ret",
    "BUILTIN": "builtin",
    "C_CALL": "builtin",  # [name, first, argc, d], like BUILTIN
    "PRINT": "print", "PRINTLN": "print", "PRINTLN_EMPTY": "none", "HALT": "end", "ERROR": "end",
})
# Arrays (a register holds a reference: copying it shares the array, and
# ARR_SET/ARR_PUSH/ARR_POP change the array, never a register's value).
for _kind_name in ("INT", "FLOAT", "BOOL", "STR", "ARR"):
    SHAPE["ARR_GET_" + _kind_name] = "arr_drr"  # [d, a, i]
    SHAPE["ARR_POP_" + _kind_name] = "arr_dr"  # [d, a]
# Objects: like arrays, a register holds a reference.
for _kind_name in ("INT", "FLOAT", "BOOL", "STR", "REF"):
    SHAPE["OBJ_GET_" + _kind_name] = "arr_objget"  # [d, o, "Class", field]
SHAPE.update({
    "OBJ_NEW": "arr_objnew",  # [d, "Class"]
    "OBJ_NULL": "arr_objnull",  # [d]
    "OBJ_SET": "arr_objset",  # [o, "Class", field, s]
    "OBJ_CHECK": "arr_objcheck",  # [o, "Class"]
})
SHAPE.update({
    "ARR_NEW": "arr_new",  # [d, "type", n]
    "ARR_LIT": "arr_lit",  # [d, "type", first, count]
    "ARR_LEN": "arr_dr",  # [d, a]
    "ARR_SET": "arr_rrr",  # [a, i, s]
    "ARR_PUSH": "arr_rr",  # [a, s]
})
# Python (compiler/codegen_py.py): [d, ...], d may be null. They never
# change a Gexo register other than d, but can always fail.
for _op in ("PY_IMPORT", "PY_GETATTR", "PY_CALL", "PY_CALL_METHOD", "PY_GETITEM", "PY_FROM",
            "PY_TO", "PY_LIST", "PY_LEN", "PY_EQ"):
    SHAPE[_op] = "py"

# Instructions that can never fail, so they can go if their result is unused.
NEVER_FAIL = {
    "MOVE", "LOAD_CONST", "NOT", "NEG_FLOAT", "INT_TO_FLOAT", "CHAR_TO_STRING", "ADD_FLOAT", "SUB_FLOAT",
    "MUL_FLOAT", "ADD_FLOAT_K", "SUB_FLOAT_K", "MUL_FLOAT_K", "RSUB_FLOAT_K", "CONCAT",
    "CONCAT_K", "LT_INT", "LE_INT", "EQ_INT", "NE_INT", "LT_FLOAT", "LE_FLOAT", "EQ_FLOAT",
    "NE_FLOAT", "EQ", "NE", "ARR_LIT", "ARR_LEN", "OBJ_NEW", "OBJ_NULL",
}

# Exact opposites of the int compare-and-jump instructions.
NEGATED_JUMP = {
    "JUMP_IF_TRUE": "JUMP_IF_FALSE", "JUMP_IF_FALSE": "JUMP_IF_TRUE",
    "JUMP_IF_LT_INT_K": "JUMP_IF_GE_INT_K", "JUMP_IF_GE_INT_K": "JUMP_IF_LT_INT_K",
    "JUMP_IF_LE_INT_K": "JUMP_IF_GT_INT_K", "JUMP_IF_GT_INT_K": "JUMP_IF_LE_INT_K",
    "JUMP_IF_EQ_INT_K": "JUMP_IF_NE_INT_K", "JUMP_IF_NE_INT_K": "JUMP_IF_EQ_INT_K",
    "JUMP_IF_EQ_INT": "JUMP_IF_NE_INT", "JUMP_IF_NE_INT": "JUMP_IF_EQ_INT",
}

# A jump that never jumps (its test is known to be false).
NEVER = "never"

# Inline only functions with at most this many instructions.
INLINE_LIMIT = 40
MAX_FRAMES = 1000


def _jump_target(instr):
    op, arg = instr
    shape = SHAPE.get(op)
    if shape == "t":
        return arg
    if shape in ("rt", "rrt", "rkt", "loopk", "loopr"):
        return arg[-1]
    return None


def _with_target(instr, target):
    op, arg = instr
    if SHAPE[op] == "t":
        return _keep(instr, (op, target))
    return _keep(instr, (op, list(arg[:-1]) + [target]))


# Builtins (see std/*.gx and gvm/src/builtins.rs) that only compute a value
# and can never fail, so an unused call can go. Everything else (files,
# input, parsing, ...) always stays where it is.
PURE_BUILTINS = {
    "math.fpow", "math.sqrt", "math.floor", "math.ceil", "math.round", "math.sin", "math.cos",
    "math.tan", "math.log", "math.exp", "math.to_float", "strings.len", "strings.upper",
    "strings.lower", "strings.trim", "strings.index_of", "strings.starts_with",
    "strings.ends_with", "strings.from_int", "strings.from_float",
}


def _never_fails(instr):
    op, arg = instr
    if op in NEVER_FAIL:
        return True
    if op == "BUILTIN":
        return arg[0] in PURE_BUILTINS
    if op == "DIV_FLOAT_K":
        return arg[2] != 0.0
    if op == "MOD_INT_K":
        return arg[2] != 0
    if op == "DIV_INT_K":
        return arg[2] not in (0, -1)
    return False


class _Function:
    """One function's code, with what each instruction reads and writes."""

    def __init__(self, code, is_main, globals_count):
        self.code = list(code)
        self.is_main = is_main
        self.globals = globals_count

    def reads(self, instr):
        op, arg = instr
        shape = SHAPE[op]
        if shape in ("drr",):
            return [arg[1], arg[2]]
        if shape in ("drk", "dr"):
            return [arg[1]]
        if shape.startswith("arr_"):
            return _array_reads(op, arg)
        if shape in ("rrt", "loopr"):
            return [arg[0], arg[1]]
        if shape in ("rkt", "loopk", "rt"):
            return [arg[0]]
        if shape == "gr":
            return [arg[1]]
        if shape in ("ret", "print"):
            return [] if arg is None else [arg]
        if shape == "builtin":
            return list(range(arg[1], arg[1] + arg[2]))
        if shape == "py":
            return codegen_py.py_reads(op, arg)
        if shape == "call":
            args = list(range(arg[1], arg[1] + arg[2]))
            if self.is_main:
                # The called function may read any global.
                args += range(self.globals)
            return args
        return []

    def writes(self, instr):
        """Registers the instruction surely sets."""
        op, arg = instr
        shape = SHAPE[op]
        if shape in ("drr", "drk", "dr", "dk", "dg") + ARRAY_RESULT:
            return [arg[0]]
        if shape in ("loopk", "loopr"):
            return [arg[0]]
        if shape in ("call", "builtin") and arg[3] is not None:
            return [arg[3]]
        if shape == "py" and arg[0] is not None:
            return [arg[0]]
        return []

    def successors(self, i):
        op, arg = self.code[i]
        shape = SHAPE[op]
        if shape == "t":
            return [arg]
        if shape in ("ret", "end"):
            return []
        target = _jump_target(self.code[i])
        if target is not None:
            return [i + 1, target]
        return [i + 1]

    def jump_targets(self):
        return {t for t in map(_jump_target, self.code) if t is not None}

    # ---- passes ----

    def compact(self, keep):
        """Keeps the instructions where keep[i] is true and fixes the jumps."""
        new_index = []
        count = 0
        for i in range(len(self.code)):
            new_index.append(count)
            if keep[i]:
                count += 1
        new_index.append(count)
        code = []
        for i, instr in enumerate(self.code):
            if keep[i]:
                target = _jump_target(instr)
                if target is not None:
                    instr = _with_target(instr, new_index[target])
                code.append(instr)
        changed = len(code) != len(self.code)
        self.code = code
        return changed

    def remove_unreachable(self):
        seen = [False] * len(self.code)
        work = [0] if self.code else []
        while work:
            i = work.pop()
            if i >= len(self.code) or seen[i]:
                continue
            seen[i] = True
            work.extend(self.successors(i))
        return self.compact(seen)

    def simplify_jumps(self):
        changed = False
        code = self.code
        for i, instr in enumerate(code):
            target = _jump_target(instr)
            if target is None:
                continue
            # Follow jumps to jumps (stop at loops).
            seen = {i}
            while target < len(code) and code[target][0] == "JUMP" and target not in seen:
                seen.add(target)
                target = code[target][1]
            if target != _jump_target(instr):
                code[i] = _with_target(instr, target)
                changed = True
            if instr[0] == "JUMP" and target < len(code) and code[target][0] in ("RETURN", "HALT"):
                code[i] = code[target]
                changed = True
        # `if x jump A; jump B; A:` -> `if not x jump B`
        targets = self.jump_targets()
        keep = [True] * len(code)
        for i in range(len(code) - 1):
            op = code[i][0]
            if (op in NEGATED_JUMP and _jump_target(code[i]) == i + 2 and code[i + 1][0] == "JUMP"
                    and i + 1 not in targets and keep[i]):
                code[i] = _with_target((NEGATED_JUMP[op], code[i][1]), code[i + 1][1])
                keep[i + 1] = False
                changed = True
        # A jump to the next instruction does nothing (compare-and-jumps
        # cannot fail; counting jumps change their counter, so they stay).
        for i, instr in enumerate(code):
            if (keep[i] and _jump_target(instr) == i + 1
                    and SHAPE[instr[0]] in ("t", "rt", "rrt", "rkt")):
                keep[i] = False
                changed = True
        self.compact(keep)
        return changed

    def liveness(self):
        """live[i]: the registers that may be read after instruction i."""
        n = len(self.code)
        live_in = [set() for _ in range(n + 1)]
        live_out = [set() for _ in range(n)]
        changed = True
        while changed:
            changed = False
            for i in range(n - 1, -1, -1):
                out = set()
                for j in self.successors(i):
                    if j < n:
                        out |= live_in[j]
                instr = self.code[i]
                new_in = (out - set(self.writes(instr))) | set(self.reads(instr))
                if out != live_out[i] or new_in != live_in[i]:
                    live_out[i], live_in[i] = out, new_in
                    changed = True
        return live_out

    def remove_dead_stores(self):
        live = self.liveness()
        targets = self.jump_targets()
        keep = [True] * len(self.code)
        changed = False
        for i, instr in enumerate(self.code):
            op, arg = instr
            if op == "MOVE" and arg[0] == arg[1]:
                keep[i] = False
            elif _never_fails(instr) and not set(self.writes(instr)) & live[i]:
                keep[i] = False
            # `OP [t, ...]; MOVE [d, t]` -> `OP [d, ...]` if t is not used later.
            elif (op == "MOVE" and i > 0 and keep[i - 1] and i not in targets
                  and arg[1] not in live[i] and arg[0] != arg[1]):
                prev_op, prev_arg = self.code[i - 1]
                shape = SHAPE[prev_op]
                prev = self.code[i - 1]
                if shape in ("drr", "drk", "dr", "dk", "dg") + ARRAY_RESULT and prev_arg[0] == arg[1]:
                    self.code[i - 1] = _keep(prev, (prev_op, [arg[0]] + list(prev_arg[1:])))
                    keep[i] = False
                elif shape in ("call", "builtin") and prev_arg[3] == arg[1]:
                    self.code[i - 1] = _keep(prev, (prev_op, list(prev_arg[:3]) + [arg[0]]))
                    keep[i] = False
                elif shape == "py" and prev_arg[0] == arg[1] and arg[1] not in codegen_py.py_reads(prev_op, prev_arg):
                    self.code[i - 1] = _keep(prev, (prev_op, [arg[0]] + list(prev_arg[1:])))
                    keep[i] = False
            if not keep[i]:
                changed = True
        self.compact(keep)
        return changed

    def known_values(self):
        """For each instruction: what is known about each register before it
        runs, as {register: ("const", kind, value) or ("copy", register)}."""
        n = len(self.code)
        states = [None] * (n + 1)
        states[0] = {}
        work = [0]
        while work:
            i = work.pop()
            if i >= n:
                continue
            after = self.transfer(i, dict(states[i]))
            for j in self.successors(i):
                if j > n:
                    continue
                old = states[j]
                if old is None:
                    merged = after
                else:
                    merged = {r: v for r, v in old.items() if r in after and _same(after[r], v)}
                if old is None or len(merged) != len(old):
                    states[j] = merged
                    work.append(j)
        return states

    def forget(self, state, register):
        state.pop(register, None)
        for r, v in list(state.items()):
            if v == ("copy", register):
                del state[r]

    def transfer(self, i, state):
        """The knowledge after instruction i, given the knowledge before it."""
        op, arg = self.code[i]
        shape = SHAPE[op]
        if shape == "call":
            first = arg[1]
            for r in list(state):
                v = state[r]
                if r >= first or (self.is_main and r < self.globals):
                    del state[r]
                elif v[0] == "copy" and (v[1] >= first or (self.is_main and v[1] < self.globals)):
                    del state[r]
            if arg[3] is not None:
                self.forget(state, arg[3])
            return state
        if shape == "gr" and self.is_main:
            # Only in hand-made code: a global register changes.
            state.clear()
            return state
        written = self.writes((op, arg))
        value = None
        if op == "LOAD_CONST":
            value = _constant(arg[1])
        elif op == "MOVE":
            # Kept as a copy even if the source is a known constant: a copy
            # stays true where two paths with different constants meet.
            source = state.get(arg[1])
            value = source if source is not None and source[0] == "copy" else ("copy", arg[1])
        elif shape in ("drr", "drk", "dr"):
            value = _fold(op, arg, state)
        for r in written:
            self.forget(state, r)
        if value is not None and written and value != ("copy", written[0]):
            state[written[0]] = value
        return state

    def propagate(self):
        """Uses known constants and copies to simplify instructions."""
        states = self.known_values()
        changed = False
        for i, instr in enumerate(self.code):
            state = states[i]
            if state is None:
                continue
            new = _rewrite(instr, state)
            if new == ("JUMP", NEVER):
                new = ("JUMP", i + 1)  # never jumps: removed later
            if new != instr:
                self.code[i] = _keep(instr, new)
                changed = True
        return changed

    def optimize(self):
        for _ in range(20):
            changed = self.remove_unreachable()
            changed |= self.propagate()
            changed |= self.simplify_jumps()
            changed |= self.remove_unreachable()
            changed |= self.remove_dead_stores()
            if not changed:
                break
        return self.code


def _constant(value):
    if value is None:
        return ("const", "null", None)
    if isinstance(value, bool):
        return ("const", "bool", value)
    if isinstance(value, int):
        return ("const", "int", value)
    if isinstance(value, float):
        return ("const", "float", value)
    if isinstance(value, str):
        return ("const", "str", value)
    return None


def _same(a, b):
    if a[0] != b[0] or a[1] != b[1]:
        return False
    if a[0] == "const" and a[1] == "float":
        return repr(a[2]) == repr(b[2])  # 0.0 and -0.0 differ
    return a[2:] == b[2:] if a[0] == "const" else True


def _known(state, register):
    """What is known about a register, looking through one copy."""
    v = state.get(register)
    if v is not None and v[0] == "copy":
        v = state.get(v[1])
    return v


def _const_of(state, register, kind):
    v = _known(state, register)
    if v is not None and v[0] == "const" and v[1] == kind:
        return v[2]
    return None


def _int_result(value):
    if INT_MIN <= value <= INT_MAX:
        return ("const", "int", value)
    return None  # overflow: leave it to the GVM, which stops with the error


def _float_result(value):
    # Only finite numbers can be written into the JSON file.
    if value == value and value not in (float("inf"), float("-inf")):
        return ("const", "float", value)
    return None


def _int_div(x, y):
    q = abs(x) // abs(y)
    return q if (x < 0) == (y < 0) else -q


def _int_op(name, x, y):
    if name == "ADD":
        return _int_result(x + y)
    if name == "SUB":
        return _int_result(x - y)
    if name == "MUL":
        return _int_result(x * y)
    if y == 0:
        return None
    if name == "DIV":
        return _int_result(_int_div(x, y))
    if name == "MOD":
        return _int_result(x - y * _int_div(x, y))
    return None


def _float_op(name, x, y):
    if name == "ADD":
        return _float_result(x + y)
    if name == "SUB":
        return _float_result(x - y)
    if name == "MUL":
        return _float_result(x * y)
    if name == "DIV" and y != 0.0:
        return _float_result(x / y)
    return None  # MOD: left to the GVM


def _compare(name, x, y):
    result = {"LT": x < y, "LE": x <= y, "EQ": x == y, "NE": x != y}[name]
    return ("const", "bool", result)


def _fold(op, arg, state):
    """The constant result of an instruction whose operands are known, or None."""
    shape = SHAPE[op]
    name, _, kind = op.partition("_")
    kind = kind.replace("_K", "")
    if shape == "drk":
        x_kind = "str" if op == "CONCAT_K" else ("int" if kind == "INT" else "float")
        x = _const_of(state, arg[1], x_kind)
        if x is None:
            return None
        k = arg[2]
        if op == "CONCAT_K":
            return ("const", "str", x + k)
        if kind == "INT":
            return _int_op(name, x, k)
        if name == "RSUB":
            return _float_result(k - x)
        if name == "RDIV":
            return _float_result(k / x) if x != 0.0 else None
        return _float_op(name, x, float(k))
    if shape == "drr":
        if op in ("EQ", "NE", "CONCAT"):
            for kind in ("str", "bool"):
                x, y = _const_of(state, arg[1], kind), _const_of(state, arg[2], kind)
                if x is not None and y is not None:
                    if op == "CONCAT":
                        return ("const", "str", x + y) if kind == "str" else None
                    return ("const", "bool", (x == y) == (op == "EQ"))
            return None
        x_kind = "int" if kind == "INT" else "float"
        x, y = _const_of(state, arg[1], x_kind), _const_of(state, arg[2], x_kind)
        if x is None or y is None:
            return None
        if name in ("LT", "LE", "EQ", "NE"):
            return _compare(name, x, y)
        return _int_op(name, x, y) if kind == "INT" else _float_op(name, x, y)
    if shape == "dr":
        if op == "NOT":
            x = _const_of(state, arg[1], "bool")
            return None if x is None else ("const", "bool", not x)
        if op == "NEG_INT":
            x = _const_of(state, arg[1], "int")
            return None if x is None else _int_result(-x)
        if op == "NEG_FLOAT":
            x = _const_of(state, arg[1], "float")
            return None if x is None else ("const", "float", -x)
        if op == "INT_TO_FLOAT":
            x = _const_of(state, arg[1], "int")
            return None if x is None else ("const", "float", float(x))
        if op in ("INT_TO_CHAR", "CHAR_TO_STRING"):
            # An invalid code is left for the GVM, which stops with the error.
            x = _const_of(state, arg[1], "int")
            if x is None or not _is_char(x):
                return None
            return ("const", "int", x) if op == "INT_TO_CHAR" else ("const", "str", chr(x))
    return None


def _is_char(code):
    """True if `code` is a Unicode scalar value (what a char can hold)."""
    return 0 <= code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF


def _rewrite(instr, state):
    """Simplifies one instruction with what is known before it runs."""
    op, arg = instr
    shape = SHAPE[op]

    def source(r):
        v = state.get(r)
        return v[1] if v is not None and v[0] == "copy" else r

    # Copy propagation: read the original instead of the copy. Not for the
    # `a` of an in-place string append (`s += t` keeps appending in place),
    # nor for call arguments (their position is their meaning).
    if shape == "drr":
        a, b = arg[1], arg[2]
        if not (op == "CONCAT" and arg[0] == a):
            a = source(a)
        arg = [arg[0], a, source(b)]
    elif shape == "drk":
        if not (op == "CONCAT_K" and arg[0] == arg[1]):
            arg = [arg[0], source(arg[1]), arg[2]]
    elif shape == "dr":
        arg = [arg[0], source(arg[1])]
    elif shape in ("rrt",):
        arg = [source(arg[0]), source(arg[1]), arg[2]]
    elif shape in ("rkt", "rt"):
        arg = [source(arg[0])] + list(arg[1:])
    elif shape == "loopr":
        arg = [arg[0], source(arg[1]), arg[2]]
    elif shape in ("ret", "print") and arg is not None:
        arg = source(arg)
    elif shape == "gr":
        arg = [arg[0], source(arg[1])]
    elif shape.startswith("arr_"):
        arg = _array_map(op, arg, source)

    if shape in ("drr", "drk", "dr") and op != "MOVE":
        value = _fold(op, arg, state)
        if value is not None:
            return ("LOAD_CONST", [arg[0], value[2]])
    if op == "MOVE":
        v = _known(state, arg[1])
        if v is not None and v[0] == "const":
            return ("LOAD_CONST", [arg[0], v[2]])

    # A known constant operand: use the instruction with the constant built in.
    if shape == "drr" and op.endswith("_INT") and op.split("_")[0] in ARITH_OPS.values():
        name = op.split("_")[0]
        x, y = _const_of(state, arg[1], "int"), _const_of(state, arg[2], "int")
        if y is not None:
            return (name + "_INT_K", [arg[0], arg[1], y])
        if x is not None and name in ("ADD", "MUL"):
            return (name + "_INT_K", [arg[0], arg[2], x])
    if shape == "drr" and op.endswith("_FLOAT") and op.split("_")[0] in ARITH_OPS.values():
        name = op.split("_")[0]
        x, y = _const_of(state, arg[1], "float"), _const_of(state, arg[2], "float")
        if y is not None and name != "MOD":
            return (name + "_FLOAT_K", [arg[0], arg[1], y])
        if x is not None and name in ("ADD", "MUL"):
            return (name + "_FLOAT_K", [arg[0], arg[2], x])
        if x is not None and name in ("SUB", "DIV"):
            return ("R" + name + "_FLOAT_K", [arg[0], arg[2], x])
    if op == "CONCAT":
        y = _const_of(state, arg[2], "str")
        if y is not None:
            return ("CONCAT_K", [arg[0], arg[1], y])

    # Jumps whose test is known.
    if shape == "rt":
        x = _const_of(state, arg[0], "bool")
        if x is not None:
            return ("JUMP", arg[1]) if x == (op == "JUMP_IF_TRUE") else ("JUMP", NEVER)
    if shape == "rrt":
        name = op[len("JUMP_IF_"):-len("_INT")]
        x, y = _const_of(state, arg[0], "int"), _const_of(state, arg[1], "int")
        if x is not None and y is not None:
            jumps = _compare(name, x, y)[2]
            return ("JUMP", arg[2]) if jumps else ("JUMP", NEVER)
        if y is not None:
            return (f"JUMP_IF_{name}_INT_K", [arg[0], y, arg[2]])
        if x is not None:
            swapped = {"LT": "GT", "LE": "GE"}.get(name, name)
            return (f"JUMP_IF_{swapped}_INT_K", [arg[1], x, arg[2]])
    if shape == "rkt":
        name = op[len("JUMP_IF_"):-len("_INT_K")]
        x = _const_of(state, arg[0], "int")
        if x is not None:
            k = arg[1]
            jumps = {"LT": x < k, "LE": x <= k, "GT": x > k, "GE": x >= k, "EQ": x == k, "NE": x != k}[name]
            return ("JUMP", arg[2]) if jumps else ("JUMP", NEVER)
    if shape == "loopr":
        y = _const_of(state, arg[1], "int")
        if y is not None:
            return (op + "_K", [arg[0], y, arg[2]])
    return (op, arg)


# ---- inlining ----

def _map_registers(instr, f):
    """The instruction with every register number r replaced by f(r)."""
    return _keep(instr, _map_registers_plain(instr, f))


def _map_registers_plain(instr, f):
    op, arg = instr
    shape = SHAPE[op]
    if shape == "drr":
        return (op, [f(arg[0]), f(arg[1]), f(arg[2])])
    if shape in ("drk", "rrt", "loopr"):
        if shape == "drk":
            return (op, [f(arg[0]), f(arg[1]), arg[2]])
        return (op, [f(arg[0]), f(arg[1]), arg[2]])
    if shape == "dr":
        return (op, [f(arg[0]), f(arg[1])])
    if shape in ("dk", "dg"):
        return (op, [f(arg[0]), arg[1]])
    if shape == "gr":
        return (op, [arg[0], f(arg[1])])
    if shape in ("rkt", "loopk", "rt"):
        return (op, [f(arg[0])] + list(arg[1:]))
    if shape in ("ret", "print"):
        return (op, None if arg is None else f(arg))
    if shape == "builtin":
        # The arguments are consecutive registers, so they stay consecutive.
        return (op, [arg[0], f(arg[1]), arg[2], None if arg[3] is None else f(arg[3])])
    if shape.startswith("arr_"):
        return (op, _array_map(op, arg, f, also_result=True))
    if shape == "py":
        return (op, codegen_py.py_map(op, arg, f))
    return instr


# Array shapes whose first register is the result.
ARRAY_RESULT = ("arr_drr", "arr_dr", "arr_new", "arr_lit", "arr_objget", "arr_objnew", "arr_objnull")


def _array_reads(op, arg):
    shape = SHAPE[op]
    if shape == "arr_drr":
        return [arg[1], arg[2]]
    if shape == "arr_dr":
        return [arg[1]]
    if shape == "arr_new":
        return [arg[2]]
    if shape == "arr_lit":
        return list(range(arg[2], arg[2] + arg[3]))
    if shape in ("arr_objnew", "arr_objnull"):
        return []
    if shape == "arr_objget":
        return [arg[1]]
    if shape == "arr_objset":
        return [arg[0], arg[3]]
    if shape == "arr_objcheck":
        return [arg[0]]
    return list(arg)  # arr_rrr, arr_rr


def _array_map(op, arg, f, also_result=False):
    """The argument of an array instruction with f applied to the registers
    it reads (and, with also_result, the one it writes). ARR_LIT's
    elements are positional, so they move only with also_result."""
    shape = SHAPE[op]
    d = f(arg[0]) if also_result else arg[0]
    if shape == "arr_drr":
        return [d, f(arg[1]), f(arg[2])]
    if shape == "arr_dr":
        return [d, f(arg[1])]
    if shape == "arr_new":
        return [d, arg[1], f(arg[2])]
    if shape == "arr_lit":
        if not also_result:
            return list(arg)
        return [d, arg[1], f(arg[2]) if arg[3] else d, arg[3]]
    if shape == "arr_objnew":
        return [d, arg[1]]
    if shape == "arr_objnull":
        return [d]
    if shape == "arr_objget":
        return [d, f(arg[1]), arg[2], arg[3]]
    if shape == "arr_objset":
        return [f(arg[0]), arg[1], arg[2], f(arg[3])]
    if shape == "arr_objcheck":
        return [f(arg[0]), arg[1]]
    return [f(r) for r in arg]  # arr_rrr, arr_rr


def _call_depths(functions):
    """How many calls deep each function can run (frames below it), or None
    if it never runs, or INFINITE if recursion can make it any depth."""
    graph = {name: [arg[0] for op, arg in fn["code"] if op == "CALL" and arg[0] in functions]
             for name, fn in functions.items()}
    depth = {name: None for name in functions}
    depth["<main>"] = 0
    unbounded = set()
    for round_ in range(len(functions) + 1):
        for f in functions:
            if depth[f] is None:
                continue
            for g in graph[f]:
                if depth[g] is None or depth[g] < depth[f] + 1:
                    depth[g] = depth[f] + 1
                    if round_ == len(functions):
                        unbounded.add(g)  # still growing: a cycle
    work = list(unbounded)
    while work:
        f = work.pop()
        for g in graph[f]:
            if g not in unbounded:
                unbounded.add(g)
                work.append(g)
    for f in unbounded:
        depth[f] = INFINITE
    return depth


INFINITE = float("inf")


def _inlinable(fn):
    code = fn["code"]
    if not code or len(code) > INLINE_LIMIT:
        return False
    if any(op not in SHAPE or op in ("CALL", "HALT") for op, _ in code):
        return False
    # It must not run off its end (that is an error in the GVM).
    if code[-1][0] not in ("RETURN", "JUMP", "ERROR"):
        return False
    return all(_jump_target(instr) != len(code) for instr in code)


def _inline_call(caller, i, callee, is_main, global_registers):
    """Replaces the CALL at caller["code"][i] with the callee's code."""
    _, (name, first, argc, d) = caller["code"][i]
    call_site = _site_of(caller["code"][i])
    body_code = callee["code"]
    # Where each instruction of the callee starts in the new code.
    sizes = [2 if op == "RETURN" else 1 for op, _ in body_code]
    starts = [i]
    for size in sizes:
        starts.append(starts[-1] + size)
    end = starts[-1]
    shift = lambda r: r + first  # noqa: E731
    body = []
    for j, instr in enumerate(body_code):
        op, arg = instr
        if op == "RETURN":
            if d is not None:
                if arg is None:
                    body.append(("LOAD_CONST", [d, None]))
                else:
                    body.append(("MOVE", [d, shift(arg)]))
            else:
                body.append(("JUMP", starts[j] + 1))  # nothing to hand back
            body.append(("JUMP", end))
            continue
        if is_main and op == "GET_GLOBAL":
            body.append(("MOVE", [shift(arg[0]), global_registers[arg[1]]]))
            continue
        if is_main and op == "SET_GLOBAL":
            body.append(("MOVE", [global_registers[arg[0]], shift(arg[1])]))
            continue
        instr = _map_registers(instr, shift)
        target = _jump_target(instr)
        if target is not None:
            instr = _with_target(instr, starts[target])
        site = _site_of(instr)
        if site is not None and call_site is not None:
            # An error here happened inside the call: remember it.
            call = (call_site[0],) + call_site[1:4] + (call_site[6],)
            instr = _at(tuple(instr), site[:5] + (site[5] + (call,) + call_site[5],) + site[6:])
        body.append(instr)
    grow = len(body) - 1
    code = []
    for k, instr in enumerate(caller["code"]):
        if k == i:
            code.extend(body)
            continue
        target = _jump_target(instr)
        if target is not None and target > i:
            instr = _with_target(instr, target + grow)
        code.append(instr)
    caller["code"] = code
    caller["registers"] = max(caller["registers"], first + callee["registers"])


def inline_calls(functions, global_registers):
    """Inlines calls to small functions that make no calls themselves.

    A call is only inlined where it can never be the one that goes past the
    GVM's limit of 1000 frames: the calling function must not be reachable
    through recursion, so its depth is known and small. Recursive calls are
    never inlined, so a program that recurses too deep still stops with
    `Maximum call depth exceeded` at the same point.
    """
    for _ in range(len(functions) + 1):
        depths = _call_depths(functions)
        changed = False
        for name, fn in functions.items():
            depth = depths[name]
            if depth is None or depth == INFINITE or depth + 1 >= MAX_FRAMES:
                continue
            i = 0
            while i < len(fn["code"]):
                op, arg = fn["code"][i]
                callee = functions.get(arg[0]) if op == "CALL" else None
                if callee is not None and arg[0] != "<main>" and _inlinable(callee):
                    _inline_call(fn, i, callee, name == "<main>", global_registers)
                    changed = True
                i += 1
        if not changed:
            break


def _drop_unused_module_functions(functions, program, main_module):
    """Leaves out the functions of imported modules that nothing calls any
    more (after inlining), so importing `math` does not put all of it into
    the bytecode. The main file's functions always stay."""
    module_functions = {
        stmt.name for stmt in program.statements
        if type(stmt).__name__ == "FunctionDef"
        and getattr(stmt, "origin", main_module) is not main_module
    }
    if not module_functions:
        return
    used = set()
    work = ["<main>"] + [name for name in functions if name not in module_functions]
    while work:
        name = work.pop()
        if name in used or name not in functions:
            continue
        used.add(name)
        work.extend(arg[0] for op, arg in functions[name]["code"] if op == "CALL")
    for name in list(functions):
        if name in module_functions and name not in used:
            del functions[name]


def optimize_program(functions, globals_count, global_registers):
    """Optimizes every function (see the notes above). Changes `functions`."""
    known = all(op in SHAPE for fn in functions.values() for op, _ in fn["code"])
    if not known:
        return

    def local(name):
        fn = functions[name]
        f = _Function(fn["code"], name == "<main>", globals_count)
        fn["code"] = f.optimize()

    for name in functions:
        local(name)
    inline_calls(functions, global_registers)
    for name in functions:
        local(name)


def _format_instruction(instr):
    op, arg = instr
    if arg is None:
        return f"({op})"
    return f"({op}, {arg!r})"


def disassemble(program):
    lines = []
    for name, info in (getattr(program, "classes", None) or {}).items():
        fields = ", ".join(f"{t} {n}" for n, t in info["fields"])
        lines.append(f"class {name} {{ {fields} }}")
        lines.append("")
    for name, fn in program.items():
        params = ", ".join(fn.get("params", []))
        lines.append(f"{name}({params}):")
        names = ", ".join(f"r{i}={n}" for i, n in enumerate(fn.get("locals", [])))
        if "registers" in fn:
            lines.append(f"  registers: {fn['registers']}" + (f" ({names})" if names else ""))
        for i, instr in enumerate(fn["code"]):
            lines.append(f"  {i:3}: {_format_instruction(instr)}")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    import os
    import sys

    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)

    from compiler.lexer import lex
    from compiler.parser import Parser
    from compiler.semantic import SemanticAnalyzer

    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "examples", "hello.gx")
    with open(path, "r") as f:
        source = f.read()
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    gen = CodeGenerator()
    bytecode = gen.generate(program)
    print(disassemble(bytecode))


codegen_objects._jump_target = _jump_target
