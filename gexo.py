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


def check_file(gx_file):
    with open(gx_file, "r") as f:
        source = f.read()
    _, analyzer, _ = compile_source(source)
    print("Semantic check passed")
    print(f"functions: {analyzer.functions}")
    print(f"global variables: {analyzer.global_variables}")


BYTECODE_FORMAT = "gxb"
BYTECODE_VERSION = 3


def build_file(gx_file):
    with open(gx_file, "r") as f:
        source = f.read()
    _, _, bytecode = compile_source(source)
    gxb_file = os.path.splitext(gx_file)[0] + ".gxb"
    data = {
        "format": BYTECODE_FORMAT,
        "version": BYTECODE_VERSION,
        "functions": bytecode,
    }
    with open(gxb_file, "w") as f:
        json.dump(data, f, indent=1)
    print(f"Built {gxb_file}")


def load_bytecode(gxb_file):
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


def run_file(file):
    if file.endswith(".gxb"):
        bytecode = load_bytecode(file)
    else:
        with open(file, "r") as f:
            source = f.read()
        _, _, bytecode = compile_source(source)
    vm = GVM(bytecode)
    vm.run()


def main(argv):
    if len(argv) < 2:
        print("GEXO: no file to compile given")
        print("Usage: gexo [check|build|run] <file.gx>")
        print("       gexo run <file.gxb>")
        sys.exit(1)

    command = argv[1]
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
        elif command == "build":
            build_file(gx_file)
        else:
            check_file(gx_file)
    except FileNotFoundError:
        print(f"GEXO: file '{gx_file}' not found")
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


def cli():
    # Entry point for the installed `gexo` command.
    main(sys.argv)


if __name__ == "__main__":
    main(sys.argv)
