import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler.lexer import lex
from compiler.parser import Parser
from compiler.semantic import SemanticAnalyzer, SemanticError

passed = 0
failed = 0


def analyze_source(source):
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    return program, analyzer


def expect_valid(name, source):
    global passed, failed
    try:
        program, analyzer = analyze_source(source)
        passed += 1
        print(f"PASS: {name}")
        return program, analyzer
    except Exception as error:
        failed += 1
        print(f"FAIL: {name} -> unexpected {type(error).__name__}: {error}")
        return None, None


def expect_semantic_error(name, source, expected_message):
    global passed, failed
    try:
        analyze_source(source)
        failed += 1
        print(f"FAIL: {name} -> expected SemanticError containing '{expected_message}', got success")
    except SemanticError as error:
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
            f"FAIL: {name} -> expected SemanticError, "
            f"got raw {type(error).__name__}: {error}"
        )


def test_stress_file():
    global passed, failed
    stress_path = os.path.join(ROOT_DIR, "examples", "stress_test.gx")
    with open(stress_path, "r") as f:
        source = f.read()

    program, analyzer = expect_valid("full stress_test.gx semantic analysis", source)
    if program is not None:
        if analyzer.scopes:
            failed += 1
            print("FAIL: scopes were not emptied after analysis")
        else:
            passed += 1
            print("PASS: scopes emptied after functions")

        expected_globals = {
            "global_counter",
            "max_limit",
            "pi_approx",
            "app_name",
            "running",
            "uninitialized_top",
            "shared_bonus",
            "final_check",
            "ok",
            "score",
        }
        if expected_globals.issubset(set(analyzer.global_variables.keys())):
            passed += 1
            print("PASS: global_variables contains all globals and top-level vars")
        else:
            failed += 1
            print(f"FAIL: missing globals, got {analyzer.global_variables}")

        leaked = {"local_val", "n", "valid", "total", "offset", "sum", "j", "steps", "limit", "seed"}
        overlap = leaked.intersection(set(analyzer.global_variables.keys()))
        if not overlap:
            passed += 1
            print("PASS: local variables and parameters stayed isolated from global_variables")
        else:
            failed += 1
            print(f"FAIL: local variables leaked to global_variables: {overlap}")


def test_valid_semantics():
    expect_valid("import gexo.zen between statements", "int x = 1;\nimport gexo.zen;\nprintln(x);\n")
    expect_valid(
        "local variables and parameters reused across functions",
        """
        int first(int x) {
            int y = x + 1;
            return y;
        }
        int second(int x) {
            int y = x * 2;
            return y;
        }
        println(first(3) + second(4));
        """,
    )

    expect_valid(
        "global declared in function and used outside",
        """
        void init() {
            global int count = 10;
            return;
        }
        init();
        count += 5;
        println(count);
        """,
    )

    expect_valid(
        "top-level shadowed locally with a different type",
        """
        int value = 100;
        int read_global() {
            return value + 1;
        }
        string shadow_local() {
            string value = "hello";
            return value;
        }
        println(read_global());
        println(shadow_local());
        """,
    )

    expect_valid(
        "mutual recursion and forward calls",
        """
        bool is_even(int n) {
            if (n == 0) {
                return true;
            } else {
                return is_odd(n - 1);
            }
        }
        bool is_odd(int n) {
            if (n == 0) {
                return false;
            } else {
                return is_even(n - 1);
            }
        }
        println(is_even(4));
        """,
    )

    expect_valid(
        "nested expression arguments in function calls",
        """
        int get_num() {
            return 10;
        }
        int add(int a, int b) {
            return a + b;
        }
        int x = 3;
        int res = add(x + 1, get_num());
        println(res);
        """,
    )

    expect_valid(
        "string concatenation with + and +=",
        """
        string greeting = "Hello, " + "Gexo";
        greeting += "!";
        println(greeting);
        """,
    )

    expect_valid(
        "int and float promotion in math and comparisons",
        """
        float r = 1 + 2.5;
        bool b = 1 < 2.5;
        bool eq = 1 == 1.0;
        println(r);
        println(b && eq);
        """,
    )

    expect_valid(
        "float increment and decrement",
        """
        float f = 1.5;
        f++;
        f--;
        println(f);
        """,
    )

    expect_valid(
        "void and non-void functions called as statements",
        """
        void ping() {
            println("ping");
        }
        int compute(int x) {
            return x * 2;
        }
        ping();
        compute(5);
        """,
    )


