import json
import os
import subprocess
import sys

from compiler.lexer import lex
from compiler.parser import Parser
from compiler.semantic import SemanticAnalyzer, SemanticError
from compiler.codegen import CodeGenerator

ROOT = os.path.dirname(os.path.abspath(__file__))


class GVMError(Exception):
    pass


def compile_source(source, path=None):
    # `path`: the file the source comes from; `import utils;` finds
    # utils.gx next to it (see compiler/modules.py).
    lexer_output = lex(source)
    parser = Parser(lexer_output)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer(path)
    analyzer.analyze(program)
    generator = CodeGenerator()
    bytecode = generator.generate(program)
    return program, analyzer, bytecode


def check_file(gx_file):
    with open(gx_file, "r") as f:
        source = f.read()
    _, analyzer, _ = compile_source(source, gx_file)
    print("Semantic check passed")
    print(f"functions: {analyzer.functions}")
    print(f"global variables: {analyzer.global_variables}")


BYTECODE_FORMAT = "gxb"
BYTECODE_VERSION = 7


def build_file(gx_file):
    with open(gx_file, "r") as f:
        source = f.read()
    _, _, bytecode = compile_source(source, gx_file)
    gxb_file = os.path.splitext(gx_file)[0] + ".gxb"
    with open(gxb_file, "w") as f:
        json.dump(bytecode_document(bytecode, gx_file), f, indent=1)
    print(f"Built {gxb_file}")


def build_native_file(gx_file):
    # A standalone executable: the GVM compiles the bytecode to machine code
    # and links it with the system's C linker.
    with open(gx_file, "r") as f:
        source = f.read()
    _, _, bytecode = compile_source(source, gx_file)
    exe = os.path.splitext(gx_file)[0] + (".exe" if os.name == "nt" else "")
    if os.path.abspath(exe) == os.path.abspath(gx_file):
        print(f"GEXO: '{gx_file}' has no .gx extension, so the executable would replace it")
        sys.exit(1)
    gvm = require_gvm()
    sys.stdout.flush()
    result = subprocess.run([gvm, "--native-out", exe, "-"],
                            input=json.dumps(bytecode_document(bytecode, gx_file)), text=True)
    if result.returncode != 0:
        sys.exit(result.returncode)
    print(f"Built {exe}")


def bytecode_document(bytecode, source=None):
    # `source`: the .gx file, named in runtime error messages.
    document = {
        "format": BYTECODE_FORMAT,
        "version": BYTECODE_VERSION,
        "functions": bytecode,
    }
    classes = getattr(bytecode, "classes", None)
    if classes:
        # The classes and their fields (compiler/codegen_objects.py).
        document["classes"] = classes
    c_functions = getattr(bytecode, "c_functions", None)
    if c_functions:
        # The C functions the program calls (compiler/c_imports.py).
        document["c_functions"] = c_functions
    if source is not None:
        document["source"] = source
    python = getattr(bytecode, "python", None)
    if python:
        # The Python that compiled the program (compiler/py_imports.py).
        document["python"] = python
    return document


def load_bytecode(gxb_file):
    # Reads a .gxb file into Python (used for disassembling, not for running).
    with open(gxb_file, "r") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            raise GVMError(f"'{gxb_file}' is not a valid .gxb file")
    if not isinstance(data, dict) or data.get("format") != BYTECODE_FORMAT:
        raise GVMError(f"'{gxb_file}' is not a valid .gxb file")
    if data.get("version") != BYTECODE_VERSION:
        raise GVMError(
            f"'{gxb_file}' has bytecode version {data.get('version')}, "
            f"but this GVM runs version {BYTECODE_VERSION}; build it again"
        )
    functions = data["functions"]
    for function in functions.values():
        code = []
        for op, arg in function["code"]:
            if isinstance(arg, list):
                arg = tuple(arg)
            code.append((op, arg))
        function["code"] = code
    return functions


def find_gvm():
    # The GVM is written in Rust and lives in gvm/. GEXO_GVM can point elsewhere.
    path = os.environ.get("GEXO_GVM")
    if path:
        return path
    exe = "gvm.exe" if os.name == "nt" else "gvm"
    path = os.path.join(ROOT, "gvm", "target", "release", exe)
    return path if os.path.exists(path) else None


