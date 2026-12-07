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
    stress_path = os.path.join(ROOT_DIR, "examples", "stress_test.gnx")
    with open(stress_path, "r") as f:
        source = f.read()

    program, _ = expect_valid("full stress_test.gnx program", source)
    if program is not None:
        seen_classes = set()
        check_ast_node(program, seen_classes)
        missing_classes = ALL_AST_CLASSES - seen_classes
        if not missing_classes:
            passed += 1
            print("PASS: stress_test.gnx covers all 15 AST node classes")
        else:
            failed += 1
            print(f"FAIL: missing AST classes in stress_test.gnx: {missing_classes}")


def test_valid_syntax_and_ast():
    global passed, failed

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
    expect_syntax_error("EOF after type", "int", "Expected IDENTIFIER, but got EOF")
    expect_syntax_error("EOF after identifier", "int x", "Expected '=', ';', or '('")
    expect_syntax_error("EOF after global", "global", "Expected a type, but got EOF")
    expect_syntax_error("EOF after global type", "global int", "Expected IDENTIFIER, but got EOF")
    expect_syntax_error("EOF after equals", "int x =", "Expected a value, but got EOF")
    expect_syntax_error("EOF after binary op", "int x = 1 +", "Expected a value, but got EOF")
    expect_syntax_error("EOF in parenthesized expr", "int x = (1 + 2", "Expected RPAREN, but got EOF")
    expect_syntax_error("EOF in unclosed block", "void f() {", "Expected RBRACE to close the block")
    expect_syntax_error("EOF after else", "if (true) { println(1); } else", "Expected LBRACE, but got EOF")
    expect_syntax_error("EOF mid for", "for (int i = 0;", "Expected a value, but got EOF")
    expect_syntax_error("EOF mid while", "while (", "Expected a value, but got EOF")
    expect_syntax_error("EOF mid function call", "int f(int a) { return a; } f(1", "Expected RPAREN, but got EOF")
    expect_syntax_error("EOF after void return", "void f() { return", "Expected a value, but got EOF")

    expect_syntax_error("missing semicolon on declaration", "int x = 5", "Expected SEMICOLON, but got EOF")
    expect_syntax_error("missing semicolon on declaration after expr", "int x = 5 + 1", "Expected SEMICOLON, but got EOF")
    expect_syntax_error("missing semicolon on assignment", "int x = 1; x = 2", "Expected SEMICOLON, but got EOF")
    expect_syntax_error("missing semicolon on increment", "int x = 1; x++", "Expected SEMICOLON, but got EOF")
    expect_syntax_error("missing semicolon on print", "println(1)", "Expected SEMICOLON, but got EOF")
    expect_syntax_error("missing semicolon on call statement", "void f() {} f()", "Expected SEMICOLON, but got EOF")
    expect_syntax_error("missing semicolon on void return", "void f() { return }", "Expected a value, but got RBRACE")
    expect_syntax_error("missing semicolon on non-void return", "int f() { return 1 }", "Expected SEMICOLON, but got RBRACE")
    expect_syntax_error("void variable declaration", "void x = 5;", "Expected a type, but got VOID_TYPE")
    expect_syntax_error("missing comma in function call", "int add(int a, int b) { return a + b; } add(1 2);", "Expected RPAREN, but got INTEGER")
    expect_syntax_error("stray else statement", "else { println(1); }", "Expected a statement, but got ELSE")
    expect_syntax_error("empty print() call", "print();", "Expected a value, but got RPAREN")
    expect_syntax_error("broken for update", "for (int i = 0; i < 3; 123) {}", "Expected IDENTIFIER, but got INTEGER")


def test_cli_execution():
    global passed, failed
    stress_path = os.path.join(ROOT_DIR, "examples", "stress_test.gnx")

    result = subprocess.run(
        [sys.executable, "geo.py", stress_path],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0 and "Traceback" not in result.stderr and len(result.stdout.strip()) > 0:
        passed += 1
        print("PASS: CLI succeeds on stress_test.gnx")
    else:
        failed += 1
        print(f"FAIL: CLI on stress_test.gnx -> rc={result.returncode}, stderr={result.stderr}")

    with tempfile.NamedTemporaryFile("w", suffix=".gnx", delete=False) as tmp:
        tmp.write("int x = ;\n")
        tmp_path = tmp.name

    try:
        res = subprocess.run(
            [sys.executable, "geo.py", tmp_path],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
        )
        if res.returncode == 1 and "Syntax error: Expected a value" in res.stdout and "Traceback" not in res.stderr:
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


if __name__ == "__main__":
    test_stress_file()
    test_valid_syntax_and_ast()
    test_broken_eof_and_syntax()
    test_cli_execution()

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed > 0:
        sys.exit(1)
