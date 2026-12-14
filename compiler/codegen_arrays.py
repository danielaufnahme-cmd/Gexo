"""Code generation for arrays (a mixin of CodeGenerator, see codegen.py).

Arrays live on the GVM heap; a register holds a reference to one. The
instructions (docs/language/bytecode.md):

    ARR_NEW [d, "int", n]           d = new int[n] (zero values)
    ARR_LIT [d, "int", first, count] d = [r_first, ..., r_first+count-1]
    ARR_GET_INT [d, a, i]           d = a[i] (also _FLOAT, _BOOL, _STR, _ARR)
    ARR_SET [a, i, s]               a[i] = s
    ARR_LEN [d, a]                  d = len(a)
    ARR_PUSH [a, s]                 a.push(s)
    ARR_POP_INT [d, a]              d = a.pop() (also _FLOAT, ...)

The type names are Gexo's: "int", "string", "int[]" (an array of arrays).

Evaluation order is left to right, as in Java: in `xs[i] = v` first `xs`,
then `i`, then `v`. In <main> a global is a register that a call can
change, so a global read before a call is copied first (as in operands()).
"""

try:
    from compiler.array_types import array_of, base_type, element_type, is_array, type_text
except ImportError:
    from array_types import array_of, base_type, element_type, is_array, type_text


# A char is its code point (an int) in the GVM, so a char[] is an int array
# there; only printing one differs (see print_char_array).
SUFFIX = {"INT_TYPE": "INT", "CHAR_TYPE": "INT", "FLOAT_TYPE": "FLOAT", "BOOL_TYPE": "BOOL", "STRING_TYPE": "STR"}


def element_suffix(array_type):
    """INT, FLOAT, BOOL, STR or ARR: which ARR_GET_/ARR_POP_ reads its elements."""
    return SUFFIX.get(element_type(array_type), "ARR")


def element_name(array_type):
    """The bytecode name of the element type: "int", "string", "int[]"
    (a char is an int there)."""
    text = type_text(element_type(array_type))
    return "int" + text[4:] if text.startswith("char") else text


