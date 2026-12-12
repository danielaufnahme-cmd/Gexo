"""The compiler side of the browser playground (runs in Pyodide).

The website build copies this file, gexo.py and compiler/*.py into the site,
so the playground always runs the same compiler as the repository. The page
calls two functions:

- compile_program(source, filename) -> (True, bytecode JSON) or
  (False, the rendered compile error)
- format_runtime(error_json, source, filename) -> the rendered runtime error,
  from the JSON the GVM (WebAssembly) reports

Errors are rendered with terminal colours (ANSI codes); the page turns those
into styled HTML.
"""

import json

import gexo
from compiler.diagnostics import format_error, format_runtime_error
from compiler.semantic import SemanticError


def _save(source, filename):
    # The diagnostics read the source back from the file, like the CLI does.
    with open(filename, "w") as f:
        f.write(source)


def compile_program(source, filename="program.gx"):
    _save(source, filename)
    try:
        _, _, bytecode = gexo.compile_source(source)
    except (SyntaxError, SemanticError) as error:
        return False, format_error(error, filename, color=True)
    except RecursionError:
        return False, "error: the program is nested too deeply to compile"
    return True, json.dumps(gexo.bytecode_document(bytecode, filename))


def format_runtime(error_json, source, filename="program.gx"):
    _save(source, filename)
    return format_runtime_error(json.loads(error_json), filename, color=True)
