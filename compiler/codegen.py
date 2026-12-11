try:
    from compiler.ast_nodes import (
        Assignment,
        BinaryOp,
        For,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        UnaryOp,
        VariableDeclaration,
        While,
    )
except ImportError:
    from ast_nodes import (
        Assignment,
        BinaryOp,
        For,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        UnaryOp,
        VariableDeclaration,
        While,
    )


DEFAULT_VALUES = {
    "INT_TYPE": 0,
    "FLOAT_TYPE": 0.0,
    "STRING_TYPE": "",
    "BOOL_TYPE": False,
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
    "PLUS_EQUALS": "ADD",
    "MINUS_EQUALS": "SUB",
    "STAR_EQUALS": "MUL",
    "SLASH_EQUALS": "DIV",
}


class CodeGenerator:
    def __init__(self):
        self.functions = {}
        self.code = []
        self.scopes = []  # list of sets of local names
        self.globals = set()
        self.function_return_types = {}
        self.current_function = None

    def generate(self, program):
        if not isinstance(program, Program):
            # tolerate dual-import (script vs package) class identity mismatch
            if type(program).__name__ != "Program" or not hasattr(program, "statements"):
                raise TypeError("generate() expects a Program AST node")

        # Pre-register function signatures so statement calls know return types.
        for stmt in program.statements:
            if type(stmt).__name__ == "FunctionDef":
                self.function_return_types[stmt.name] = stmt.return_type

        # Compile top-level code into main.
        self.current_function = "<main>"
        self.code = []
        self.scopes = []

        # Every global exists from the start with its default value, even one
        # declared inside a function that has not run yet.
        for name, var_type in self.collect_globals(program.statements, True).items():
            self.emit("PUSH", DEFAULT_VALUES[var_type])
            self.emit("STORE_GLOBAL", name)

        for stmt in program.statements:
            if isinstance(stmt, FunctionDef):
                self.generate_function(stmt)
            else:
                self.generate_statement(stmt)
        self.emit("HALT")
        self.functions["<main>"] = {"params": [], "code": self.code}

        self.current_function = None
        self.code = []
        return self.functions

    # ---- helpers ----

    def emit(self, op, arg=None):
        self.code.append((op, arg))
        return len(self.code) - 1

    def patch(self, index, target):
        op, _ = self.code[index]
        self.code[index] = (op, target)

    def push_scope(self, names=None):
        self.scopes.append(set(names or []))

    def pop_scope(self):
        self.scopes.pop()

    def declare_name(self, name, is_global):
        if is_global or not self.scopes:
            self.globals.add(name)
            return "global"
        self.scopes[-1].add(name)
        return "local"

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

    def resolve_name(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return "local"
        return "global"

    def emit_load(self, name):
        if self.resolve_name(name) == "local":
            self.emit("LOAD_LOCAL", name)
        else:
            self.emit("LOAD_GLOBAL", name)

    def emit_store(self, name):
        if self.resolve_name(name) == "local":
            self.emit("STORE_LOCAL", name)
        else:
            self.emit("STORE_GLOBAL", name)

    # ---- functions ----

    def generate_function(self, node):
        prev_code = self.code
        prev_scopes = self.scopes
        prev_function = self.current_function

        self.current_function = node.name
        self.code = []
        self.scopes = []
        param_names = [p["name"] for p in node.parameters]
        self.push_scope(param_names)

        for stmt in node.body:
            self.generate_statement(stmt)

        if node.return_type == "VOID_TYPE":
            # Implicit return if control can fall off the end.
            if not self.code or self.code[-1][0] != "RETURN":
                self.emit("RETURN", False)

        self.functions[node.name] = {"params": param_names, "code": self.code}

        self.code = prev_code
        self.scopes = prev_scopes
        self.current_function = prev_function

    # ---- expressions ----

    def _name(self, node):
        return type(node).__name__

    def generate_expression(self, node):
        n = self._name(node)
        if n == "Literal":
            self.emit("PUSH", self.literal_value(node))
            return

        if n == "Identifier":
            self.emit_load(node.name)
            return

        if n == "UnaryOp":
            self.generate_expression(node.operand)
            if node.operator == "MINUS":
                self.emit("NEG")
            elif node.operator == "NOT":
                self.emit("NOT")
            else:
                raise ValueError(f"Unknown unary operator: {node.operator}")
            return

        if n == "BinaryOp":
            if node.operator == "AND":
                self.generate_and(node)
                return
            if node.operator == "OR":
                self.generate_or(node)
                return

            self.generate_expression(node.left)
            self.generate_expression(node.right)

            if node.operator in ARITH_OPS:
                self.emit(ARITH_OPS[node.operator])
                return
            if node.operator in COMPARE_OPS:
                self.emit(COMPARE_OPS[node.operator])
                return
            raise ValueError(f"Unknown binary operator: {node.operator}")

        if n == "FunctionCall":
            for arg in node.arguments:
                self.generate_expression(arg)
            self.emit("CALL", (node.name, len(node.arguments)))
            return

        raise ValueError(f"Unknown expression node: {node!r}")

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

    def generate_and(self, node):
        # a && b: evaluate a; if false, short-circuit to False; else evaluate b.
        self.generate_expression(node.left)
        jump_false = self.emit("JUMP_IF_FALSE", None)
        self.generate_expression(node.right)
        jump_end = self.emit("JUMP", None)
        false_target = len(self.code)
        self.patch(jump_false, false_target)
        self.emit("PUSH", False)
        end_target = len(self.code)
        self.patch(jump_end, end_target)

    def generate_or(self, node):
        # a || b: evaluate a; if false, evaluate b; else short-circuit to True.
        self.generate_expression(node.left)
        jump_eval_b = self.emit("JUMP_IF_FALSE", None)
        self.emit("PUSH", True)
        jump_end = self.emit("JUMP", None)
        eval_b_target = len(self.code)
        self.patch(jump_eval_b, eval_b_target)
        self.generate_expression(node.right)
        end_target = len(self.code)
        self.patch(jump_end, end_target)

    # ---- statements ----

    def generate_statement(self, node):
        n = self._name(node)
        if n == "VariableDeclaration":
            self.generate_var_decl(node)
            return
        if n == "Assignment":
            self.generate_assignment(node)
            return
        if n == "Increment":
            self.generate_increment(node)
            return
        if n == "Print":
            self.generate_print(node)
            return
        if n == "If":
            self.generate_if(node)
            return
        if n == "While":
            self.generate_while(node)
            return
        if n == "For":
            self.generate_for(node)
            return
        if n == "FunctionCall":
            self.generate_call_statement(node)
            return
        if n == "Return":
            self.generate_return(node)
            return
        if n == "FunctionDef":
            # Should only appear at top-level; handled in generate().
            self.generate_function(node)
            return
        raise ValueError(f"Unknown statement node: {node!r}")

    def generate_var_decl(self, node):
        kind = self.declare_name(node.name, node.is_global)
        if node.value is not None:
            self.generate_expression(node.value)
        else:
            self.emit("PUSH", DEFAULT_VALUES[node.type])
        if kind == "local":
            self.emit("STORE_LOCAL", node.name)
        else:
            self.emit("STORE_GLOBAL", node.name)

    def generate_assignment(self, node):
        if node.operator == "EQUALS":
            self.generate_expression(node.value)
            self.emit_store(node.name)
            return
        if node.operator in COMPOUND_OPS:
            self.emit_load(node.name)
            self.generate_expression(node.value)
            self.emit(COMPOUND_OPS[node.operator])
            self.emit_store(node.name)
            return
        raise ValueError(f"Unknown assignment operator: {node.operator}")

    def generate_increment(self, node):
        self.emit_load(node.name)
        self.emit("PUSH", 1)
        if node.operator == "PLUS_PLUS":
            self.emit("ADD")
        elif node.operator == "MINUS_MINUS":
            self.emit("SUB")
        else:
            raise ValueError(f"Unknown increment operator: {node.operator}")
        self.emit_store(node.name)

    def generate_print(self, node):
        if node.value is None:
            # println() with no argument
            self.emit("PRINTLN_EMPTY")
            return
        self.generate_expression(node.value)
        if node.newline:
            self.emit("PRINTLN")
        else:
            self.emit("PRINT")

    def generate_if(self, node):
        self.generate_expression(node.condition)
        jump_false = self.emit("JUMP_IF_FALSE", None)

        self.push_scope()
        for stmt in node.body:
            self.generate_statement(stmt)
        self.pop_scope()

        if node.else_body is not None:
            jump_end = self.emit("JUMP", None)
            self.patch(jump_false, len(self.code))
            self.push_scope()
            for stmt in node.else_body:
                self.generate_statement(stmt)
            self.pop_scope()
            self.patch(jump_end, len(self.code))
        else:
            self.patch(jump_false, len(self.code))

    def generate_while(self, node):
        condition_start = len(self.code)
        self.generate_expression(node.condition)
        jump_false = self.emit("JUMP_IF_FALSE", None)

        self.push_scope()
        for stmt in node.body:
            self.generate_statement(stmt)
        self.pop_scope()

        self.emit("JUMP", condition_start)
        self.patch(jump_false, len(self.code))

    def generate_for(self, node):
        self.push_scope()
        # init
        self.generate_statement(node.init)

        condition_start = len(self.code)
        self.generate_expression(node.condition)
        jump_false = self.emit("JUMP_IF_FALSE", None)

        # body
        self.push_scope()
        for stmt in node.body:
            self.generate_statement(stmt)
        self.pop_scope()

        # update
        self.generate_statement(node.update)
        self.emit("JUMP", condition_start)
        self.patch(jump_false, len(self.code))
        self.pop_scope()

    def generate_call_statement(self, node):
        for arg in node.arguments:
            self.generate_expression(arg)
        self.emit("CALL", (node.name, len(node.arguments)))
        return_type = self.function_return_types.get(node.name)
        if return_type != "VOID_TYPE":
            self.emit("POP")

    def generate_return(self, node):
        if node.value is None:
            self.emit("RETURN", False)
            return
        self.generate_expression(node.value)
        self.emit("RETURN", True)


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

    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "examples", "hello.gnx")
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
