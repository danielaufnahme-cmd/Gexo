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
    stress_path = os.path.join(ROOT_DIR, "examples", "stress_test.gnx")
    with open(stress_path, "r") as f:
        source = f.read()

    program, analyzer = expect_valid("full stress_test.gnx semantic analysis", source)
    if program is not None:
        if analyzer.local_variables is not None:
            failed += 1
            print("FAIL: local_variables was not reset to None after analysis")
        else:
            passed += 1
            print("PASS: local_variables reset to None after functions")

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
        string greeting = "Hello, " + "Geonex";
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
        "Variable 'secret' does not exist",
    )

    expect_semantic_error(
        "parameter accessed outside function",
        """
        int f(int param) {
            return param;
        }
        param = 10;
        """,
        "Variable 'param' does not exist",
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
        "Variable 'x' does not exist",
    )

    expect_semantic_error(
        "duplicate top-level variable",
        """
        int x = 1;
        int x = 2;
        """,
        "Variable 'x' is already declared",
    )

    expect_semantic_error(
        "duplicate local variable",
        """
        void f() {
            int x = 1;
            int x = 2;
        }
        """,
        "Variable 'x' is already declared",
    )

    expect_semantic_error(
        "local variable duplicates parameter",
        """
        int f(int x) {
            int x = 5;
            return x;
        }
        """,
        "Variable 'x' is already declared",
    )

    expect_semantic_error(
        "duplicate parameter names",
        """
        int f(int a, int a) {
            return a;
        }
        """,
        "Duplicate parameter 'a'",
    )

    expect_semantic_error(
        "duplicate global declared inside function",
        """
        global int g = 1;
        void f() {
            global int g = 2;
        }
        """,
        "Variable 'g' is already declared",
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
        "Nested functions are not allowed",
    )

    expect_semantic_error(
        "undefined variable in expression",
        "int a = missing + 1;",
        "Variable 'missing' does not exist",
    )

    expect_semantic_error(
        "undefined variable in assignment",
        "missing = 10;",
        "Variable 'missing' does not exist",
    )

    expect_semantic_error(
        "undefined function call",
        "missing_fn(1, 2);",
        "Function 'missing_fn' is not defined",
    )

    expect_semantic_error(
        "wrong argument count",
        """
        int add(int a, int b) {
            return a + b;
        }
        println(add(1));
        """,
        "expects 2 argument(s), but got 1",
    )

    expect_semantic_error(
        "duplicate function definition",
        """
        void f() {}
        void f() {}
        """,
        "Function 'f' is already defined",
    )

    expect_semantic_error(
        "return outside function",
        "return 1;",
        "'return' outside of a function",
    )

    expect_semantic_error(
        "void function returning value",
        """
        void f() {
            return 1;
        }
        """,
        "A void function cannot return a value",
    )

    expect_semantic_error(
        "non-void function empty return",
        """
        int f() {
            return;
        }
        """,
        "A non-void function must return a value",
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
        "expects INT_TYPE, but got STRING_TYPE",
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
        "expects INT_TYPE, but got BOOL_TYPE",
    )

    expect_semantic_error(
        "void function used in declaration",
        """
        void v() {}
        int x = v();
        """,
        "Void function 'v' cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in assignment",
        """
        void v() {}
        int x = 1;
        x = v();
        """,
        "Void function 'v' cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in binary op",
        """
        void v() {}
        int x = 1 + v();
        """,
        "Void function 'v' cannot be used as a value",
    )

    expect_semantic_error(
        "void function used as argument",
        """
        void v() {}
        int id(int x) { return x; }
        println(id(v()));
        """,
        "Void function 'v' cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in print",
        """
        void v() {}
        println(v());
        """,
        "Void function 'v' cannot be used as a value",
    )

    expect_semantic_error(
        "void function used in return",
        """
        void v() {}
        int f() {
            return v();
        }
        """,
        "Void function 'v' cannot be used as a value",
    )

    expect_semantic_error("logical not on int", "bool b = !5;", "Operator '!' requires BOOL_TYPE")
    expect_semantic_error("logical not on string", 'bool b = !"hi";', "Operator '!' requires BOOL_TYPE")
    expect_semantic_error("unary minus on string", 'string s = -"hi";', "Operator '-' requires INT_TYPE or FLOAT_TYPE")
    expect_semantic_error("unary minus on bool", "bool b = -true;", "Operator '-' requires INT_TYPE or FLOAT_TYPE")

    expect_semantic_error("string plus int", 'string s = "hi" + 5;', "cannot be applied to STRING_TYPE and INT_TYPE")
    expect_semantic_error("string minus string", 'string s = "a" - "b";', "cannot be applied to STRING_TYPE and STRING_TYPE")
    expect_semantic_error("bool plus bool", "bool b = true + false;", "cannot be applied to BOOL_TYPE and BOOL_TYPE")
    expect_semantic_error("int percent string", 'int x = 5 % "x";', "cannot be applied to INT_TYPE and STRING_TYPE")

    expect_semantic_error("ordering on strings", 'bool b = "a" < "b";', "requires numeric types")
    expect_semantic_error("ordering on bools", "bool b = true < false;", "requires numeric types")
    expect_semantic_error("equality between int and string", 'bool b = 5 == "5";', "cannot compare INT_TYPE and STRING_TYPE")
    expect_semantic_error("equality between bool and int", "bool b = true != 1;", "cannot compare BOOL_TYPE and INT_TYPE")
    expect_semantic_error("logical and on ints", "bool b = 1 && 2;", "requires BOOL_TYPE on both sides")
    expect_semantic_error("logical or on bool and int", "bool b = true || 5;", "requires BOOL_TYPE on both sides")


