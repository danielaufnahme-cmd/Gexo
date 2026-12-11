"""Turns the checked AST into GVM bytecode (format version 4).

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
"""

try:
    from compiler.ast_nodes import FunctionDef, Program
except ImportError:
    from ast_nodes import FunctionDef, Program


DEFAULT_VALUES = {
    "INT_TYPE": 0,
    "FLOAT_TYPE": 0.0,
    "STRING_TYPE": "",
    "BOOL_TYPE": False,
}

LITERAL_TYPES = {
    "INTEGER": "INT_TYPE",
    "FLOAT": "FLOAT_TYPE",
    "STRING": "STRING_TYPE",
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
OVERFLOW = "Integer overflow (the number is too big for an int)"


class _Node:
    """A tiny stand-in AST node, used to rewrite `x += e` as `x = x + e`."""

    def __init__(self, kind, **fields):
        self.kind = kind
        self.__dict__.update(fields)


def _kind(node):
    return node.kind if isinstance(node, _Node) else type(node).__name__


class CodeGenerator:
    def __init__(self):
        self.functions = {}
        self.function_types = {}  # name -> (param types, return type)
        self.global_types = {}
        self.global_registers = {}
        self.current_function = None

    def generate(self, program):
        if not isinstance(program, Program):
            # tolerate dual-import (script vs package) class identity mismatch
            if type(program).__name__ != "Program" or not hasattr(program, "statements"):
                raise TypeError("generate() expects a Program AST node")

        for stmt in program.statements:
            if type(stmt).__name__ == "FunctionDef":
                self.function_types[stmt.name] = (
                    [p["type"] for p in stmt.parameters],
                    stmt.return_type,
                )

        # Every global exists from the start with its default value, even one
        # declared inside a function that has not run yet. In <main> the
        # globals are registers 0, 1, 2, ...
        self.global_types = self.collect_globals(program.statements, True)
        self.global_registers = {name: i for i, name in enumerate(self.global_types)}

        top_level = [s for s in program.statements if type(s).__name__ != "FunctionDef"]
        self.begin_function("<main>", [], list(self.global_types), top_level)
        for name, var_type in self.global_types.items():
            self.emit_constant(self.global_registers[name], DEFAULT_VALUES[var_type])

        for stmt in program.statements:
            if isinstance(stmt, FunctionDef) or type(stmt).__name__ == "FunctionDef":
                saved = self.save_function()
                self.generate_function(stmt)
                self.restore_function(saved)
            else:
                self.generate_statement(stmt)
        self.emit("HALT")
        main = self.end_function([])
        main["globals"] = len(self.global_types)
        self.functions["<main>"] = main
        self.current_function = None
        return self.functions

    # ---- helpers ----

    def emit(self, op, arg=None):
        self.code.append((op, arg))
        return len(self.code) - 1

    def label(self):
        return len(self.code)

    def patch(self, index, target):
        # The jump target is always the last item of the argument.
        op, arg = self.code[index]
        if isinstance(arg, list):
            arg = arg[:-1] + [target]
        else:
            arg = target
        self.code[index] = (op, arg)

    def save_function(self):
        return (self.current_function, self.code, self.scopes, self.registers,
                self.names, self.temp_top, self.max_registers)

    def restore_function(self, saved):
        (self.current_function, self.code, self.scopes, self.registers,
         self.names, self.temp_top, self.max_registers) = saved

    def begin_function(self, name, params, fixed_names, body):
        """Gives every named variable of a function its own register.

        `fixed_names` come first (parameters, or the globals for <main>),
        then each local variable name declared anywhere in the body.
        Two variables with the same name in different blocks share a register.
        Temporaries go above all of them.
        """
        self.current_function = name
        self.code = []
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
            elif kind == "For":
                self.collect_locals([stmt.init], True, found)
                self.collect_locals(stmt.body, True, found)
        return found

    def collect_globals(self, statements, top_level, found=None):
        if found is None:
            found = {}
        for stmt in statements:
            kind = type(stmt).__name__
            if kind == "VariableDeclaration":
                if (stmt.is_global or top_level) and stmt.name not in found:
                    found[stmt.name] = stmt.type
            elif kind == "FunctionDef":
                self.collect_globals(stmt.body, False, found)
            elif kind == "If":
                self.collect_globals(stmt.body, False, found)
                if stmt.else_body is not None:
                    self.collect_globals(stmt.else_body, False, found)
            elif kind == "While":
                self.collect_globals(stmt.body, False, found)
            elif kind == "For":
                self.collect_globals([stmt.init], False, found)
                self.collect_globals(stmt.body, False, found)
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
        if kind == "Literal":
            return LITERAL_TYPES[node.type]
        if kind == "Identifier":
            return self.lookup(node.name)[2]
        if kind == "FunctionCall":
            if node.name not in self.function_types:
                raise ValueError(f"Unknown function: {node.name}")
            return self.function_types[node.name][1]
        if kind == "UnaryOp":
            return "BOOL_TYPE" if node.operator == "NOT" else self.type_of(node.operand)
        if kind in ("BinaryOp", "_Binary"):
            if node.operator in ARITH_OPS:
                left, right = self.type_of(node.left), self.type_of(node.right)
                if left == "STRING_TYPE":
                    return "STRING_TYPE"
                if "FLOAT_TYPE" in (left, right):
                    return "FLOAT_TYPE"
                return "INT_TYPE"
            return "BOOL_TYPE"
        raise ValueError(f"Unknown expression node: {node!r}")

    def has_call(self, node):
        kind = _kind(node)
        if kind == "FunctionCall":
            return True
        if kind == "UnaryOp":
            return self.has_call(node.operand)
        if kind in ("BinaryOp", "_Binary"):
            return self.has_call(node.left) or self.has_call(node.right)
        return False

    # ---- constants ----

    def literal_value(self, node):
        if node.type == "INTEGER":
            return int(node.value)
        if node.type == "FLOAT":
            return float(node.value)
        if node.type == "STRING":
            return node.value
        if node.type == "TRUE":
            return True
        if node.type == "FALSE":
            return False
        raise ValueError(f"Unknown literal type: {node.type}")

    def constant(self, node):
        """The value of a literal or a negated number literal, else None."""
        kind = _kind(node)
        if kind == "Literal":
            return (self.literal_value(node),)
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

    def emit_constant(self, dst, value):
        if type(value) is int and not INT_MIN <= value <= INT_MAX:
            self.emit("ERROR", OVERFLOW)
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
            # Implicit return if control can fall off the end.
            if not self.code or self.code[-1][0] != "RETURN":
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

        if kind == "Identifier":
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
            self.emit_constant(dst, value[0])
            return dst

        if kind == "UnaryOp":
            mark = self.temp_top
            operand = self.expression(node.operand)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            if node.operator == "NOT":
                self.emit("NOT", [dst, operand])
            elif node.operator == "MINUS":
                op = "NEG_FLOAT" if self.type_of(node.operand) == "FLOAT_TYPE" else "NEG_INT"
                self.emit(op, [dst, operand])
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

        if kind == "FunctionCall":
            return self.call(node, dst, keep_result=True)

        raise ValueError(f"Unknown expression node: {node!r}")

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

        if left_type == "STRING_TYPE":
            k = self.constant(node.right)
            if k is not None:
                a = self.expression(node.left)
                self.temp_top = mark
                dst = self.temp() if dst is None else dst
                self.emit("CONCAT_K", [dst, a, k[0]])
                return dst
            a, b = self.operands(node.left, node.right, False)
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
                self.emit(op + "_INT_K", [dst, a, k])
                return dst
            a, b = self.operands(left, right, False)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit(op + "_INT", [dst, a, b])
            return dst

        # Floats; an int side is turned into a float first.
        k = self.float_constant(node.right)
        if k is not None and op != "MOD":
            a = self.operand(node.left, True)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit(op + "_FLOAT_K", [dst, a, k])
            return dst
        k = self.float_constant(node.left)
        if k is not None and op != "MOD":
            # k + x is x + k; k - x and k / x have their own instructions.
            a = self.operand(node.right, True)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            name = {"SUB": "RSUB", "DIV": "RDIV"}.get(op, op)
            self.emit(name + "_FLOAT_K", [dst, a, k])
            return dst
        a, b = self.operands(node.left, node.right, True)
        self.temp_top = mark
        dst = self.temp() if dst is None else dst
        self.emit(op + "_FLOAT", [dst, a, b])
        return dst

    def comparison_kind(self, node):
        left_type, right_type = self.type_of(node.left), self.type_of(node.right)
        if left_type == "INT_TYPE" and right_type == "INT_TYPE":
            return "INT"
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
        self.emit("CALL", [node.name, first, len(node.arguments), result])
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
        }.get(n)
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
            self.emit_constant(where[1], DEFAULT_VALUES[node.type])
        else:
            register = self.temp()
            self.emit_constant(register, DEFAULT_VALUES[node.type])
            self.emit("SET_GLOBAL", [where[1], register])

    def generate_assignment(self, node):
        where = self.lookup(node.name)
        if node.operator == "EQUALS":
            self.assign(where, node.value)
            return
        if node.operator in COMPOUND_OPS:
            identifier = _Node("Identifier", name=node.name)
            value = _Node("_Binary", operator=COMPOUND_OPS[node.operator],
                          left=identifier, right=node.value)
            self.assign(where, value)
            return
        raise ValueError(f"Unknown assignment operator: {node.operator}")

    def generate_increment(self, node):
        if node.operator not in ("PLUS_PLUS", "MINUS_MINUS"):
            raise ValueError(f"Unknown increment operator: {node.operator}")
        one = _Node("Literal", type="INTEGER", value="1")
        identifier = _Node("Identifier", name=node.name)
        operator = "PLUS" if node.operator == "PLUS_PLUS" else "MINUS"
        value = _Node("_Binary", operator=operator, left=identifier, right=one)
        self.assign(self.lookup(node.name), value)

    def generate_print(self, node):
        if node.value is None:
            # println() with no argument
            self.emit("PRINTLN_EMPTY")
            return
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

    def generate_while(self, node):
        # The test sits at the bottom, so each round costs one jump.
        to_test = self.emit("JUMP", None)
        body = self.label()
        self.block(node.body)
        self.patch(to_test, self.label())
        to_body = []
        self.condition(node.condition, True, to_body)
        for jump in to_body:
            self.patch(jump, body)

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
            self.block(node.body)
            self.emit(op, [counter, limit, body])
            for jump in to_end:
                self.patch(jump, self.label())
            self.scopes.pop()
            return
        to_test = self.emit("JUMP", None)
        body = self.label()
        self.block(node.body)
        self.generate_statement(node.update)
        self.patch(to_test, self.label())
        to_body = []
        self.condition(node.condition, True, to_body)
        for jump in to_body:
            self.patch(jump, body)
        self.scopes.pop()

    def generate_call_statement(self, node):
        returns_value = self.function_types.get(node.name, (None, None))[1] != "VOID_TYPE"
        self.call(node, None, keep_result=returns_value)

    def generate_return(self, node):
        if node.value is None:
            self.emit("RETURN", None)
            return
        self.emit("RETURN", self.expression(node.value))


def _format_instruction(instr):
    op, arg = instr
    if arg is None:
        return f"({op})"
    return f"({op}, {arg!r})"


def disassemble(program):
    lines = []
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
