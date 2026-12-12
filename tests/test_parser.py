import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler.ast_nodes import (
    ASTNode,
    Assignment,
    BinaryOp,
    Break,
    Continue,
    For,
    FunctionCall,
    FunctionDef,
    Identifier,
    If,
    Increment,
    Literal,
    Print,
    Program,
    Return,
    UnaryOp,
    VariableDeclaration,
    While,
)
from compiler.lexer import lex
from compiler.parser import Parser, format_expression

passed = 0
failed = 0

ALL_AST_CLASSES = {
    Program,
    VariableDeclaration,
    Assignment,
    Increment,
    FunctionDef,
    Return,
    FunctionCall,
    If,
    While,
    For,
    Print,
    Literal,
    Identifier,
    UnaryOp,
    BinaryOp,
}


def parse_source(source):
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    return program, parser


def check_ast_node(node, seen_classes=None):
    assert isinstance(node, ASTNode), f"Expected ASTNode, got {type(node).__name__}"
    assert node.line is not None and node.line >= 1, f"Invalid line on {node!r}: {node.line}"
    assert node.column is not None and node.column >= 1, f"Invalid column on {node!r}: {node.column}"
    assert len(repr(node)) > 0, f"Empty repr on {type(node).__name__}"

    if seen_classes is not None:
        seen_classes.add(type(node))

    if isinstance(node, Program):
        assert isinstance(node.statements, list)
        for stmt in node.statements:
            check_ast_node(stmt, seen_classes)

    elif isinstance(node, VariableDeclaration):
        assert isinstance(node.type, str)
        assert isinstance(node.name, str)
        assert isinstance(node.is_global, bool)
        if node.value is not None:
            check_ast_node(node.value, seen_classes)

    elif isinstance(node, Assignment):
        assert isinstance(node.name, str)
        assert isinstance(node.operator, str)
        check_ast_node(node.value, seen_classes)

    elif isinstance(node, Increment):
        assert isinstance(node.name, str)
        assert isinstance(node.operator, str)

    elif isinstance(node, FunctionDef):
        assert isinstance(node.return_type, str)
        assert isinstance(node.name, str)
        for param in node.parameters:
            assert set(param.keys()) == {"type", "name"}, f"Unexpected parameter keys: {param}"
        for stmt in node.body:
            check_ast_node(stmt, seen_classes)

    elif isinstance(node, (Break, Continue)):
        pass

    elif isinstance(node, Return):
        if node.value is not None:
            check_ast_node(node.value, seen_classes)

    elif isinstance(node, FunctionCall):
        assert isinstance(node.name, str)
        for arg in node.arguments:
            check_ast_node(arg, seen_classes)

    elif isinstance(node, If):
        check_ast_node(node.condition, seen_classes)
        for stmt in node.body:
            check_ast_node(stmt, seen_classes)
        if node.else_body is not None:
            for stmt in node.else_body:
                check_ast_node(stmt, seen_classes)

    elif isinstance(node, While):
        check_ast_node(node.condition, seen_classes)
        for stmt in node.body:
            check_ast_node(stmt, seen_classes)

    elif isinstance(node, For):
        check_ast_node(node.init, seen_classes)
        check_ast_node(node.condition, seen_classes)
        check_ast_node(node.update, seen_classes)
        for stmt in node.body:
            check_ast_node(stmt, seen_classes)

    elif isinstance(node, Print):
        assert isinstance(node.newline, bool)
        if node.value is not None:
            check_ast_node(node.value, seen_classes)

    elif isinstance(node, Literal):
        assert isinstance(node.type, str)
        assert isinstance(node.value, str)

    elif isinstance(node, Identifier):
        assert isinstance(node.name, str)

    elif isinstance(node, UnaryOp):
        assert isinstance(node.operator, str)
        check_ast_node(node.operand, seen_classes)

    elif isinstance(node, BinaryOp):
        assert isinstance(node.operator, str)
        check_ast_node(node.left, seen_classes)
        check_ast_node(node.right, seen_classes)

    elif type(node).__name__ == "Import":
        assert node.module == "gexo.zen"

    else:
        raise AssertionError(f"Unknown AST node class: {type(node).__name__}")


