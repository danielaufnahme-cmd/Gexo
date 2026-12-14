"""Modules: `import math;`, `import utils;`, `import lib.utils;`.

How a name is found, for `import a.b;` in the file `dir/x.gx`:

1. `gexo.` is kept for Gexo's own modules (only `gexo.zen`, handled by the
   parser and the code generator), `py.` for Python modules
   (compiler/py_imports.py) and `c.` for C libraries (compiler/c_imports.py).
2. A standard module: `std/a/b.gx` next to the compiler. If `dir/a/b.gx`
   exists too, that is an error (rename the file): a standard module never
   silently hides a file of yours, and a file of yours never silently
   replaces a standard module.
3. A file of the program: `dir/a/b.gx`, next to the importing file.

The code uses the last part of the name: after `import lib.utils;` a
function `add` of that file is called as `utils.add(1, 2)`, and its global
`PI` read as `utils.PI`. Inside its own file a module uses its names as
they are (`add(1, 2)`).

Every module is loaded once, however often it is imported. Imports come
first in a file (only `import gexo.zen;` may stand anywhere), and a cycle
(`a` imports `b`, `b` imports `a`) is an error.

A module's top-level code (its global variables and any statements) runs
once, where it is first imported, before the code that imports it, so its
globals have their values before anything else uses them.

The result is still one program: `resolve_imports` puts the modules'
statements in front of the importing file's (in the order they run) and
gives their functions, classes and globals full names: `add` of the
module `lib.utils` becomes `lib.utils.add`, its class `Point` becomes
`lib.utils.Point` (written `utils.Point` in the importing file). The semantic pass then gives every use
of a name its full name too, so the code generator sees one program with
unique names, and `gexo build` makes one self-contained bytecode file.
"""

import os

try:
    from compiler.diagnostics import STD_DIR, STD_PREFIX, Diagnostic, Note, closest_name, make_error
    from compiler import c_imports
    from compiler.lexer import lex
    from compiler.parser import Parser
except ImportError:
    from diagnostics import STD_DIR, STD_PREFIX, Diagnostic, Note, closest_name, make_error
    import c_imports
    from lexer import lex
    from parser import Parser


class Module:
    """One loaded file: the main program or an imported module."""

    def __init__(self, name, path, display, is_std, program):
        self.name = name  # "" for the main program, else e.g. "lib.utils"
        self.prefix = name + "." if name else ""
        self.path = path  # where the file is (None: source given as text)
        self.display = display  # how messages and the bytecode name it
        self.is_std = is_std
        self.program = program
        self.imports = {}  # name used in the code -> Module
        self.python_imports = {}  # name used in the code -> its `import py.x;`

    def __repr__(self):
        return f"Module({self.name or '<main>'!r})"


def std_module_names():
    """Names of the standard modules, e.g. ["files", "io", "math", "strings"]."""
    names = []
    for folder, _, files in os.walk(STD_DIR):
        for file in files:
            if file.endswith(".gx"):
                relative = os.path.relpath(os.path.join(folder, file[:-3]), STD_DIR)
                names.append(relative.replace(os.sep, "."))
    return sorted(names)


def _semantic_error():
    try:
        from compiler.semantic import SemanticError
    except ImportError:
        from semantic import SemanticError
    return SemanticError


def _error(message, where, label=None, help=None, notes=None, path=None):
    line, column, length = where
    error = make_error(
        _semantic_error(), Diagnostic("semantic", message, line, column, length, label, help, notes)
    )
    if path is not None:
        error.path = path
    return error


def _name_position(node):
    return getattr(node, "module_position", (node.line, node.column, len(node.module)))


