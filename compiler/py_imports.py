"""Python imports: `import py.math;`, `import py.numpy as np;`.

A Python module is used like a Gexo module: `math.sqrt(2.0)`, `math.pi`,
`json.dumps(xs)`. Every value that comes from Python has the type `py`
(a reference to a Python object; Python's `None` is `null`). A `py` value
turns into a Gexo value with `int(p)`, `float(p)`, `string(p)` and
`bool(p)`, or by itself where the type is clear:

    float root = math.sqrt(2.0);   // the same as float(math.sqrt(2.0))

and Gexo values (int, float, bool, char, string, arrays of them, `null`)
turn into Python values by themselves where Python gets them (arguments,
`py x = 5;`). See docs/reference/python-imports.md.

This file has the compiler's side:

* the AST nodes `PyImport` (the module, as the value of the hidden global
  that `import py.math;` declares, see modules.py) and `PyConvert`;
* `PySemantic`, the checks (a mixin of SemanticAnalyzer): the module must
  be installed (`importlib.util.find_spec`), and which operations exist;
* `python_section()`, what the bytecode records about the Python that
  compiles the program, so the GVM can load the same one at run time.

Programs without `py.` imports never get here.
"""

import importlib.util
import os
import sys
import sysconfig

try:
    from compiler.ast_nodes import ASTNode
    from compiler.array_types import base_type, element_type, is_array
except ImportError:
    from ast_nodes import ASTNode
    from array_types import base_type, element_type, is_array

PY_TYPE = "PY_TYPE"
NULL_TYPE = "NULL_TYPE"

# Gexo types that turn into Python values by themselves.
TO_PYTHON = {"INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE", "STRING_TYPE", "CHAR_TYPE", PY_TYPE}
# Gexo types a `py` value turns into (`int(p)`, or where the type is clear).
FROM_PYTHON = {"INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE", "STRING_TYPE"}

PLAYGROUND_MESSAGE = "Python imports are not available in the playground"

# Import names whose pip package has another name.
PIP_NAMES = {
    "cv2": "opencv-python",
    "yaml": "pyyaml",
    "PIL": "pillow",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "dateutil": "python-dateutil",
    "skimage": "scikit-image",
    "serial": "pyserial",
    "usb": "pyusb",
    "dotenv": "python-dotenv",
    "Crypto": "pycryptodome",
    "attr": "attrs",
}

GEXO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PyImport(ASTNode):
    """The Python module `module` ("math", "os.path"): the value of the
    hidden constant `import py.math;` declares."""

    def __init__(self, module, line=None, column=None):
        super().__init__(line, column)
        self.module = module

    def __repr__(self):
        return f"PyImport(module={self.module!r})"


class PyConvert(ASTNode):
    """`value` (of type `source`) turned into `target`: a Gexo value into a
    Python one (`target` is `PY_TYPE`) or the other way round. Made by the
    semantic check, for `py(x)`, `int(p)` and where the type is clear."""

    def __init__(self, value, source, target):
        super().__init__(getattr(value, "line", None), getattr(value, "column", None))
        self.value = value
        self.source = source
        self.target = target
        span = getattr(value, "span", None)
        if span is not None:
            self.span = span

    def __repr__(self):
        return f"PyConvert({self.source} -> {self.target}, value={self.value!r})"


def is_python_import(module):
    return module == "py" or module.startswith("py.")


def to_python_ok(type_):
    """True if a value of `type_` can be handed to Python."""
    if type_ == NULL_TYPE:
        return True
    return base_type(type_) in TO_PYTHON


def bytecode_type(type_):
    """How the PY_* instructions write a Gexo type: "int", "char[]", "py"."""
    if type_ == NULL_TYPE:
        return "py"
    depth = 0
    while is_array(type_):
        type_ = element_type(type_)
        depth += 1
    names = {"INT_TYPE": "int", "FLOAT_TYPE": "float", "BOOL_TYPE": "bool",
             "STRING_TYPE": "string", "CHAR_TYPE": "char", PY_TYPE: "py"}
    return names[type_] + "[]" * depth


# ------------------------------------------------------------ the Python used

def search_path(program_dir):
    """`sys.path` for the program: its own folder first (for a `helper.py`
    next to it), then this Python's, without Gexo's own folder."""
    path = [program_dir] if program_dir else []
    for entry in sys.path:
        if not entry or os.path.realpath(entry) == os.path.realpath(GEXO_ROOT):
            continue
        if entry not in path:
            path.append(entry)
    return path