def require_gvm():
    gvm = find_gvm()
    if gvm is None:
        manifest = os.path.join(ROOT, "gvm", "Cargo.toml")
        print("GEXO: the GVM is not built yet. Build it with:")
        print(f"      cargo build --release --manifest-path {manifest}")
        sys.exit(1)
    return gvm


def run_file(file):
    # The GVM reports a runtime error as one JSON line on stderr, shown here
    # with the source line (see compiler/diagnostics.py).
    gvm = require_gvm()
    sys.stdout.flush()
    if file.endswith(".gxb"):
        if not os.path.exists(file):
            raise FileNotFoundError(file)
        result = subprocess.run([gvm, "--json-errors", file], stderr=subprocess.PIPE, text=True)
    else:
        with open(file, "r") as f:
            source = f.read()
        _, _, bytecode = compile_source(source, file)
        # The bytecode goes through a temporary file, so the program's
        # standard input stays free for `io.read_line()`.
        import tempfile

        handle, gxb = tempfile.mkstemp(suffix=".gxb", prefix="gexo-run-")
        try:
            with os.fdopen(handle, "w") as f:
                json.dump(bytecode_document(bytecode, file), f)
            result = subprocess.run([gvm, "--json-errors", gxb], stderr=subprocess.PIPE, text=True)
        finally:
            try:
                os.unlink(gxb)
            except OSError:
                pass
    error = None
    for line in result.stderr.splitlines(keepends=True):
        try:
            info = json.loads(line)
        except ValueError:
            info = None
        if isinstance(info, dict) and "error" in info:
            error = info
        else:
            sys.stderr.write(line)
    if error is not None:
        from compiler.diagnostics import format_runtime_error

        source_path = None
        if file.endswith(".gxb") and error.get("file") and not error["file"].startswith("<std>/"):
            # A .gxb names its source as it was given when it was built.
            near = os.path.join(os.path.dirname(file), os.path.basename(error["file"]))
            source_path = error["file"] if os.path.exists(error["file"]) else near
        print(format_runtime_error(error, source_path))
    if result.returncode != 0:
        sys.exit(result.returncode)


def _load_tools():
    # Imported by path too, so installs made before gexo_tools existed still work.
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import gexo_tools
    return gexo_tools


def main(argv):
    if len(argv) < 2:
        print("GEXO: no file to compile given")
        gexo_tools = _load_tools()
        gexo_tools.print_help()
        sys.exit(1)

    command = argv[1]
    if command in ("help", "-h", "--help", "version", "--version", "update", "upgrade",
                   "get", "coffee", "--origin", "pip"):
        gexo_tools = _load_tools()
        if command in ("help", "-h", "--help"):
            gexo_tools.print_help()
        elif command in ("version", "--version"):
            gexo_tools.print_version()
        elif command == "get":
            sys.exit(gexo_tools.run_get(argv[2:]))
        elif command == "pip":
            sys.exit(gexo_tools.run_pip(argv[2:]))
        elif command == "coffee":
            gexo_tools.print_coffee()
        elif command == "--origin":
            gexo_tools.print_origin()
        else:
            sys.exit(gexo_tools.run_update(argv[2:]))
        return
    native = False
    if command == "build" and "--native" in argv[2:]:
        native = True
        argv = [a for a in argv if a != "--native"]
    if command in ("check", "build", "run"):
        if len(argv) < 3:
            print(f"GEXO: no file to {command} given")
            sys.exit(1)
        gx_file = argv[2]
    else:
        # Legacy: python gexo.py file.gx => check
        command = "check"
        gx_file = argv[1]

    try:
        if command == "run":
            run_file(gx_file)
        elif command == "build" and native:
            build_native_file(gx_file)
        elif command == "build":
            build_file(gx_file)
        else:
            check_file(gx_file)
    except FileNotFoundError:
        print(f"GEXO: file '{gx_file}' not found")
        sys.exit(1)
    except (SyntaxError, SemanticError) as error:
        from compiler.diagnostics import format_error

        print(format_error(error, getattr(error, "path", None) or gx_file))
        sys.exit(1)
    except GVMError as error:
        print(f"Runtime error: {error}")
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)


def cli():
    # Entry point for the installed `gexo` command.
    main(sys.argv)


if __name__ == "__main__":
    main(sys.argv)
