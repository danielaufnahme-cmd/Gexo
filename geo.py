import json
import os
import sys

from compiler.lexer import lex
from compiler.parser import Parser
from compiler.semantic import SemanticAnalyzer, SemanticError
from compiler.codegen import CodeGenerator
from gvm.gvm import GVM, GVMError


def compile_source(source):
    lexer_output = lex(source)
    parser = Parser(lexer_output)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    generator = CodeGenerator()
    bytecode = generator.generate(program)
    return program, analyzer, bytecode


def check_file(gnx_file):
    with open(gnx_file, "r") as f:
        source = f.read()
    _, analyzer, _ = compile_source(source)
    print("Semantic check passed")
    print(f"functions: {analyzer.functions}")
    print(f"global variables: {analyzer.global_variables}")


BYTECODE_FORMAT = "gnxb"
BYTECODE_VERSION = 2


def build_file(gnx_file):
    with open(gnx_file, "r") as f:
        source = f.read()
    _, _, bytecode = compile_source(source)
    gnxb_file = os.path.splitext(gnx_file)[0] + ".gnxb"
    data = {
        "format": BYTECODE_FORMAT,
        "version": BYTECODE_VERSION,
        "functions": bytecode,
    }
    with open(gnxb_file, "w") as f:
        json.dump(data, f, indent=1)
    print(f"Built {gnxb_file}")


def load_bytecode(gnxb_file):
    with open(gnxb_file, "r") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            raise GVMError(f"'{gnxb_file}' is not a valid .gnxb file")
    if not isinstance(data, dict) or data.get("format") != BYTECODE_FORMAT:
        raise GVMError(f"'{gnxb_file}' is not a valid .gnxb file")
    if data.get("version") != BYTECODE_VERSION:
        raise GVMError(
            f"'{gnxb_file}' has bytecode version {data.get('version')}, "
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


def run_file(file):
    if file.endswith(".gnxb"):
        bytecode = load_bytecode(file)
    else:
        with open(file, "r") as f:
            source = f.read()
        _, _, bytecode = compile_source(source)
    vm = GVM(bytecode)
    vm.run()


def main(argv):
    if len(argv) < 2:
        print("GEONEX: no file to compile given")
        print("Usage: python geo.py [check|build|run] <file.gnx>")
        print("       python geo.py run <file.gnxb>")
        sys.exit(1)

    command = argv[1]
    if command in ("check", "build", "run"):
        if len(argv) < 3:
            print(f"GEONEX: no file to {command} given")
            sys.exit(1)
        gnx_file = argv[2]
    else:
        # Legacy: python geo.py file.gnx => check
        command = "check"
        gnx_file = argv[1]

    try:
        if command == "run":
            run_file(gnx_file)
        elif command == "build":
            build_file(gnx_file)
        else:
            check_file(gnx_file)
    except FileNotFoundError:
        print(f"GEONEX: file '{gnx_file}' not found")
        sys.exit(1)
    except SyntaxError as error:
        print(f"Syntax error: {error}")
        sys.exit(1)
    except SemanticError as error:
        print(f"Semantic error: {error}")
        sys.exit(1)
    except GVMError as error:
        print(f"Runtime error: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv)
