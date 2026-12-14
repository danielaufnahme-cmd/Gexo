"""Code generation for classes and objects (a mixin of CodeGenerator, see
codegen.py).

An object lives on the GVM heap, like an array; a register holds a
reference to it. Its fields are numbered in the order the class declares
them. The instructions (docs/language/bytecode.md):

    OBJ_NEW [d, "Point"]            d = a new Point, every field its zero value
                                    (0, 0.0, false, "", null)
    OBJ_NULL [d]                    d = null
    OBJ_GET_INT [d, o, "Point", i]  d = field i of o (also _FLOAT, _BOOL, _STR,
                                    _REF for an object or an array)
    OBJ_SET [o, "Point", i, s]      field i of o = s
    OBJ_CHECK [o, "Point"]          stop with "null object" if o is null

The bytecode lists every class with its fields (the "classes" table, see
class_table) so the GVM knows each field's type.

A method is a function named `Point.sum` whose first parameter (register
0) is `this`. The constructor is `Point.new`: `new Point(1, 2)` is

    OBJ_NEW [t, "Point"]; (arguments in t+1, t+2); CALL ["Point.new", t, 3, d]

and `Point.new` sets the fields that have initializers (and the array
fields to `[]`), runs the constructor's body and returns `this`. A class
with no constructor and nothing to initialize has no `Point.new`: `new
Point()` is just OBJ_NEW.

A method call `p.move(1)` first checks that `p` is not null (OBJ_CHECK),
so the error points at the call; field reads and writes check it
themselves.
"""

try:
    from compiler.array_types import base_type, element_type, is_array, type_text
except ImportError:
    from array_types import base_type, element_type, is_array, type_text


# Which OBJ_GET_ reads a field of each type (a char is an int).
FIELD_SUFFIX = {"INT_TYPE": "INT", "CHAR_TYPE": "INT", "FLOAT_TYPE": "FLOAT", "BOOL_TYPE": "BOOL",
                "STRING_TYPE": "STR"}

OBJECT_KINDS = ("This", "FieldAccess", "NewObject")


def field_suffix(field_type):
    return FIELD_SUFFIX.get(field_type, "REF")


class Bytecode(dict):
    """The compiled functions (name -> function), plus `classes`: the
    class table for the bytecode document (see gexo.bytecode_document)."""

    classes = None
    # The C functions called (compiler/c_imports.py): name -> entry.
    c_functions = None