def find_module(name, program_dir):
    """True if the top-level module of `name` can be imported."""
    top = name.split(".")[0]
    saved = list(sys.path)
    sys.path[:] = search_path(program_dir)
    try:
        importlib.invalidate_caches()
        if top in sys.modules and top not in ("__main__",):
            module = sys.modules[top]
            origin = getattr(module, "__file__", None)
            if origin is None or not os.path.realpath(origin).startswith(os.path.realpath(GEXO_ROOT) + os.sep):
                return True
        try:
            return importlib.util.find_spec(top) is not None
        except (ImportError, ValueError):
            return False
    finally:
        sys.path[:] = saved


def python_library():
    """The shared library of this Python (libpython3.X.so, the framework's
    `Python`, python3X.dll), or None if it has none (a static build)."""
    override = os.environ.get("GEXO_PYTHON_LIB")
    if override:
        return override
    version = f"{sys.version_info[0]}{sys.version_info[1]}"
    if os.name == "nt":
        for folder in (sys.base_prefix, os.path.dirname(sys.executable)):
            candidate = os.path.join(folder, f"python{version}.dll")
            if os.path.isfile(candidate):
                return candidate
        return None
    libdir = sysconfig.get_config_var("LIBDIR") or ""
    framework = sysconfig.get_config_var("PYTHONFRAMEWORKPREFIX") or ""
    names = [sysconfig.get_config_var("INSTSONAME"), sysconfig.get_config_var("LDLIBRARY")]
    for name in names:
        if not name or not (".so" in name or ".dylib" in name or name.endswith("/Python")):
            continue
        for folder in (libdir, framework, os.path.join(sys.base_prefix, "lib")):
            candidate = os.path.join(folder, name)
            if folder and os.path.isfile(candidate):
                return candidate
    major_minor = f"{sys.version_info[0]}.{sys.version_info[1]}"
    for folder in (libdir, os.path.join(sys.base_prefix, "lib")):
        for name in (f"libpython{major_minor}.so.1.0", f"libpython{major_minor}.so",
                     f"libpython{major_minor}.dylib"):
            candidate = os.path.join(folder, name)
            if folder and os.path.isfile(candidate):
                return candidate
    return None


def python_section(program_dir):
    """The bytecode's `"python"`: what the GVM needs to load this Python
    (docs/language/bytecode.md)."""
    import site

    site_dirs = []
    if sys.prefix != sys.base_prefix:  # a virtual environment: its .pth files
        try:
            site_dirs = [d for d in site.getsitepackages() if os.path.isdir(d)]
        except AttributeError:
            site_dirs = []
    return {
        "lib": python_library() or "",
        "home": sys.base_prefix,
        "executable": sys.executable,
        "version": f"{sys.version_info[0]}.{sys.version_info[1]}",
        "path": search_path(program_dir),
        "site": site_dirs,
    }


# ------------------------------------------------------------------ checks

def _semantic():
    try:
        from compiler import semantic
    except ImportError:
        import semantic
    return semantic


