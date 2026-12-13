"""Type checking for C functions (a mixin of SemanticAnalyzer, see
compiler/semantic.py and compiler/c_imports.py).

* `c.ptr` is the type `C_PTR_TYPE`: a C pointer. `null` is the NULL
  pointer; a `c.ptr` can only be stored, passed, returned and compared
  with `==` / `!=`. In the bytecode it is an int (the address): after the
  checks, `erase_c_types` turns every `C_PTR_TYPE` in the program into
  `INT_TYPE` and every `null` that is a `c.ptr` into `0`, so the code
  generator and the GVM need nothing new for it.
* `extern` functions have no body; their library must be installed.
* A call of a C function that Gexo cannot call (a struct by value, `...`)
  is an error at the call.
"""

try:
    from compiler import c_imports
    from compiler.ast_nodes import ASTNode, Literal
    from compiler.diagnostics import Note
except ImportError:
    import c_imports
    from ast_nodes import ASTNode, Literal
    from diagnostics import Note

C_PTR_TYPE = "C_PTR_TYPE"


class CSemantic:
    def c_null(self, node, expected):
        """`null` where a `c.ptr` goes: becomes the int 0. Returns the
        type to use for `node`, or None if it is not such a `null`."""
        if expected == C_PTR_TYPE and isinstance(node, Literal) and node.type == "NULL":
            node.type = "INTEGER"
            node.value = "0"
            node.c_null = True
            return C_PTR_TYPE
        return None

    def check_extern_def(self, node):
        """An `extern` declaration: its library must be installed (the
        files to try are kept for the bytecode)."""
        extern = node.extern
        if getattr(node, "c_checked", False):
            return
        node.c_checked = True
        if not extern["files"]:
            try:
                extern["files"] = c_imports.find_library(extern["library"])
            except c_imports.CError as problem:
                where = getattr(node, "library_position", None) or self.name_position(node)
                raise self.error(problem.message, where, problem.label, problem.help, problem.notes)

    def check_c_call(self, node, definition):
        """A call of a C function: refuses those Gexo cannot call."""
        extern = getattr(definition, "extern", None)
        if extern is None:
            return
        where = (node.line, node.column, getattr(node, "written_length", len(node.name)))
        reason = getattr(definition, "c_unsupported", None)
        prototype = getattr(definition, "c_prototype", None)
        notes = [Note(f"the C declaration is `{prototype}`")] if prototype else []
        if reason:
            raise self.error(
                f"Gexo cannot call the C function `{extern['symbol']}`: {reason}",
                where, "not supported",
                "Gexo passes numbers, `bool`, strings (`const char *`) and pointers (`c.ptr`); "
                "a small C wrapper function with such parameters can call it",
                notes,
            )
        self.check_extern_def(definition)
        problem = c_imports.symbol_check(definition)
        if problem is not None:
            raise self.error(problem.message, where, problem.label, problem.help, notes)

    def c_member_help(self, target, member):
        """A help line for an unknown name of a C library module, or None."""
        library = getattr(target, "c_library", None)
        if library is None:
            return None
        alias = target.name.split(".")[-1]
        for guess in (f"{library}_{member}", f"{alias}_{member}"):
            if target.prefix + guess in self.functions:
                return f"did you mean `{alias}.{guess}`? C functions keep their full C names"
        return (f"the C library `{library}` declares no `{member}`; check the name in its "
                "header, or declare it yourself with `extern`")

    def c_signature_note(self, node, name):
        prototype = getattr(node, "c_prototype", None)
        if prototype and not hasattr(node, "signature_span"):
            return [Note(f"`{name}` is the C function `{prototype}`")]
        return None

    def erase_c_types(self, node):
        """`C_PTR_TYPE` -> `INT_TYPE` everywhere in the program (see the
        notes at the top)."""
        if isinstance(node, list):
            for i, item in enumerate(node):
                if isinstance(item, str) and item.startswith(C_PTR_TYPE):
                    node[i] = "INT_TYPE" + item[len(C_PTR_TYPE):]
                else:
                    self.erase_c_types(item)
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, str) and value.startswith(C_PTR_TYPE):
                    node[key] = "INT_TYPE" + value[len(C_PTR_TYPE):]
                elif isinstance(value, (list, dict, ASTNode)):
                    self.erase_c_types(value)
            return
        if isinstance(node, tuple) or not isinstance(node, ASTNode):
            return
        for key, value in vars(node).items():
            if key in ("origin", "target", "main_module"):
                continue
            if isinstance(value, str) and value.startswith(C_PTR_TYPE):
                setattr(node, key, "INT_TYPE" + value[len(C_PTR_TYPE):])
            elif isinstance(value, (list, dict, ASTNode)):
                self.erase_c_types(value)