class ObjectCodegen:
    # ---- classes ----

    def collect_classes(self, statements):
        """Fills self.classes from the ClassDefs of the program."""
        for stmt in statements:
            if type(stmt).__name__ != "ClassDef":
                continue
            fields = [(f.name, f.type) for f in stmt.fields]
            methods = {}
            for method in stmt.methods:
                methods[method.member_name] = (
                    method.name, [p["type"] for p in method.parameters], method.return_type)
            needs_init = any(f.value is not None or is_array(f.type) for f in stmt.fields)
            self.classes[stmt.name] = {
                "fields": fields,
                "index": {name: i for i, (name, _) in enumerate(fields)},
                "types": dict(fields),
                "methods": methods,
                # `new C(...)` calls `C.new` only if there is something to run.
                "constructor": stmt.constructor is not None or needs_init,
                "node": stmt,
            }

    def class_table(self):
        """The bytecode's "classes": {"Point": {"fields": [["x", "int"], ...]}}.
        A field's type is written as in Gexo (`char` and `char[]` too, so
        the GVM can print chars as characters)."""
        return {key: {"fields": [[name, type_text(t)] for name, t in info["fields"]]}
                for key, info in self.classes.items()}

    def field(self, class_key, name):
        """(index, type) of a field."""
        info = self.classes[class_key]
        return info["index"][name], info["types"][name]

    # ---- types ----

    def is_object_expression(self, node, kind):
        if kind in OBJECT_KINDS:
            return True
        if kind == "Literal":
            return node.type == "NULL"
        if kind in ("Identifier", "Assignment", "Increment"):
            return getattr(node, "field_of", None) is not None
        if kind == "MethodCall":
            return getattr(node, "method_key", None) is not None
        if kind == "FunctionCall":
            return getattr(node, "method_of", None) is not None
        return False

    def object_type_of(self, node, kind):
        """The type of an object expression, or None for other nodes."""
        if not self.is_object_expression(node, kind):
            return None
        if kind == "This":
            return self.current_class
        if kind == "Literal":
            return "NULL_TYPE"
        if kind == "NewObject":
            return node.class_name
        if kind == "FieldAccess":
            return self.field(node.class_key, node.name)[1]
        if kind == "Identifier":
            return self.field(node.field_of, node.name)[1]
        if kind == "MethodCall":
            return self.method(node.class_key, node.name)[2]
        if kind == "FunctionCall":
            return self.method(node.method_of, node.name)[2]
        return None

    def method(self, class_key, member):
        """(function name, parameter types, return type) of a method."""
        return self.classes[class_key]["methods"][member]

    def object_has_call(self, node, kind):
        if kind == "NewObject":
            return self.classes[node.class_name]["constructor"] or any(
                self.has_call(a) for a in node.arguments)
        if kind == "FieldAccess":
            return self.has_call(node.object)
        if kind in ("MethodCall", "FunctionCall"):
            return True
        return False

    # ---- expressions ----

    def object_expression(self, node, kind, dst):
        """Emits an object expression; returns its register (like expression())."""
        mark = self.temp_top
        if kind == "This":
            if dst is None or dst == 0:
                return 0
            self.emit("MOVE", [dst, 0])
            return dst

        if kind == "Literal":  # null
            dst = self.temp() if dst is None else dst
            self.emit("OBJ_NULL", [dst])
            return dst

        if kind == "Identifier":  # a bare field name inside a method
            index, field_type = self.field(node.field_of, node.name)
            dst = self.temp() if dst is None else dst
            self.emit("OBJ_GET_" + field_suffix(field_type), [dst, 0, node.field_of, index], self.site(node))
            return dst

        if kind == "FieldAccess":
            index, field_type = self.field(node.class_key, node.name)
            o = self.expression(node.object)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("OBJ_GET_" + field_suffix(field_type), [dst, o, node.class_key, index], self.object_site(node))
            return dst

        if kind == "NewObject":
            key = node.class_name
            if not self.classes[key]["constructor"]:
                dst = self.temp() if dst is None else dst
                self.emit("OBJ_NEW", [dst, key])
                return dst
            first = self.temp_top
            for _ in range(1 + len(node.arguments)):
                self.temp()
            self.emit("OBJ_NEW", [first, key])
            for i, argument in enumerate(node.arguments):
                self.expression(argument, first + 1 + i)
            self.temp_top = mark
            dst = self.temp() if dst is None else dst
            self.emit("CALL", [key + ".new", first, 1 + len(node.arguments), dst], self.site(node))
            if dst >= mark:
                self.temp_top = max(self.temp_top, dst + 1)
            return dst

        if kind in ("MethodCall", "FunctionCall"):
            if kind == "MethodCall":
                key, target = node.class_key, node.object
            else:
                key, target = node.method_of, None  # `move(1)` inside a method
            name, _, return_type = self.method(key, node.name)
            first = self.temp_top
            for _ in range(1 + len(node.arguments)):
                self.temp()
            if target is None or _kind_of(target) == "This":
                self.emit("MOVE", [first, 0])
            else:
                self.expression(target, first)
                self.emit("OBJ_CHECK", [first, key], self.object_site(node))
            for i, argument in enumerate(node.arguments):
                self.expression(argument, first + 1 + i)
            self.temp_top = mark
            if return_type == "VOID_TYPE":
                result = None
            else:
                result = self.temp() if dst is None else dst
            self.emit("CALL", [name, first, 1 + len(node.arguments), result], self.site(node))
            self.temp_top = mark
            if result is not None and result >= mark:
                self.temp_top = result + 1
            return result

        raise ValueError(f"Unknown expression node: {node!r}")

    def object_site(self, node):
        """Where the object of `o.f` or `o.m(...)` is: a "null object" error
        underlines `o`, the value that is null."""
        obj = node.object
        span = getattr(obj, "span", None)
        if span is None and _kind_of(obj) == "Identifier" and getattr(obj, "line", None) is not None:
            span = (obj.line, obj.column, obj.line, obj.column + len(obj.name))
        if span is None:
            return self.site(node)
        return self.site(Node("_Place", span=span))

    # ---- statements ----

    def field_place(self, target, later):
        """Evaluates the object of `o.f` (`later`: nodes evaluated after it);
        returns (register, class, field index, field type)."""
        index, field_type = self.field(target.class_key, target.name)
        o = self.keep(self.expression(target.object), later)
        return o, target.class_key, index, field_type

    def this_field_target(self, node):
        """`x` inside a method, as the stand-in for `this.x`."""
        this = Node("This", span=getattr(node, "span", None))
        return Node("FieldAccess", object=this, name=node.name, class_key=node.field_of,
                    span=getattr(node, "span", None), line=getattr(node, "line", None),
                    column=getattr(node, "column", None))

    def generate_field_assignment(self, node):
        o, key, index, field_type = self.field_place(node.target, [node.value])
        if node.operator == "EQUALS":
            s = self.expression(node.value)
        else:
            value = self.field_value(node.target, o, key, index, field_type)
            binary = Node("_Binary", operator=COMPOUND[node.operator], left=value, right=node.value,
                          span=getattr(node, "span", None))
            s = self.expression(binary)
        self.emit("OBJ_SET", [o, key, index, s], self.object_site(node.target))

    def generate_field_increment(self, node):
        o, key, index, field_type = self.field_place(node.target, [])
        value = self.field_value(node.target, o, key, index, field_type)
        one = Node("Literal", type="INTEGER", value="1")
        operator = "PLUS" if node.operator == "PLUS_PLUS" else "MINUS"
        binary = Node("_Binary", operator=operator, left=value, right=one, span=getattr(node, "span", None))
        s = self.expression(binary)
        self.emit("OBJ_SET", [o, key, index, s], self.object_site(node.target))

    def field_value(self, target, o, key, index, field_type):
        """Reads a field into a temporary, as a stand-in node."""
        register = self.temp()
        self.emit("OBJ_GET_" + field_suffix(field_type), [register, o, key, index], self.object_site(target))
        return Node("_Reg", register=register, type=field_type)

    def generate_this_field_update(self, node):
        """`x = v;`, `x += v;`, `x++;` where `x` is a field of `this`."""
        target = self.this_field_target(node)
        if type(node).__name__ == "Increment":
            update = Node("FieldIncrement", target=target, operator=node.operator,
                          span=getattr(node, "span", None))
            self.generate_field_increment(update)
            return
        update = Node("FieldAssignment", target=target, operator=node.operator, value=node.value,
                      span=getattr(node, "span", None))
        self.generate_field_assignment(update)

    def generate_new_object_statement(self, node):
        # `new Point(1, 2);` on its own: the constructor runs, the object is dropped.
        self.expression(node)

    # ---- methods ----

    def generate_class(self, node):
        info = self.classes[node.name]
        for method in node.methods:
            self.generate_method(method, node.name, False)
        if info["constructor"]:
            constructor = node.constructor
            if constructor is None:
                constructor = Node("FunctionDef", name=node.name + ".new", parameters=[], body=[],
                                   return_type="VOID_TYPE")
            self.generate_method(constructor, node.name, True)

    def generate_method(self, node, class_key, is_constructor):
        params = ["this"] + [p["name"] for p in node.parameters]
        self.begin_function(
            node.name,
            [("this", class_key)] + [(p["name"], p["type"]) for p in node.parameters],
            params,
            node.body,
        )
        self.current_class = class_key
        self.in_constructor = is_constructor
        if is_constructor:
            self.initialize_fields(class_key)
        for stmt in node.body:
            self.generate_statement(stmt)
        end = len(self.code)
        if (node.return_type == "VOID_TYPE"
                and (not self.code or self.code[-1][0] != "RETURN"
                     or any(_jump_target(instr) == end for instr in self.code))):
            # A constructor hands back the new object (`this`).
            self.emit("RETURN", 0 if is_constructor else None)
        self.functions[node.name] = self.end_function(params)
        self.current_class = None
        self.in_constructor = False

    def initialize_fields(self, class_key):
        """The start of a constructor: fields with an initializer get its
        value, in order; array fields without one get `[]`."""
        for field in self.classes[class_key]["node"].fields:
            index, field_type = self.field(class_key, field.name)
            mark = self.temp_top
            if field.value is not None:
                s = self.expression(field.value)
            elif is_array(field_type):
                s = self.temp()
                self.emit_default(s, field_type)
            else:
                continue
            self.emit("OBJ_SET", [0, class_key, index, s])
            self.temp_top = mark


def _kind_of(node):
    return node.kind if hasattr(node, "kind") else type(node).__name__


# Filled in by codegen.py (to avoid an import cycle).
COMPOUND = {}
Node = None
_jump_target = None
del base_type, element_type