class _Loader:
    def __init__(self, main):
        self.main = main
        if main.path:
            self.root = os.path.dirname(os.path.abspath(main.path))
        else:
            self.root = os.getcwd()
        self.by_file = {}  # real path -> Module
        if main.path:
            self.by_file[os.path.realpath(main.path)] = main
        self.loading = [main]  # the chain of files being loaded, for cycles

    def folder_of(self, module):
        if module.is_std:
            return os.path.dirname(module.path)
        if module.path:
            return os.path.dirname(os.path.abspath(module.path))
        return self.root

    def display_folder(self, module):
        if module.is_std:
            return os.path.dirname(module.display)
        if module.display:
            return os.path.dirname(module.display)
        return ""

    def load_imports(self, module):
        first_statement = None
        for node in module.program.statements:
            if type(node).__name__ != "Import":
                if first_statement is None:
                    first_statement = node
                continue
            if node.module == "gexo.zen":
                continue
            if first_statement is not None:
                raise _error(
                    "`import` must come before the rest of the file",
                    _name_position(node),
                    "after other code",
                    "move this line up, above the first statement",
                    [Note("the first statement is here", first_statement.line, first_statement.column, 1)],
                    module.display,
                )
            if getattr(node, "python_module", None) is not None:
                self.python_import(node, module)
                continue
            alias = node.module.split(".")[-1]
            if alias in module.python_imports:
                raise _error(f"two imports are both called `{alias}`", _name_position(node),
                             "imported again here",
                             f"`{module.python_imports[alias].module}` is also `{alias}`; "
                             f"give it another name with `as`, e.g. `import "
                             f"{module.python_imports[alias].module} as py_{alias};`",
                             None, module.display)
            if node.module.startswith("c."):
                target = c_imports.load_module(self, node, module, _error)  # a C library
            else:
                target = self.find(node, module)
            if alias in module.imports:
                earlier = module.imports[alias]
                if earlier is target:
                    message = f"`{node.module}` is imported twice"
                    help = "remove this line"
                else:
                    message = f"two imports are both called `{alias}`"
                    help = (f"`{earlier.name}` and `{node.module}` would both be used as "
                            f"`{alias}.name`; rename one of the files")
                raise _error(message, _name_position(node), "imported again here", help, None,
                             module.display)
            node.target = target
            module.imports[alias] = target

    def python_import(self, node, module):
        """`import py.math;`: a Python module (compiler/py_imports.py),
        found when the program is checked."""
        alias = node.alias
        if alias in module.python_imports or alias in module.imports:
            raise _error(f"two imports are both called `{alias}`", node.alias_position,
                         "imported again here",
                         f"give one another name with `as`, e.g. `import {node.module} as py_{alias};`",
                         None, module.display)
        module.python_imports[alias] = node

    def find(self, node, importer):
        parts = node.module.split(".")
        relative = os.path.join(*parts) + ".gx"
        std_file = os.path.join(STD_DIR, relative)
        local_file = os.path.join(self.folder_of(importer), relative)
        shown_local = os.path.join(self.display_folder(importer), relative)
        if os.path.isfile(std_file):
            if not importer.is_std and os.path.isfile(local_file):
                raise _error(
                    f"`{node.module}` is a standard module, and there is also a file "
                    f"`{shown_local}`",
                    _name_position(node),
                    "two modules with this name",
                    f"rename `{shown_local}` (standard modules keep their names, "
                    "so a file cannot replace one by accident)",
                    None,
                    importer.display,
                )
            return self.load(std_file, node, importer, node.module, True)
        if not importer.is_std and os.path.isfile(local_file):
            return self.load(local_file, node, importer, None, False)
        help = f"there is no file `{shown_local}` and no standard module `{node.module}`"
        suggestion = closest_name(node.module, std_module_names())
        if suggestion is not None:
            help = f"did you mean the standard module `{suggestion}`? ({help})"
        raise _error(f"cannot find module `{node.module}`", _name_position(node), "not found",
                     help, None, importer.display)

    def module_name(self, file):
        relative = os.path.relpath(os.path.abspath(file)[:-3], self.root)
        if relative.startswith(".."):
            # Only through links; any unique name will do.
            relative = os.path.abspath(file)[:-3].lstrip(os.sep)
        return relative.replace(os.sep, ".").replace("/", ".")

    def load(self, file, node, importer, name, is_std):
        key = os.path.realpath(file)
        module = self.by_file.get(key)
        if module is not None:
            if module in self.loading:
                chain = self.loading[self.loading.index(module):] + [module]
                names = " -> ".join(f"`{m.name or os.path.basename(m.display or 'main')}`"
                                    for m in chain)
                raise _error(
                    f"import cycle: {names}",
                    _name_position(node),
                    "this import closes the cycle",
                    "modules cannot import each other in a circle; move what both need "
                    "into a third module",
                    None,
                    importer.display,
                )
            return module
        if name is None:
            name = self.module_name(file)
        if is_std:
            display = STD_PREFIX + "/".join(name.split(".")) + ".gx"
        else:
            display = os.path.join(self.display_folder(importer), *node.module.split(".")) + ".gx"
        with open(file, "r", encoding="utf-8") as f:
            source = f.read()
        try:
            program = Parser(lex(source), allow_builtin=is_std).parse_program()
        except SyntaxError as error:
            error.path = display
            raise
        module = Module(name, file, display, is_std, program)
        self.by_file[key] = module
        self.loading.append(module)
        self.load_imports(module)
        self.loading.pop()
        return module


