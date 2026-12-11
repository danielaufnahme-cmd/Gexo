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


def run_file(gnx_file):
    with open(gnx_file, "r") as f:
        source = f.read()
    _, _, bytecode = compile_source(source)
    vm = GVM(bytecode)
    vm.run()


def main(argv):
    if len(argv) < 2:
        print("GEONEX: no file to compile given")
        print("Usage: python geo.py [check|run] <file.gnx>")
        sys.exit(1)

    command = argv[1]
    if command in ("check", "run"):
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
