import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler.ast_nodes import (
    ClassDef,
    FieldAccess,
    FieldAssignment,
    FieldIncrement,
    NewObject,
    This,
    ArrayLiteral,
    ASTNode,
    Assignment,
    BinaryOp,
    Break,
    Continue,
    Conversion,
    For,
    ForEach,
    FunctionCall,
    FunctionDef,
    Identifier,
    If,
    Increment,
    Index,
    IndexAssignment,
    IndexIncrement,
    Literal,
    MethodCall,
    NewArray,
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
            assert set(param.keys()) <= {"type", "name", "type_position"} and {"type", "name"} <= set(param.keys()), \
                f"Unexpected parameter keys: {param}"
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

    elif isinstance(node, (Break, Continue)):
        pass

    elif isinstance(node, Conversion):
        assert node.type in ("INT_TYPE", "FLOAT_TYPE", "STRING_TYPE", "BOOL_TYPE", "CHAR_TYPE")
        check_ast_node(node.value, seen_classes)

    elif type(node).__name__ == "Import":
        assert isinstance(node.module, str) and node.module

    elif isinstance(node, ArrayLiteral):
        for element in node.elements:
            check_ast_node(element, seen_classes)

    elif isinstance(node, NewArray):
        assert isinstance(node.element_type, str)
        check_ast_node(node.size, seen_classes)

    elif isinstance(node, Index):
        check_ast_node(node.array, seen_classes)
        check_ast_node(node.index, seen_classes)

    elif isinstance(node, (IndexAssignment, IndexIncrement)):
        assert isinstance(node.target, Index)
        assert isinstance(node.operator, str)
        check_ast_node(node.target, seen_classes)
        if isinstance(node, IndexAssignment):
            check_ast_node(node.value, seen_classes)

    elif isinstance(node, MethodCall):
        assert isinstance(node.name, str)
        check_ast_node(node.object, seen_classes)
        for arg in node.arguments:
            check_ast_node(arg, seen_classes)

    elif isinstance(node, ForEach):
        assert isinstance(node.type, str) and isinstance(node.name, str)
        check_ast_node(node.iterable, seen_classes)
        for stmt in node.body:
            check_ast_node(stmt, seen_classes)

    elif isinstance(node, ClassDef):
        assert isinstance(node.name, str)
        for member in node.fields + node.methods + ([node.constructor] if node.constructor else []):
            check_ast_node(member, seen_classes)

    elif isinstance(node, NewObject):
        assert isinstance(node.class_name, str)
        for arg in node.arguments:
            check_ast_node(arg, seen_classes)

    elif isinstance(node, FieldAccess):
        assert isinstance(node.name, str)
        check_ast_node(node.object, seen_classes)

    elif isinstance(node, (FieldAssignment, FieldIncrement)):
        assert isinstance(node.target, FieldAccess)
        assert isinstance(node.operator, str)
        check_ast_node(node.target, seen_classes)
        if isinstance(node, FieldAssignment):
            check_ast_node(node.value, seen_classes)

    elif isinstance(node, This):
        pass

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
    program, _ = expect_valid("python imports", "import py.math;\nimport py.numpy as np;\npy x = np.zeros(3);\npy[] xs = [x];\n")
    if program is not None:
        first, second, declaration = program.statements[0], program.statements[1], program.statements[2]
        if (first.python_module, first.alias, second.python_module, second.alias, declaration.type,
                program.statements[3].type) != ("math", "math", "numpy", "np", "PY_TYPE", "PY_TYPE[]"):
            passed -= 1
            failed += 1
            print(f"FAIL: python import nodes -> {first!r} {second!r} {declaration!r}")
        elif type(declaration.value).__name__ != "MethodCall":
            passed -= 1
            failed += 1
            print(f"FAIL: `np.zeros(3)` is a method call on `np` -> {declaration.value!r}")
    expect_syntax_error("import of py alone", "import py;", "`import py;` needs the name of a Python module")
    expect_syntax_error("python import alias without a name", "import py.numpy as 5;", "expected a name after `as`")
    expect_syntax_error("import of a string", "import \"os\";", "expected a module name after `import`")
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


def test_break_continue_const_char():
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

    program, _ = expect_valid("const declarations", "const int MAX = 10;\nglobal const char C = 'x';\nint y = 1;")
    if program is not None:
        a, b, c = program.statements
        if (a.is_const and not a.is_global and b.is_const and b.is_global
                and b.type == "CHAR_TYPE" and not c.is_const):
            passed += 1
            print("PASS: const flags")
        else:
            failed += 1
            print(f"FAIL: const flags -> {program.statements!r}")
    expect_syntax_error("const without a value", "const int MAX;", "the constant `MAX` needs a value")
    expect_syntax_error("const without a type", "const MAX = 1;", "expected a type after `const`, found `MAX`")
    expect_syntax_error("const global order", "const global int X = 1;", "`global` comes before `const`")
    expect_syntax_error("break with a value", "while (true) { break 2; }", "expected `;` after `break`")
    expect_syntax_error("continue without ;", "while (true) { continue }", "missing `;`")

    program, _ = expect_valid(
        "char literals and conversions",
        "char a = 'a';\nchar b = '\\n';\nchar q = '\\'';\nchar s = '\\\\';\nchar t = '\\t';\nchar z = '\\0';\nchar u = 'é';\nint n = int(a);\nchar m = char(n + 1);",
    )
    if program is not None:
        values = [st.value.value for st in program.statements[:7]]
        conversion = program.statements[8].value
        if (values == ["a", "\n", "'", "\\", "\t", "\0", "é"]
                and isinstance(conversion, Conversion) and conversion.type == "CHAR_TYPE"
                and format_expression(conversion) == "char(n + 1)"
                and format_expression(program.statements[1].value) == "'\\n'"):
            passed += 1
            print("PASS: char literal values and conversion nodes")
        else:
            failed += 1
            print(f"FAIL: char literal values -> {values!r} {conversion!r}")
    expect_syntax_error("empty char", "char c = '';", "empty char literal")
    expect_syntax_error("two characters in a char", "char c = 'ab';", "a char literal holds only one character")
    expect_syntax_error("unknown escape", "char c = '\\x';", "unknown escape `\\x`")
    expect_syntax_error("unterminated char", "char c = 'a", "unterminated char literal")
    expect_syntax_error("char is a keyword", "int char = 1;", "`char` is a reserved word")
    expect_syntax_error("empty conversion", "int n = int();", "`int(...)` needs a value to convert")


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


def test_arrays():
    global passed, failed
    source = """
int[] xs = [1, 2, 3];
float[][] grid = new float[3][];
string[] none = [];
int[] make(int n, bool[] flags) { return new int[n]; }
xs[0] = 5; xs[i + 1] += 2; xs[2]++; grid[0][1] -= 1.5;
xs.push(4);
int last = xs.pop() + xs[len(xs) - 1];
for (int x : xs) { println(x); }
for (int[] row : [[1], []]) { println(row); }
for (int i = 0; i < 3; i++) { xs[i] = i; }
"""
    program, _ = expect_valid("arrays: types, literals, new, index, methods, for-each", source)
    if program is None:
        return
    s = program.statements
    checks = [
        (s[0].type == "INT_TYPE[]" and isinstance(s[0].value, ArrayLiteral), "int[] declaration"),
        (s[1].type == "FLOAT_TYPE[][]" and isinstance(s[1].value, NewArray)
         and s[1].value.element_type == "FLOAT_TYPE[]", "new float[3][]"),
        (s[2].value.elements == [], "empty literal"),
        (s[3].return_type == "INT_TYPE[]" and s[3].parameters[1]["type"] == "BOOL_TYPE[]", "array parameters and result"),
        (isinstance(s[4], IndexAssignment) and s[4].operator == "EQUALS", "xs[0] = 5"),
        (isinstance(s[5], IndexAssignment) and s[5].operator == "PLUS_EQUALS", "xs[i + 1] += 2"),
        (isinstance(s[6], IndexIncrement), "xs[2]++"),
        (isinstance(s[7].target.array, Index), "grid[0][1] -= 1.5"),
        (isinstance(s[8], MethodCall) and s[8].name == "push", "xs.push(4)"),
        (isinstance(s[9].value.left, MethodCall), "xs.pop() in an expression"),
        (isinstance(s[10], ForEach) and s[10].name == "x", "for-each"),
        (isinstance(s[11], ForEach) and s[11].type == "INT_TYPE[]", "for-each over arrays"),
        (isinstance(s[12], For), "plain for loop still works"),
        (format_expression(s[9].value) == "xs.pop() + xs[len(xs) - 1]", "format_expression"),
    ]
    for ok, name in checks:
        if ok:
            passed += 1
            print(f"PASS: arrays: {name}")
        else:
            failed += 1
            print(f"FAIL: arrays: {name}")

    expect_syntax_error("arrays: sized inner dimension", "int[][] g = new int[3][4];",
                        "only the first size of a nested array can be given")
    expect_syntax_error("arrays: new without a size", "int[] g = new int[];", "`new` needs the size")
    expect_syntax_error("arrays: unclosed literal", "int[] g = [1, 2;", "")
    # `.length` parses as a field access; the semantic check refuses it.
    expect_valid("arrays: .length parses", "int[] g = []; int n = g.length;")
    expect_syntax_error("arrays: void[]", "void[] f() { }", "there are no arrays of `void`")

    # `name.f(...)` is a module call only when `name` is an imported module.
    program, _ = expect_valid("arrays: method call vs module call",
                              "import strings;\nint[] xs = [];\nxs.push(strings.len(\"ab\"));\n"
                              "int n = strings.len(\"a\") + xs.pop();\nfor (char c : ['a']) { break; }")
    if program is not None:
        push = program.statements[2]
        declaration = program.statements[3]
        ok = (isinstance(push, MethodCall) and push.name == "push"
              and isinstance(push.arguments[0], FunctionCall) and push.arguments[0].name == "strings.len"
              and isinstance(declaration.value.left, FunctionCall)
              and isinstance(declaration.value.right, MethodCall))
        if ok:
            passed += 1
            print("PASS: arrays: module calls and methods are told apart")
        else:
            failed += 1
            print("FAIL: arrays: module calls and methods are told apart")
    expect_syntax_error("arrays: colon outside for", "int x = 1:", "")
    expect_syntax_error("arrays: element on its own", "int[] g = [1];\ng[0];", "on its own is not a statement")


def test_classes():
    source = """
class Point {
    int x;
    int y = 2;
    Point next;
    Point(int x, int y) { this.x = x; this.y = y; }
    int sum() { return x + y; }
    void move(int dx) { this.x += dx; x++; this.y--; }
    Point self() { return this; }
}
Point p = new Point(1, 2);
Point[] ps = [p, new Point(3, 4), null];
Point[] empty = new Point[3];
p.x = 5;
p.next.y += 1;
p.move(2);
new Point(0, 0).move(1);
println(p.sum() + ps[0].x);
for (Point q : ps) { println(q); }
"""
    program, _ = expect_valid("classes: fields, constructor, methods, new, this", source)
    if program is not None:
        global passed, failed
        cls = program.statements[0]
        try:
            assert isinstance(cls, ClassDef) and cls.name == "Point"
            assert [f.name for f in cls.fields] == ["x", "y", "next"]
            assert cls.fields[2].type == "Point"
            assert cls.constructor.name == "Point.new" and cls.constructor.is_constructor
            assert [m.name for m in cls.methods] == ["Point.sum", "Point.move", "Point.self"]
            assert [m.member_name for m in cls.methods] == ["sum", "move", "self"]
            new = program.statements[1].value
            assert isinstance(new, NewObject) and new.class_name == "Point" and len(new.arguments) == 2
            empty = program.statements[3].value
            assert isinstance(empty, NewArray)
            assert isinstance(program.statements[4], FieldAssignment)
            assert isinstance(program.statements[5].target.object, FieldAccess)
            passed += 1
            print("PASS: classes: AST shape")
        except (AssertionError, AttributeError) as error:
            failed += 1
            print(f"FAIL: classes: AST shape -> {error!r}")
    expect_valid("classes: empty class", "class E {}\nE e = new E();")
    expect_valid("classes: module class type", "import shapes;\nshapes.Circle c = new shapes.Circle(1.0);\nshapes.Circle[] cs = [];")
    expect_valid("classes: self reference and null", "class N { N next; }\nN a = null;\nprintln(a == null);")
    expect_syntax_error("classes: extends", "class A {}\nclass B extends A {}", "cannot extend other classes")
    expect_syntax_error("classes: nested class", "void f() {\n    class A {}\n}", "only be declared at the top level")
    expect_syntax_error("classes: method without return type", "class A {\n    foo() {}\n}", "needs a return type")
    expect_syntax_error("classes: two constructors", "class A {\n    A() {}\n    A(int x) {}\n}", "already has a constructor")
    expect_syntax_error("classes: public", "class A {\n    public int x;\n}", "Gexo has no `public`")
    expect_syntax_error("classes: void field", "class A {\n    void x;\n}", "cannot have the type `void`")
    expect_syntax_error("classes: global field", "class A {\n    global int x;\n}", "a field cannot be `global`")
    expect_syntax_error("classes: struct", "struct P { int x; }", "Gexo has no `struct`")
    expect_syntax_error("classes: interface", "interface P { }", "Gexo has no `interface` yet")



def test_c_imports():
    """`import c.NAME;` and `extern` declarations (compiler/c_extern.py)."""
    global passed, failed
    program, _ = expect_valid("c: extern forms", (
        'extern "m" double cos(double x);\n'
        'extern "c" {\n    unsigned long strlen(const char *s);\n    void *malloc(size_t n);\n'
        '    int rand(void);\n    char *getenv(const char*);\n}\n'
        'extern "sqlite3" int sqlite3_open(const char *f, sqlite3 **db);\n'))
    if program is not None:
        try:
            externs = [s.extern for s in program.statements]
            assert [e["symbol"] for e in externs] == ["cos", "strlen", "malloc", "rand", "getenv", "sqlite3_open"]
            assert externs[0]["params"] == ["f64"] and externs[0]["result"] == "f64"
            assert externs[1]["params"] == ["str"] and externs[1]["result"] == "ulong"
            assert externs[2]["result"] == "ptr" and externs[3]["params"] == []
            assert externs[4]["result"] == "str" and externs[5]["params"] == ["str", "ptr"]
            assert program.statements[0].parameters == [{"name": "x", "type": "FLOAT_TYPE"}]
            assert program.statements[5].parameters[1] == {"name": "db", "type": "C_PTR_TYPE"}
            passed += 1
            print("PASS: c: extern AST")
        except (AssertionError, AttributeError, KeyError) as error:
            failed += 1
            print(f"FAIL: c: extern AST -> {error!r}")
    program, _ = expect_valid("c: import c.NAME adds the alias c", "import c.m;\nc.ptr p = null;")
    if program is not None:
        try:
            assert program.statements[0].module == "c.m"
            passed += 1
            print("PASS: c: import module name")
        except AssertionError as error:
            failed += 1
            print(f"FAIL: c: import module name -> {error!r}")
    expect_valid("c: extern is still a name", "int extern = 1;\nprintln(extern);")
    expect_syntax_error("c: variadic", 'extern "c" int printf(const char *f, ...);', "variadic C functions")
    expect_syntax_error("c: long double", 'extern "m" long double cosl(long double x);', "unsupported C type")
    expect_syntax_error("c: struct by value", 'extern "c" struct tm mktime2(struct tm t);', "unsupported C type")
    expect_syntax_error("c: void parameter", 'extern "c" int f(void x);', "a C parameter cannot be `void`")
    expect_syntax_error("c: too many parameters",
                        'extern "c" int f(int a, int b, int c, int d, int e, int f, int g, int h, int i);',
                        "at most 8")
    expect_syntax_error("c: bad library name", 'extern "lib/x" int f(int a);', "is not a C library name")
    expect_syntax_error("c: missing semicolon", 'extern "m" double cos(double x)\nprintln(1);', "")
    expect_syntax_error("c: function pointer", 'extern "c" void qsort(void *b, size_t n, size_t s, int (*cmp)(const void *, const void *));',
                        "")
    expect_syntax_error("c: unclosed block", 'extern "m" {\n    double cos(double x);\n', "missing `}`")


if __name__ == "__main__":
    test_c_imports()
    test_classes()
    test_arrays()
    test_stress_file()
    test_valid_syntax_and_ast()
    test_break_continue_const_char()
    test_broken_eof_and_syntax()
    test_cli_execution()

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed > 0:
        sys.exit(1)