def _flatten(module, out, done):
    """The statements of `module`, with the modules it imports in front (the
    first time each one is imported), in the order they run."""
    for node in module.program.statements:
        kind = type(node).__name__
        if kind == "Import" and getattr(node, "python_module", None) is not None:
            # `import py.math;` declares the constant `math`, a `py` value.
            out.append(_python_constant(node, module))
            continue
        if kind == "Import" and node.module != "gexo.zen":
            target = node.target
            if target not in done:
                done.add(target)
                _flatten(target, out, done)
            helper = getattr(target, "c_helper", None)  # `c` of a C library
            if helper is not None and helper not in done:
                done.add(helper)
                _flatten(helper, out, done)
            continue
        if kind == "FunctionDef" and module.prefix and not hasattr(node, "local_name"):
            node.local_name = node.name
            node.name = module.prefix + node.name
        if kind == "ClassDef" and module.prefix and not hasattr(node, "local_name"):
            # `class Circle` of `lib.shapes` is `lib.shapes.Circle`, its
            # methods `lib.shapes.Circle.area`.
            node.local_name = node.name
            node.name = module.prefix + node.name
            for member in ([node.constructor] if node.constructor else []) + node.methods:
                member.name = node.name + "." + member.member_name
        node.origin = module
        out.append(node)


def _python_constant(node, module):
    """The hidden `const py math = <the module math>;` of `import py.math;`."""
    try:
        from compiler.ast_nodes import VariableDeclaration
        from compiler.py_imports import PY_TYPE, PyImport
    except ImportError:
        from ast_nodes import VariableDeclaration
        from py_imports import PY_TYPE, PyImport
    value = PyImport(node.python_module, line=node.line, column=node.column)
    value.span = getattr(node, "span", None) or (node.line, node.column, node.line, node.column + 1)
    value.module_position = node.module_position
    declaration = VariableDeclaration(PY_TYPE, node.alias, value, is_global=True,
                                      line=node.line, column=node.column, is_const=True)
    declaration.name_line, declaration.name_column = node.alias_position[:2]
    declaration.python_import = node
    declaration.span = value.span
    declaration.origin = module
    return declaration


def resolve_imports(program, path=None):
    """Loads every module `program` imports (and the ones they import) and
    puts their statements into `program` (see the notes at the top).
    Returns the Module of the main program. Safe to call twice."""
    main = getattr(program, "main_module", None)
    if main is not None:
        return main
    main = Module("", path, path, False, program)
    has_imports = any(type(n).__name__ == "Import" and n.module != "gexo.zen"
                      for n in program.statements)
    if has_imports:
        loader = _Loader(main)
        loader.load_imports(main)
        c_imports.add_constants([main] + list(loader.by_file.values()))
        statements = []
        _flatten(main, statements, {main})
        program.statements = statements
    else:
        for node in program.statements:
            node.origin = main
    program.main_module = main
    return main
