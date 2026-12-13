"""Code generation for Python values (a mixin of CodeGenerator, see
codegen.py and compiler/py_imports.py).

A `py` value is a reference in a register, like an object (`null` is
Python's None). The instructions (docs/language/bytecode.md, "Python"):

    PY_IMPORT [d, "math"]                         d = import math
    PY_GETATTR [d, o, "pi", rt]                   d = o.pi
    PY_CALL [d, f, [[r, "int"], ...], rt]         d = f(r, ...)
    PY_CALL_METHOD [d, o, "sqrt", [[r, "float"], ...], rt]
    PY_GETITEM [d, o, [k, "int"], rt]             d = o[k]
    PY_FROM [d, [s, "int[]"]]                     d = the Python value of s
    PY_TO [d, s, rt]                              d = s as a Gexo `rt`
    PY_LIST [d, o]                                d = list(o)
    PY_LEN [d, o]                                 d = len(o)
    PY_EQ [d, a, b]                               d = (a == b)

`rt` is the result's type: "py", or "int", "float", "bool", "string" when
the value is turned into a Gexo value at once (`float r = math.sqrt(x);`
is one instruction). `d` may be null for a call whose value is not used.
Arguments carry their Gexo type, so the GVM knows how to hand them over.
"""

try:
    from compiler.py_imports import PY_TYPE, bytecode_type
except ImportError:
    from py_imports import PY_TYPE, bytecode_type

# Python operations whose result can be turned into a Gexo value at once.
FUSABLE = ("attr", "method", "call", "index")


def py_reads(op, arg):
    """The registers a PY_* instruction reads (for the optimizer)."""
    if op == "PY_IMPORT":
        return []
    if op in ("PY_GETATTR", "PY_TO", "PY_LIST", "PY_LEN"):
        return [arg[1]]
    if op == "PY_CALL":
        return [arg[1]] + [r for r, _ in arg[2]]
    if op == "PY_CALL_METHOD":
        return [arg[1]] + [r for r, _ in arg[3]]
    if op == "PY_GETITEM":
        return [arg[1], arg[2][0]]
    if op == "PY_FROM":
        return [arg[1][0]]
    if op == "PY_EQ":
        return [arg[1], arg[2]]
    raise ValueError(f"Unknown Python instruction: {op}")


def py_map(op, arg, f, also_result=True):
    """The argument of a PY_* instruction with f applied to its registers."""
    d = arg[0] if arg[0] is None or not also_result else f(arg[0])
    if op == "PY_IMPORT":
        return [d, arg[1]]
    if op in ("PY_GETATTR",):
        return [d, f(arg[1]), arg[2], arg[3]]
    if op == "PY_TO":
        return [d, f(arg[1]), arg[2]]
    if op in ("PY_LIST", "PY_LEN"):
        return [d, f(arg[1])]
    if op == "PY_CALL":
        return [d, f(arg[1]), [[f(r), t] for r, t in arg[2]], arg[3]]
    if op == "PY_CALL_METHOD":
        return [d, f(arg[1]), arg[2], [[f(r), t] for r, t in arg[3]], arg[4]]
    if op == "PY_GETITEM":
        return [d, f(arg[1]), [f(arg[2][0]), arg[2][1]], arg[3]]
    if op == "PY_FROM":
        return [d, [f(arg[1][0]), arg[1][1]]]
    if op == "PY_EQ":
        return [d, f(arg[1]), f(arg[2])]
    raise ValueError(f"Unknown Python instruction: {op}")