def test_broken_scopes_and_functions():
    expect_semantic_error(
        "local variable accessed outside function",
        """
        void f() {
            int secret = 5;
        }
        println(secret);
        """,
        "cannot find variable `secret`",
    )

    expect_semantic_error(
        "parameter accessed outside function",
        """
        int f(int param) {
            return param;
        }
        param = 10;
        """,
        "cannot find variable `param`",
    )

    expect_semantic_error(
        "local variable accessed from another function",
        """
        void first() {
            int x = 1;
        }
        void second() {
            println(x);
        }
        """,
        "cannot find variable `x`",
    )

    expect_semantic_error(
        "duplicate top-level variable",
        """
        int x = 1;
        int x = 2;
        """,
        "variable `x` is already declared",
    )

    expect_semantic_error(
        "duplicate local variable",
        """
        void f() {
            int x = 1;
            int x = 2;
        }
        """,
        "variable `x` is already declared",
    )

    expect_semantic_error(
        "local variable duplicates parameter",
        """
        int f(int x) {
            int x = 5;
            return x;
        }
        """,
        "variable `x` is already declared",
    )

    expect_semantic_error(
        "duplicate parameter names",
        """
        int f(int a, int a) {
            return a;
        }
        """,
        "duplicate parameter `a`",
    )

    expect_semantic_error(
        "duplicate global declared inside function",
        """
        global int g = 1;
        void f() {
            global int g = 2;
        }
        """,
        "variable `g` is already declared",
    )

    expect_semantic_error(
        "nested function disallowed",
        """
        void outer() {
            int inner() {
                return 1;
            }
        }
        """,
        "functions cannot be defined inside other functions",
    )

    expect_semantic_error(
        "undefined variable in expression",
        "int a = missing + 1;",
        "cannot find variable `missing`",
    )

    expect_semantic_error(
        "undefined variable in assignment",
        "missing = 10;",
        "cannot find variable `missing`",
    )

    expect_semantic_error(
        "undefined function call",
        "missing_fn(1, 2);",
        "cannot find function `missing_fn`",
    )

    expect_semantic_error(
        "wrong argument count",
        """
        int add(int a, int b) {
            return a + b;
        }
        println(add(1));
        """,
        "expects 2 arguments, but 1 was given",
    )

    expect_semantic_error(
        "duplicate function definition",
        """
        void f() {}
        void f() {}
        """,
        "function `f` is already defined",
    )

    expect_semantic_error(
        "return outside function",
        "return 1;",
        "`return` outside of a function",
    )

    expect_semantic_error(
        "void function returning value",
        """
        void f() {
            return 1;
        }
        """,
        "returns nothing (void), so `return` cannot give a value",
    )

    expect_semantic_error(
        "non-void function empty return",
        """
        int f() {
            return;
        }
        """,
        "must return an int, but this `return` has no value",
    )

    expect_semantic_error(
        "non-void function missing return path",
        """
        int f(bool cond) {
            if (cond) {
                return 1;
            }
        }
        """,
        "must return a value on all paths",
    )


def test_broken_expressions():
    expect_semantic_error(
        "wrong argument type on expression",
        """
        int add(int a, int b) {
            return a + b;
        }
        int x = 1;
        println(add(x + 1, "hi"));
        """,
        "expects an int for `b`, but got a string",
    )

    expect_semantic_error(
        "wrong argument type from function return",
        """
        bool get_flag() {
            return true;
        }
        int add(int a, int b) {
            return a + b;
        }
        println(add(1, get_flag()));
        """,
        "expects an int for `b`, but got a bool",
    )

    expect_semantic_error(
        "void function used in declaration",
        """
        void v() {}
        int x = v();
        """,
        "`v` returns nothing (void), so it cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in assignment",
        """
        void v() {}
        int x = 1;
        x = v();
        """,
        "`v` returns nothing (void), so it cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in binary op",
        """
        void v() {}
        int x = 1 + v();
        """,
        "`v` returns nothing (void), so it cannot be used as a value",
    )

    expect_semantic_error(
        "void function used as argument",
        """
        void v() {}
        int id(int x) { return x; }
        println(id(v()));
        """,
        "`v` returns nothing (void), so it cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in print",
        """
        void v() {}
        println(v());
        """,
        "`v` returns nothing (void), so it cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in return",
        """
        void v() {}
        int f() {
            return v();
        }
        """,
        "`v` returns nothing (void), so it cannot be used as a value",
    )

    expect_semantic_error("logical not on int", "bool b = !5;", "`!` needs a bool")
    expect_semantic_error("logical not on string", 'bool b = !"hi";', "`!` needs a bool")
    expect_semantic_error("unary minus on string", 'string s = -"hi";', "`-` needs an int or a float")
    expect_semantic_error("unary minus on bool", "bool b = -true;", "`-` needs an int or a float")

    expect_semantic_error("string plus int", 'string s = "hi" + 5;', "cannot add a string and an int")
    expect_semantic_error("string minus string", 'string s = "a" - "b";', "cannot subtract a string from a string")
    expect_semantic_error("bool plus bool", "bool b = true + false;", "cannot add a bool and a bool")
    expect_semantic_error("int percent string", 'int x = 5 % "x";', "cannot use `%` on an int and a string")

    expect_semantic_error("ordering on strings", 'bool b = "a" < "b";', "cannot compare a string and a string with `<`")
    expect_semantic_error("ordering on bools", "bool b = true < false;", "cannot compare a bool and a bool with `<`")
    expect_semantic_error("equality between int and string", 'bool b = 5 == "5";', "cannot compare an int with a string using `==`")
    expect_semantic_error("equality between bool and int", "bool b = true != 1;", "cannot compare a bool with an int using `!=`")
    expect_semantic_error("logical and on ints", "bool b = 1 && 2;", "needs a bool on both sides")
    expect_semantic_error("logical or on bool and int", "bool b = true || 5;", "needs a bool on both sides")