def test_broken_statements():
    expect_semantic_error("declaration string to int", 'int x = "hi";', "Cannot assign STRING_TYPE to variable 'x' of type INT_TYPE")
    expect_semantic_error("declaration float to int", "int x = 3.14;", "Cannot assign FLOAT_TYPE to variable 'x' of type INT_TYPE")
    expect_semantic_error("declaration int to float", "float f = 5;", "Cannot assign INT_TYPE to variable 'f' of type FLOAT_TYPE")
    expect_semantic_error("declaration int to bool", "bool b = 1;", "Cannot assign INT_TYPE to variable 'b' of type BOOL_TYPE")

    expect_semantic_error("assignment mismatch", 'int x = 1; x = "hi";', "Cannot assign STRING_TYPE to variable 'x' of type INT_TYPE")
    expect_semantic_error("compound += float to int", "int x = 1; x += 1.5;", "Operator 'PLUS_EQUALS' cannot assign FLOAT_TYPE to 'x' of type INT_TYPE")
    expect_semantic_error("compound += on bool", "bool b = true; b += true;", "Operator 'PLUS_EQUALS' cannot assign BOOL_TYPE to 'b' of type BOOL_TYPE")
    expect_semantic_error("compound -= on string", 'string s = "a"; s -= "b";', "Operator 'MINUS_EQUALS' cannot assign STRING_TYPE to 's' of type STRING_TYPE")
    expect_semantic_error("compound *= on string", 'string s = "a"; s *= "b";', "Operator 'STAR_EQUALS' cannot assign STRING_TYPE to 's' of type STRING_TYPE")

    expect_semantic_error("increment on string", 'string s = "a"; s++;', "requires INT_TYPE or FLOAT_TYPE, but 's' is STRING_TYPE")
    expect_semantic_error("decrement on bool", "bool b = true; b--;", "requires INT_TYPE or FLOAT_TYPE, but 'b' is BOOL_TYPE")

    expect_semantic_error("non-bool if condition", "if (5) {}", "'if' condition must be BOOL_TYPE, but got INT_TYPE")
    expect_semantic_error("non-bool while condition", "while (1) {}", "'while' condition must be BOOL_TYPE, but got INT_TYPE")
    expect_semantic_error("non-bool for condition", "for (int i = 0; i; i++) {}", "'for' condition must be BOOL_TYPE, but got INT_TYPE")

    expect_semantic_error(
        "return type mismatch string for int",
        """
        int f() {
            return "hi";
        }
        """,
        "Return type mismatch: expected INT_TYPE, but got STRING_TYPE",
    )

    expect_semantic_error(
        "return type mismatch int for float",
        """
        float f() {
            return 5;
        }
        """,
        "Return type mismatch: expected FLOAT_TYPE, but got INT_TYPE",
    )


def test_cli_semantic_errors():
    global passed, failed

    broken_cases = [
        ("CLI rejects declaration type mismatch", 'int x = "hi";\n', "Semantic error: Cannot assign STRING_TYPE"),
        ("CLI rejects non-bool if condition", "if (5) {}\n", "Semantic error: 'if' condition must be BOOL_TYPE"),
        ("CLI rejects undefined function call", "missing_fn(1);\n", "Semantic error: Function 'missing_fn' is not defined"),
    ]

    for name, code, expected_output in broken_cases:
        with tempfile.NamedTemporaryFile("w", suffix=".gnx", delete=False) as tmp:
            tmp.write(code)
            tmp_path = tmp.name

        try:
            res = subprocess.run(
                [sys.executable, "geo.py", tmp_path],
                cwd=ROOT_DIR,
                capture_output=True,
                text=True,
            )
            if (
                res.returncode == 1
                and expected_output in res.stdout
                and "at line" in res.stdout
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

    hello_path = os.path.join(ROOT_DIR, "examples", "hello.gnx")
    res = subprocess.run(
        [sys.executable, "geo.py", hello_path],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    if (
        res.returncode == 1
        and "Semantic error: Variable 'x' does not exist at line 1, column 9" in res.stdout
        and "Traceback" not in res.stderr
    ):
        passed += 1
        print("PASS: CLI reports Semantic error on examples/hello.gnx")
    else:
        failed += 1
        print(
            f"FAIL: CLI on hello.gnx -> rc={res.returncode}, "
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