def expect_valid(name, source):
    global passed, failed
    try:
        program, parser = parse_source(source)
        check_ast_node(program)
        passed += 1
        print(f"PASS: {name}")
        return program, parser
    except Exception as error:
        failed += 1
        print(f"FAIL: {name} -> unexpected {type(error).__name__}: {error}")
        return None, None


def expect_syntax_error(name, source, expected_message):
    global passed, failed
    try:
        parse_source(source)
        failed += 1
        print(f"FAIL: {name} -> expected SyntaxError containing '{expected_message}', got success")
    except SyntaxError as error:
        if expected_message in str(error):
            passed += 1
            print(f"PASS: {name}")
        else:
            failed += 1
            print(
                f"FAIL: {name} -> expected '{expected_message}', "
                f"got '{error}'"
            )
    except Exception as error:
        failed += 1
        print(
            f"FAIL: {name} -> expected SyntaxError, "
            f"got raw {type(error).__name__}: {error}"
        )


def test_stress_file():
    global passed, failed
    stress_path = os.path.join(ROOT_DIR, "examples", "stress_test.gx")
    with open(stress_path, "r") as f:
        source = f.read()

    program, _ = expect_valid("full stress_test.gx program", source)
    if program is not None:
        seen_classes = set()
        check_ast_node(program, seen_classes)
        missing_classes = ALL_AST_CLASSES - seen_classes
        if not missing_classes:
            passed += 1
            print("PASS: stress_test.gx covers all 15 AST node classes")
        else:
            failed += 1
            print(f"FAIL: missing AST classes in stress_test.gx: {missing_classes}")


def test_valid_syntax_and_ast():
    global passed, failed

    program, _ = expect_valid("import gexo.zen anywhere at the top level", 'println(1);\nimport gexo.zen;\n')
    if program is not None:
        node = program.statements[1]
        if type(node).__name__ != "Import" or node.module != "gexo.zen" or node.span != (2, 1, 2, 17):
            passed -= 1
            failed += 1
            print(f"FAIL: import node -> {node!r} {getattr(node, 'span', None)}")
    expect_syntax_error("import of another gexo module", "import gexo.io;", "there is no official module `gexo.io`")
    expect_syntax_error("import of something else", "import os;", "Gexo has no imports")
    expect_syntax_error("import inside a function", "void f() { import gexo.zen; }", "only works at the top level")

    expect_valid(
        "parser accepts undefined variable syntactically",
        "println(x);",
    )

    expect_valid(
        "parser accepts type mismatch syntactically",
        'int x = "hi";',
    )

    expect_valid(
        "parser accepts non-bool condition syntactically",
        "if (5) { println(1); }",
    )

    program, _ = expect_valid(
        "assignment and increment operator consistency",
        """
        int x = 1;
        x = 2;
        x += 3;
        x++;
        """,
    )
    if program is not None:
        stmts = program.statements
        if (
            isinstance(stmts[0], VariableDeclaration)
            and isinstance(stmts[1], Assignment)
            and isinstance(stmts[2], Assignment)
            and isinstance(stmts[3], Increment)
            and stmts[1].operator == "EQUALS"
            and stmts[2].operator == "PLUS_EQUALS"
            and stmts[3].operator == "PLUS_PLUS"
        ):
            passed += 1
            print("PASS: assignment and increment AST classes store token type operators")
        else:
            failed += 1
            print(f"FAIL: inconsistent AST nodes or operators in {stmts}")

        expr_text = format_expression(
            BinaryOp(
                Literal("1", "INTEGER"),
                "PLUS",
                Literal("2", "INTEGER"),
            )
        )
        if expr_text == "1 + 2":
            passed += 1
            print("PASS: format_expression handles binary expression")
        else:
            failed += 1
            print(f"FAIL: format_expression returned {expr_text!r}")