def test_broken_statements():
    expect_semantic_error("declaration string to int", 'int x = "hi";', "`x` is declared as int, but the value is a string")
    expect_semantic_error("declaration float to int", "int x = 3.14;", "`x` is declared as int, but the value is a float")
    expect_semantic_error("declaration int to float", "float f = 5;", "`f` is declared as float, but the value is an int")
    expect_semantic_error("declaration int to bool", "bool b = 1;", "`b` is declared as bool, but the value is an int")

    expect_semantic_error("assignment mismatch", 'int x = 1; x = "hi";', "cannot assign a string to `x`, which is an int")
    expect_semantic_error("compound += float to int", "int x = 1; x += 1.5;", "cannot add a float to `x` with `+=`, because `x` is an int")
    expect_semantic_error("compound += on bool", "bool b = true; b += true;", "`+=` only works on numbers, but `b` is a bool")
    expect_semantic_error("compound -= on string", 'string s = "a"; s -= "b";', "`-=` only works on numbers, but `s` is a string")
    expect_semantic_error("compound *= on string", 'string s = "a"; s *= "b";', "`*=` only works on numbers, but `s` is a string")

    expect_semantic_error("increment on string", 'string s = "a"; s++;', "`++` only works on int and float, but `s` is a string")
    expect_semantic_error("decrement on bool", "bool b = true; b--;", "`--` only works on int and float, but `b` is a bool")

    expect_semantic_error("non-bool if condition", "if (5) {}", "the `if` condition must be a bool, but this is an int")
    expect_semantic_error("non-bool while condition", "while (1) {}", "the `while` condition must be a bool, but this is an int")
    expect_semantic_error("non-bool for condition", "for (int i = 0; i; i++) {}", "the `for` condition must be a bool, but this is an int")

    expect_valid("break and continue in nested loops", """
        for (int i = 0; i < 3; i++) {
            while (true) { if (i == 1) { break; } continue; }
            if (i == 2) { continue; }
            break;
        }
    """)
    expect_valid("break in a loop inside a function", "void f() { while (true) { break; } }")
    expect_semantic_error("break at the top level", "break;", "`break` outside of a loop")
    expect_semantic_error("continue in an if, outside a loop", "if (true) { continue; }", "`continue` outside of a loop")
    expect_semantic_error("break after a loop has ended", "while (false) { } break;", "`break` outside of a loop")
    expect_semantic_error(
        "a loop around a function definition does not count",
        "void f() { break; } while (true) { f(); }",
        "`break` outside of a loop",
    )

    expect_semantic_error(
        "return type mismatch string for int",
        """
        int f() {
            return "hi";
        }
        """,
        "`f` returns an int, but this is a string",
    )

    expect_semantic_error(
        "return type mismatch int for float",
        """
        float f() {
            return 5;
        }
        """,
        "`f` returns a float, but this is an int",
    )


def test_cli_semantic_errors():
    global passed, failed

    broken_cases = [
        ("CLI rejects declaration type mismatch", 'int x = "hi";\n', "error: mismatched types: `x` is declared as int, but the value is a string"),
        ("CLI rejects non-bool if condition", "if (5) {}\n", "error: the `if` condition must be a bool"),
        ("CLI rejects undefined function call", "missing_fn(1);\n", "error: cannot find function `missing_fn`"),
    ]

    for name, code, expected_output in broken_cases:
        with tempfile.NamedTemporaryFile("w", suffix=".gx", delete=False) as tmp:
            tmp.write(code)
            tmp_path = tmp.name

        try:
            res = subprocess.run(
                [sys.executable, "gexo.py", tmp_path],
                cwd=ROOT_DIR,
                capture_output=True,
                text=True,
            )
            if (
                res.returncode == 1
                and expected_output in res.stdout
                and ":1:" in res.stdout
                and "Traceback" not in res.stderr
            ):
                passed += 1
                print(f"PASS: {name}")
            else:
                failed += 1
                print(
                    f"FAIL: {name} -> rc={res.returncode}, "
                    f"stdout={res.stdout!r}, stderr={res.stderr!r}"
                )
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    hello_path = os.path.join(ROOT_DIR, "examples", "hello.gx")
    res = subprocess.run(
        [sys.executable, "gexo.py", hello_path],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    if (
        res.returncode == 0
        and "Semantic check passed" in res.stdout
        and "Traceback" not in res.stderr
    ):
        passed += 1
        print("PASS: CLI passes the semantic check on examples/hello.gx")
    else:
        failed += 1
        print(
            f"FAIL: CLI on hello.gx -> rc={res.returncode}, "
            f"stdout={res.stdout!r}, stderr={res.stderr!r}"
        )


if __name__ == "__main__":
    test_stress_file()
    test_valid_semantics()
    test_broken_scopes_and_functions()
    test_broken_expressions()
    test_broken_statements()
    test_cli_semantic_errors()

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed > 0:
        sys.exit(1)