class ArrayCodegen:
    # ---- types ----

    def array_type_of(self, node):
        """The type of an array expression, or None if `node` is not one."""
        kind = type(node).__name__ if not hasattr(node, "kind") else node.kind
        if kind == "ArrayLiteral":
            return node.resolved_type
        if kind == "NewArray":
            return array_of(node.element_type)
        if kind == "Index":
            return element_type(self.type_of(node.array))
        if kind == "MethodCall":
            if node.name == "push":
                return "VOID_TYPE"
            return element_type(self.type_of(node.object))
        if kind == "_Reg":
            return node.type
        if kind == "FunctionCall" and self.is_len(node):
            return "INT_TYPE"
        return None

    def is_len(self, node):
        """`len(xs)` is the builtin when no function `len` is defined."""
        return node.name == "len" and "len" not in self.function_types

    def array_has_call(self, node, kind):
        if kind == "Index":
            return self.has_call(node.array) or self.has_call(node.index)
        if kind == "ArrayLiteral":
            return any(self.has_call(e) for e in node.elements)
        if kind == "NewArray":
            return self.has_call(node.size)
        if kind == "MethodCall":
            return self.has_call(node.object) or any(self.has_call(a) for a in node.arguments)
        return False

    def emit_default(self, dst, var_type):
        """The value of a declared variable without one: 0, "", false, an
        empty array, or null for an object."""
        if is_array(var_type):
            self.emit("ARR_LIT", [dst, element_name(var_type), dst, 0])
        elif var_type not in DEFAULTS:
            self.emit("OBJ_NULL", [dst])  # an object variable starts as null
        else:
            self.emit_constant(dst, DEFAULTS[var_type])

    # ---- expressions ----

    def keep(self, register, later):
        """`register` copied to a new temporary if it is a global in <main>
        and `later` (nodes evaluated after it) may call a function."""
        if (self.current_function == "<main>" and register < len(self.global_types)
                and any(self.has_call(n) for n in later)):
            copy = self.temp()
            self.emit("MOVE", [copy, register])
            return copy
        return register

    def array_expression(self, node, kind, dst):
        """Emits an array expression; returns its register (like expression())."""
        mark = self.temp_top
        if kind == "_Reg":
            if dst is None or dst == node.register:
                return node.register
            self.emit("MOVE", [dst, node.register])
            return dst

        if kind == "ArrayLiteral":
            first = self.temp_top
            for _ in node.elements:
                self.temp()
            for i, element in enumerate(node.elements):
                self.expression(element, first + i)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("ARR_LIT", [dst, element_name(node.resolved_type), first, len(node.elements)])
            return dst

        if kind == "NewArray":
            n = self.expression(node.size)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("ARR_NEW", [dst, element_name(array_of(node.element_type)), n], self.site(node))
            return dst

        if kind == "Index":
            array_type = self.type_of(node.array)
            a = self.keep(self.expression(node.array), [node.index])
            i = self.expression(node.index)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("ARR_GET_" + element_suffix(array_type), [dst, a, i], self.site(node))
            return dst

        if kind == "MethodCall":
            array_type = self.type_of(node.object)
            a = self.expression(node.object)
            if node.name == "push":
                a = self.keep(a, node.arguments)
                s = self.expression(node.arguments[0])
                self.emit("ARR_PUSH", [a, s], self.site(node))
                self.temp_top = mark
                return None
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("ARR_POP_" + element_suffix(array_type), [dst, a], self.site(node))
            return dst

        if kind == "FunctionCall":  # len(xs)
            a = self.expression(node.arguments[0])
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("ARR_LEN", [dst, a])
            return dst

        raise ValueError(f"Unknown expression node: {node!r}")

    # ---- statements ----

    def element_place(self, target, later):
        """Evaluates the array and the index of `xs[i]` (left to right);
        returns their registers."""
        a = self.keep(self.expression(target.array), [target.index] + later)
        i = self.keep(self.expression(target.index), later)
        return a, i

    def generate_index_assignment(self, node):
        target = node.target
        array_type = self.type_of(target.array)
        a, i = self.element_place(target, [node.value])
        if node.operator == "EQUALS":
            s = self.expression(node.value)
        else:
            value = self.element_value(target, array_type, a, i)
            operator = COMPOUND[node.operator]
            binary = Node("_Binary", operator=operator, left=value, right=node.value,
                          span=getattr(node, "span", None))
            s = self.expression(binary)
        self.emit("ARR_SET", [a, i, s], self.site(target))

    def generate_index_increment(self, node):
        target = node.target
        array_type = self.type_of(target.array)
        a, i = self.element_place(target, [])
        value = self.element_value(target, array_type, a, i)
        one = Node("Literal", type="INTEGER", value="1")
        operator = "PLUS" if node.operator == "PLUS_PLUS" else "MINUS"
        binary = Node("_Binary", operator=operator, left=value, right=one,
                      span=getattr(node, "span", None))
        s = self.expression(binary)
        self.emit("ARR_SET", [a, i, s], self.site(target))

    def element_value(self, target, array_type, a, i):
        """Reads xs[i] into a temporary, as a stand-in node."""
        register = self.temp()
        self.emit("ARR_GET_" + element_suffix(array_type), [register, a, i], self.site(target))
        return Node("_Reg", register=register, type=element_type(array_type))

    def generate_method_call(self, node):
        # push, or pop with its value dropped.
        self.expression(node)

    def print_char_array(self, node, newline):
        """`println(cs)` for a char[] (or char[][], ...): the GVM sees an
        int array, so the text `['a', 'b']` is built here, the way the GVM
        prints other arrays."""
        mark = self.temp_top
        array_type = self.type_of(node)
        a = self.expression(node)
        out = self.temp()
        self.emit("LOAD_CONST", [out, ""])
        self.char_array_text(a, array_type, out)
        self.emit("PRINTLN" if newline else "PRINT", out)
        self.temp_top = mark

    def char_array_text(self, a, array_type, out):
        """Adds the text of the array in register `a` to the string `out`."""
        mark = self.temp_top
        element = element_type(array_type)
        i, n, item = self.temp(), self.temp(), self.temp()
        self.emit("CONCAT_K", [out, out, "["])
        self.emit("LOAD_CONST", [i, 0])
        to_test = self.emit("JUMP", None)
        body = self.label()
        first = self.emit("JUMP_IF_EQ_INT_K", [i, 0, None])
        self.emit("CONCAT_K", [out, out, ", "])
        self.patch(first, self.label())
        if is_array(element):
            self.emit("ARR_GET_ARR", [item, a, i])
            self.char_array_text(item, element, out)
        else:
            text = self.temp()
            self.emit("ARR_GET_INT", [item, a, i])
            self.emit("CHAR_TO_STRING", [text, item])
            self.emit("CONCAT_K", [out, out, "'"])
            self.emit("CONCAT", [out, out, text])
            self.emit("CONCAT_K", [out, out, "'"])
        self.emit("ADD_INT_K", [i, i, 1])
        self.patch(to_test, self.label())
        self.emit("ARR_LEN", [n, a])
        self.emit("JUMP_IF_LT_INT", [i, n, body])
        self.emit("CONCAT_K", [out, out, "]"])
        self.temp_top = mark

    def generate_for_each(self, node):
        """`for (T x : xs) body` runs as
        `a = xs; i = 0; while (i < len(a)) { x = a[i]; body; i++; }`:
        `xs` is read once, and len(a) on every round (so elements pushed in
        the body are visited too, and a pop() in the body ends it early)."""
        mark = self.temp_top
        array_type = self.type_of(node.iterable)
        a = self.temp()
        self.expression(node.iterable, a)
        i = self.temp()
        self.emit("LOAD_CONST", [i, 0])
        self.scopes.append({node.name: node.type})
        x = self.registers[node.name]
        to_test = self.emit("JUMP", None)
        body = self.label()
        self.emit("ARR_GET_" + element_suffix(array_type), [x, a, i], self.site(node.iterable))
        loop = self.loop_body(node.body)
        # `continue` goes to the index step, then the test.
        self.patch_all(loop["continue"], self.label())
        self.emit("ADD_INT_K", [i, i, 1])
        self.patch(to_test, self.label())
        n = self.temp()
        self.emit("ARR_LEN", [n, a])
        self.emit("JUMP_IF_LT_INT", [i, n, body])
        self.patch_all(loop["break"], self.label())
        self.scopes.pop()
        self.temp_top = mark


# Filled in by codegen.py (to avoid an import cycle).
DEFAULTS = {}
COMPOUND = {}
Node = None