class PySemantic:
    """The semantic checks of Python values (a mixin of SemanticAnalyzer)."""

    def program_dir(self):
        module = getattr(self, "module", None)
        path = getattr(module, "path", None) or getattr(self, "path", None)
        if path:
            return os.path.dirname(os.path.abspath(path))
        return os.getcwd()

    def check_py_import(self, node):
        where = getattr(node, "module_position", None) or (node.line, node.column, 1)
        if sys.platform == "emscripten":
            raise self.error(PLAYGROUND_MESSAGE, where, "not in the playground",
                             "run the program with `gexo run` on your computer")
        if not getattr(node, "found", False):
            if not find_module(node.module, self.program_dir()):
                top = node.module.split(".")[0]
                package = PIP_NAMES.get(top, top)
                raise self.error(
                    f"cannot find the Python module `{node.module}`",
                    where,
                    "not installed",
                    f"install it with: gexo pip install {package}",
                )
            if python_library() is None:
                raise self.error(
                    "this Python has no shared library (libpython), so Gexo cannot load it",
                    where,
                    "Python cannot be loaded",
                    "use a Python built with `--enable-shared`, or set GEXO_PYTHON_LIB "
                    "to the path of a libpython",
                )
            node.found = True
        return PY_TYPE

    # ---- conversions ----

    def py_conversion(self, target, actual):
        """The automatic conversion of a value of `actual` where `target` is
        needed: "to" (into Python), "from" (out of Python) or None."""
        if target == PY_TYPE and actual != PY_TYPE and actual != NULL_TYPE and to_python_ok(actual):
            return "to"
        if actual == PY_TYPE and target in FROM_PYTHON:
            return "from"
        return None

    def py_fit(self, holder, attribute, expected):
        """Checks `holder.attribute` where a value of `expected` is needed,
        and converts it if one side is `py`. Returns the value's type."""
        value = getattr(holder, attribute)
        actual = self.check_expression(value, expected=expected)
        if expected is not None and self.py_conversion(expected, actual) is not None:
            setattr(holder, attribute, PyConvert(value, actual, expected))
            return expected
        return actual

    def py_fit_item(self, items, index, expected):
        actual = self.check_expression(items[index], expected=expected)
        if expected is not None and self.py_conversion(expected, actual) is not None:
            items[index] = PyConvert(items[index], actual, expected)
            return expected
        return actual

    def py_argument(self, items, index):
        """An argument handed to Python: any value Python can take."""
        s = _semantic()
        argument = items[index]
        actual = self.check_expression(argument)
        if not to_python_ok(actual):
            help = "Python gets ints, floats, bools, chars, strings, arrays of them, `py` values and `null`"
            if actual == "VOID_TYPE":
                help = "this call gives nothing (void)"
            raise self.error(
                f"cannot hand {s.a_type(actual)} to Python",
                argument,
                f"this is {s.a_type(actual)}",
                help,
            )
        argument.py_arg_type = actual
        return actual

    # ---- uses of `py` values ----

    def check_py_attribute(self, node):
        """`math.pi`: an attribute of a Python value."""
        node.py = "attr"
        node.py_type = PY_TYPE
        return PY_TYPE

    def check_py_method(self, node):
        """`math.sqrt(2.0)`, `text.upper()`: a method of a Python value."""
        for index in range(len(node.arguments)):
            self.py_argument(node.arguments, index)
        node.py = "method"
        node.py_type = PY_TYPE
        return PY_TYPE

    def check_py_call(self, node, callee_type):
        """`f(x)` where `f` is a `py` variable (a Python function)."""
        del callee_type
        for index in range(len(node.arguments)):
            self.py_argument(node.arguments, index)
        node.py = "call"
        node.py_type = PY_TYPE
        return PY_TYPE

    def check_py_index(self, node):
        """`p[i]`, `d["key"]`: Python's `p[i]` (any key Python can take)."""
        s = _semantic()
        key_type = self.check_expression(node.index)
        if not to_python_ok(key_type):
            raise self.error(
                f"cannot use {s.a_type(key_type)} as a Python index or key",
                node.index,
                f"this is {s.a_type(key_type)}",
            )
        node.index.py_arg_type = key_type
        node.py = "index"
        node.py_type = PY_TYPE
        return PY_TYPE

    def py_no_update(self, target):
        """`p[k] = v` and `p.name = v` on a Python value: not yet."""
        s = _semantic()
        kind = getattr(target, "py", None)
        if kind is None:
            return
        if kind == "index":
            text = f"{s.expression_text(target.array)}.__setitem__({s.expression_text(target.index)}, value)"
        else:
            text = f'{s.expression_text(target.object)}.__setattr__("{target.name}", value)'
        raise self.error(
            "Gexo cannot assign to a part of a py value yet",
            target,
            "a part of a py value",
            f"call Python's method instead: `{text}`",
        )

    def check_py_len(self, node):
        node.py = "len"
        node.py_type = "INT_TYPE"
        return "INT_TYPE"

    def check_py_conversion(self, node, value_type):
        """`int(p)`, `float(p)`, `string(p)`, `bool(p)`."""
        s = _semantic()
        if node.type not in FROM_PYTHON:
            raise self.error(
                f"cannot convert a py value to {s.a_type(node.type)} with `{s.type_name(node.type)}(...)`",
                node,
                f"{s.type_name(node.type)}(py) does not exist",
                "a py value converts with `int(p)`, `float(p)`, `string(p)` or `bool(p)`",
            )
        node.py = "to"
        node.py_type = node.type
        del value_type
        return node.type

    def check_py_from(self, node):
        """`py(x)`: a Gexo value as a Python value."""
        s = _semantic()
        if len(node.arguments) != 1:
            raise self.error(
                f"`py` expects 1 argument, but {len(node.arguments)} were given",
                node,
                f"{len(node.arguments)} given here",
                "call it like `py(value)`",
            )
        actual = self.check_expression(node.arguments[0])
        if not to_python_ok(actual):
            raise self.error(
                f"cannot turn {s.a_type(actual)} into a Python value",
                node.arguments[0],
                f"this is {s.a_type(actual)}",
                "Python gets ints, floats, bools, chars, strings, arrays of them and `null`",
            )
        node.arguments[0].py_arg_type = actual
        node.py = "from"
        node.py_type = PY_TYPE
        return PY_TYPE

    def check_py_binary(self, node, left_type, right_type):
        """`p == q`, `p == 5`, `p != null`; math needs a conversion first.
        None: no `py` on either side."""
        s = _semantic()
        if PY_TYPE not in (left_type, right_type):
            return None
        symbol = s.symbols.get(node.operator, node.operator)
        if node.operator in s.equality_operators:
            if NULL_TYPE in (left_type, right_type):
                return "BOOL_TYPE"  # `p == null`: is it None? (an identity test)
            for side, side_type in (("left", left_type), ("right", right_type)):
                if side_type != PY_TYPE:
                    if not to_python_ok(side_type) or is_array(side_type):
                        raise self.error(
                            f"cannot compare a py value with {s.a_type(side_type)} using `{symbol}`",
                            node,
                            f"{s.type_name(left_type)} {symbol} {s.type_name(right_type)}",
                            "compare it with an int, a float, a bool, a char, a string or a py value",
                        )
                    setattr(node, side, PyConvert(getattr(node, side), side_type, PY_TYPE))
            node.py = "eq"
            node.py_type = "BOOL_TYPE"
            return "BOOL_TYPE"
        py_side = node.left if left_type == PY_TYPE else node.right
        other = right_type if left_type == PY_TYPE else left_type
        text = s.expression_text(py_side)
        if node.operator == "PLUS" and "STRING_TYPE" in (left_type, right_type):
            help = f"turn it into a string first: `string({text})`"
        elif other == "INT_TYPE":
            help = f"turn it into a Gexo number first: `int({text})` or `float({text})`"
        else:
            help = f"turn it into a Gexo number first: `float({text})` or `int({text})`"
        raise self.error(
            f"`{symbol}` does not work on py values",
            node,
            f"{s.type_name(left_type)} {symbol} {s.type_name(right_type)}",
            help,
        )

    def check_py_for_each(self, node):
        """`for (py x : p)`: Python's `for x in p` (`p` is read into a list
        first). The loop variable may also be an int, float, bool or string."""
        s = _semantic()
        if node.type != PY_TYPE and node.type not in FROM_PYTHON:
            raise self.error(
                f"the items of a py value cannot be {s.a_type(node.type)}",
                self.name_position(node),
                f"declared as {s.type_name(node.type)}",
                f"write `for (py {node.name} : {s.expression_text(node.iterable)})`",
            )
        node.py = "foreach"
        for scope in self.scopes:
            if node.name in scope:
                raise self.error(
                    f"variable `{node.name}` is already declared",
                    self.name_position(node),
                    "declared again here",
                    "pick another name for the loop variable",
                )
        where = self.name_position(node)
        self.scopes.append({node.name: node.type})
        self.scope_positions.append({node.name: where + ("the loop variable",)})
        self.loop_depth += 1
        self.check_block(node.body)
        self.loop_depth -= 1
        self.scopes.pop()
        self.scope_positions.pop()

    def py_variable_call(self, node):
        """True if the call `f(x)` calls a `py` variable `f`."""
        name = node.name
        if "." in name or name in self.functions or self.global_key(name) in self.functions:
            return False
        if not self.is_variable_name(name):
            return False
        try:
            from compiler.ast_nodes import Identifier
        except ImportError:
            from ast_nodes import Identifier
        callee = Identifier(name, line=node.line, column=node.column)
        if node.line is not None:
            callee.span = (node.line, node.column, node.line, node.column + len(name))
        if self.lookup_variable(name, callee) != PY_TYPE:
            return False
        node.py_callee = callee
        return True