def test_broken_eof_and_syntax():
    expect_syntax_error("EOF after type", "int", "expected a name after `int`, found end of file")
    expect_syntax_error("EOF after identifier", "int x", "missing `;` after `x`")
    expect_syntax_error("EOF after global", "global", "expected a type after `global`, found end of file")
    expect_syntax_error("EOF after global type", "global int", "expected a name after `int`, found end of file")
    expect_syntax_error("EOF after equals", "int x =", "expected a value after `=`, found end of file")
    expect_syntax_error("EOF after binary op", "int x = 1 +", "expected a value after `+`, found end of file")
    expect_syntax_error("EOF in parenthesized expr", "int x = (1 + 2", "missing `)`")
    expect_syntax_error("EOF in unclosed block", "void f() {", "has no closing `}`")
    expect_syntax_error("EOF after else", "if (true) { println(1); } else", "expected `{` to start the body of this `else`, found end of file")
    expect_syntax_error("EOF mid for", "for (int i = 0;", "expected a value after `;`, found end of file")
    expect_syntax_error("EOF mid while", "while (", "expected a value, found end of file")
    expect_syntax_error("EOF mid function call", "int f(int a) { return a; } f(1", "missing `)`")
    expect_syntax_error("EOF after void return", "void f() { return", "missing `;` after `return`")

    expect_syntax_error("missing semicolon on declaration", "int x = 5", "missing `;` at the end of the statement")
    expect_syntax_error("missing semicolon on declaration after expr", "int x = 5 + 1", "missing `;` at the end of the statement")
    expect_syntax_error("missing semicolon on assignment", "int x = 1; x = 2", "missing `;` at the end of the statement")
    expect_syntax_error("missing semicolon on increment", "int x = 1; x++", "missing `;` at the end of the statement")
    expect_syntax_error("missing semicolon on print", "println(1)", "missing `;` at the end of the statement")
    expect_syntax_error("missing semicolon on call statement", "void f() {} f()", "missing `;` at the end of the statement")
    expect_syntax_error("missing semicolon on void return", "void f() { return }", "missing `;` after `return`")
    expect_syntax_error("missing semicolon on non-void return", "int f() { return 1 }", "missing `;` at the end of the statement")
    expect_syntax_error("void variable declaration", "void x = 5;", "a variable cannot have the type `void`")
    expect_syntax_error("missing comma in function call", "int add(int a, int b) { return a + b; } add(1 2);", "expected `,` or `)` in the argument list, found `2`")
    expect_syntax_error("stray else statement", "else { println(1); }", "`else` without a matching `if`")
    expect_syntax_error("empty print() call", "print();", "`print` needs a value to print")
    expect_syntax_error("broken for update", "for (int i = 0; i < 3; 123) {}", "expected a variable name, found `123`")


def test_cli_execution():
    global passed, failed
    stress_path = os.path.join(ROOT_DIR, "examples", "stress_test.gx")

    result = subprocess.run(
        [sys.executable, "gexo.py", stress_path],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0 and "Traceback" not in result.stderr and len(result.stdout.strip()) > 0:
        passed += 1
        print("PASS: CLI succeeds on stress_test.gx")
    else:
        failed += 1
        print(f"FAIL: CLI on stress_test.gx -> rc={result.returncode}, stderr={result.stderr}")

    with tempfile.NamedTemporaryFile("w", suffix=".gx", delete=False) as tmp:
        tmp.write("int x = ;\n")
        tmp_path = tmp.name

    try:
        res = subprocess.run(
            [sys.executable, "gexo.py", tmp_path],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
        )
        if res.returncode == 1 and "error: expected a value after `=`" in res.stdout and "Traceback" not in res.stderr:
            passed += 1
            print("PASS: CLI rejects syntax error cleanly")
        else:
            failed += 1
            print(
                f"FAIL: CLI rejects syntax error cleanly -> rc={res.returncode}, "
                f"stdout={res.stdout!r}, stderr={res.stderr!r}"
            )
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def test_break_continue():
    global passed, failed

    program, _ = expect_valid(
        "break and continue in loops",
        "while (true) { break; }\nfor (int i = 0; i < 3; i++) { if (i == 1) { continue; } }",
    )
    if program is not None:
        body = program.statements[0].body[0]
        inner = program.statements[1].body[0].body[0]
        if isinstance(body, Break) and isinstance(inner, Continue) and body.span == (1, 16, 1, 22):
            passed += 1
            print("PASS: break and continue nodes")
        else:
            failed += 1
            print(f"FAIL: break and continue nodes -> {body!r} {inner!r}")
    # The parser does not know about loops; the semantic pass checks that.
    expect_valid("break outside a loop parses", "break;")


if __name__ == "__main__":
    test_stress_file()
    test_valid_syntax_and_ast()
    test_broken_eof_and_syntax()
    test_break_continue()
    test_cli_execution()

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed > 0:
        sys.exit(1)