class PyCodegen:
    def python_section(self, program, main_module):
        """The bytecode's "python" (py_imports.python_section), if the
        program imports a Python module."""
        if not any(type(s).__name__ == "VariableDeclaration" and getattr(s, "python_import", None)
                   for s in program.statements):
            return None
        try:
            from compiler.py_imports import python_section
        except ImportError:
            from py_imports import python_section
        import os
        path = getattr(main_module, "path", None)
        return python_section(os.path.dirname(os.path.abspath(path)) if path else os.getcwd())

    # ---- types ----

    def py_type_of(self, node):
        """The type of a Python expression, or None for other nodes."""
        kind = type(node).__name__
        if kind == "PyImport":
            return PY_TYPE
        if kind == "PyConvert":
            return node.target
        return getattr(node, "py_type", None)

    def is_py_expression(self, node):
        kind = type(node).__name__
        return kind in ("PyImport", "PyConvert") or getattr(node, "py", None) not in (None, "foreach")

    # ---- expressions ----

    def py_expression(self, node, dst, result="py", keep_result=True):
        """Emits a Python expression; returns its register (like
        expression()). `result`: the Gexo type it is turned into."""
        kind = type(node).__name__
        mark = self.temp_top
        site = self.site(node)
        if kind == "PyImport":
            dst = self.temp() if dst is None else dst
            self.emit("PY_IMPORT", [dst, node.module], site)
            return dst
        if kind == "PyConvert":
            return self.py_convert(node, dst)
        op = node.py
        if op == "attr":
            o = self.expression(node.object)
            self.temp_top = mark
            dst = self.py_destination(dst, keep_result)
            self.emit("PY_GETATTR", [dst, o, node.name, result], site)
            return dst
        if op in ("method", "call"):
            callee = node.object if op == "method" else node.py_callee
            o = self.keep(self.expression(callee), node.arguments)
            args = self.py_arguments(node.arguments)
            self.temp_top = mark
            dst = self.py_destination(dst, keep_result)
            if op == "method":
                self.emit("PY_CALL_METHOD", [dst, o, node.name, args, result], site)
            else:
                self.emit("PY_CALL", [dst, o, args, result], site)
            return dst
        if op == "index":
            o = self.keep(self.expression(node.array), [node.index])
            k = self.expression(node.index)
            self.temp_top = mark
            dst = self.py_destination(dst, keep_result)
            self.emit("PY_GETITEM", [dst, o, [k, bytecode_type(node.index.py_arg_type)], result], site)
            return dst
        if op == "len":
            o = self.expression(node.arguments[0])
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("PY_LEN", [dst, o], site)
            return dst
        if op == "to":
            return self.py_to(node.value, node.type, dst, site)
        if op == "from":
            value = node.arguments[0]
            return self.py_from(value, value.py_arg_type, dst, site)
        if op == "eq":
            a = self.keep(self.expression(node.left), [node.right])
            b = self.expression(node.right)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("PY_EQ", [dst, a, b], site)
            if node.operator == "NOT_EQUAL":
                self.emit("NOT", [dst, dst])
            return dst
        raise ValueError(f"Unknown Python expression: {node!r}")

    def py_destination(self, dst, keep_result):
        if not keep_result:
            return None
        return self.temp() if dst is None else dst

    def py_arguments(self, arguments):
        """Evaluates the arguments of a Python call, left to right, into
        new registers: [[register, "type"], ...]."""
        out = []
        for index, argument in enumerate(arguments):
            register = self.temp()
            self.expression(argument, register)
            out.append([register, bytecode_type(argument.py_arg_type)])
            del index
        return out

    def py_convert(self, node, dst):
        site = self.site(node)
        if node.target == PY_TYPE:
            return self.py_from(node.value, node.source, dst, site)
        return self.py_to(node.value, node.target, dst, site)

    def py_from(self, value, source, dst, site):
        """A Gexo value as a Python value."""
        mark = self.temp_top
        if source in (PY_TYPE, "NULL_TYPE"):
            return self.expression(value, dst)
        register = self.expression(value)
        self.temp_top = mark
        dst = self.temp() if dst is None else dst
        self.emit("PY_FROM", [dst, [register, bytecode_type(source)]], site)
        return dst

    def py_to(self, value, target, dst, site):
        """A Python value as a Gexo `target`; fused into the operation that
        makes the value when there is one."""
        result = bytecode_type(target)
        if getattr(value, "py", None) in FUSABLE:
            return self.py_expression(value, dst, result)
        mark = self.temp_top
        register = self.expression(value)
        self.temp_top = mark
        dst = self.temp() if dst is None else dst
        self.emit("PY_TO", [dst, register, result], site)
        return dst

    # ---- statements ----

    def generate_py_statement(self, node):
        """A Python call on its own line: its value is not kept."""
        if getattr(node, "py", None) in ("method", "call"):
            self.py_expression(node, None, keep_result=False)
        else:
            self.expression(node)

    def generate_py_for_each(self, node):
        """`for (T x : p) body` runs as
        `a = list(p); i = 0; while (i < len(a)) { x = a[i]; body; i++; }`."""
        mark = self.temp_top
        site = self.site(node.iterable)
        a = self.temp()
        source = self.expression(node.iterable)
        self.emit("PY_LIST", [a, source], site)
        i = self.temp()
        self.emit("LOAD_CONST", [i, 0])
        self.scopes.append({node.name: node.type})
        x = self.registers[node.name]
        to_test = self.emit("JUMP", None)
        body = self.label()
        self.emit("PY_GETITEM", [x, a, [i, "int"], bytecode_type(node.type)], site)
        loop = self.loop_body(node.body)
        self.patch_all(loop["continue"], self.label())
        self.emit("ADD_INT_K", [i, i, 1])
        self.patch(to_test, self.label())
        n = self.temp()
        self.emit("PY_LEN", [n, a], site)
        self.emit("JUMP_IF_LT_INT", [i, n, body])
        self.patch_all(loop["break"], self.label())
        self.scopes.pop()
        self.temp_top = mark
