import os
import tempfile
import subprocess
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler.lexer import lex
from compiler.parser import Parser
from compiler.semantic import SemanticAnalyzer
from compiler.codegen import CodeGenerator
from gvm.gvm import GVM, GVMError

passed = 0
failed = 0


def run_source(source):
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    gen = CodeGenerator()
    bytecode = gen.generate(program)
    vm = GVM(bytecode)
    vm.run()
    return "".join(vm.output)


def check(name, fn):
    global passed, failed
    try:
        fn()
        passed += 1
        print(f"PASS: {name}")
    except Exception as e:
        failed += 1
        print(f"FAIL: {name} -> {type(e).__name__}: {e}")


def expect_output(name, source, expected):
    def fn():
        out = run_source(source)
        assert out == expected, f"expected {expected!r}, got {out!r}"
    check(name, fn)


def expect_runtime_error(name, source, msg):
    def fn():
        try:
            run_source(source)
            raise AssertionError("expected GVMError")
        except GVMError as e:
            assert msg in str(e), f"expected {msg!r} in {str(e)!r}"
    check(name, fn)


# Basic
expect_output("println(2 + 3)", "println(2 + 3);", "5\n")
expect_output("int division", "println(7 / 2);", "3\n")
expect_output("float division", "println(7.0 / 2.0);", "3.5\n")
expect_output("bool true", "println(true);", "true\n")
expect_output("bool false", "println(false);", "false\n")
expect_output("string concat", 'println("a" + "b");', "ab\n")
expect_output("print no newline", 'print("hi"); print("!");', "hi!")
expect_output("println empty", "println();", "\n")
expect_output("unary minus", "println(-5);", "-5\n")
expect_output("mod", "println(7 % 2);", "1\n")

# Control flow
expect_output(
    "if else",
    """
    int x = 2;
    if (x > 0) { println("pos"); } else { println("no"); }
    """,
    "pos\n",
)
expect_output(
    "while loop",
    """
    int i = 0;
    while (i < 3) { println(i); i++; }
    """,
    "0\n1\n2\n",
)
expect_output(
    "for loop",
    """
    for (int i = 0; i < 3; i++) { println(i); }
    """,
    "0\n1\n2\n",
)

# Functions / recursion
expect_output(
    "factorial",
    """
    int factorial(int n) {
        if (n <= 1) { return 1; } else { return n * factorial(n - 1); }
    }
    println(factorial(5));
    """,
    "120\n",
)
expect_output(
    "fibonacci",
    """
    int fibonacci(int n) {
        if (n < 2) { return n; }
        return fibonacci(n - 1) + fibonacci(n - 2);
    }
    println(fibonacci(10));
    """,
    "55\n",
)

# Globals
expect_output(
    "global changed in function",
    """
    global int total = 0;
    void bump() { total++; }
    bump();
    bump();
    println(total);
    """,
    "2\n",
)

# Short-circuit
expect_output(
    "&& short-circuit",
    """
    bool boom() { println("boom"); return true; }
    bool a = false && boom();
    println(a);
    """,
    "false\n",
)
expect_output(
    "|| short-circuit",
    """
    bool boom() { println("boom"); return true; }
    bool a = true || boom();
    println(a);
    """,
    "true\n",
)

# Division by zero
expect_runtime_error("division by zero", "int x = 1 / 0;", "Division by zero")
expect_runtime_error("mod by zero", "int x = 1 % 0;", "Division by zero")

# Full hello.gnx
HELLO_EXPECTED = """\
> Welcome to Geonex 0.1
--------------------
sum: 7
value: 40
--------------------
factorial(4): 24
fibonacci(10): 55
gcd(48, 18): 6
sum of squares: 55
average: 28.333333333333332
medium
high
8
10.5
--------------------
Done
"""


def test_hello_full():
    path = os.path.join(ROOT_DIR, "examples", "hello.gnx")
    with open(path) as f:
        source = f.read()
    out = run_source(source)
    assert out == HELLO_EXPECTED, f"hello.gnx output mismatch:\n--- got ---\n{out}\n--- expected ---\n{HELLO_EXPECTED}"


check("full hello.gnx output", test_hello_full)

expect_output(
    "a function named main does not clash with top-level code",
    "int main() { return 7; } println(main());",
    "7\n",
)

expect_output(
    "global declared in a function exists before the function runs",
    "void setup() { global int bonus = 5; } println(bonus); setup(); println(bonus);",
    "0\n5\n",
)


def test_stress_full():
    path = os.path.join(ROOT_DIR, "examples", "stress_test.gnx")
    with open(path) as f:
        source = f.read()
    out = run_source(source)
    assert out == "App: Geonex\n\nlarge\nFailed check\n", f"got {out!r}"


check("full stress_test.gnx output", test_stress_full)


# CLI
def test_cli_run_hello():
    res = subprocess.run(
        [sys.executable, "geo.py", "run", "examples/hello.gnx"],
        cwd=ROOT_DIR, capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert res.stdout == HELLO_EXPECTED, f"got:\n{res.stdout!r}"


def test_cli_check_hello():
    res = subprocess.run(
        [sys.executable, "geo.py", "check", "examples/hello.gnx"],
        cwd=ROOT_DIR, capture_output=True, text=True,
    )
    assert res.returncode == 0
    assert "Semantic check passed" in res.stdout


def test_cli_runtime_error():
    bad = os.path.join(ROOT_DIR, "_tmp_bad.gnx")
    with open(bad, "w") as f:
        f.write("int x = 1 / 0;\n")
    try:
        res = subprocess.run(
            [sys.executable, "geo.py", "run", bad],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 1
        assert "Runtime error: Division by zero" in res.stdout
        assert "Traceback" not in res.stderr
    finally:
        os.remove(bad)


def test_cli_build_and_run_gnxb():
    with tempfile.TemporaryDirectory() as folder:
        gnx = os.path.join(folder, "hello.gnx")
        with open(os.path.join(ROOT_DIR, "examples", "hello.gnx")) as f:
            source = f.read()
        with open(gnx, "w") as f:
            f.write(source)
        res = subprocess.run(
            [sys.executable, "geo.py", "build", gnx],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 0, res.stdout
        gnxb = os.path.join(folder, "hello.gnxb")
        assert os.path.exists(gnxb)
        res = subprocess.run(
            [sys.executable, "geo.py", "run", gnxb],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 0, res.stdout
        assert res.stdout == HELLO_EXPECTED, f"got {res.stdout!r}"


def test_cli_run_invalid_gnxb():
    with tempfile.TemporaryDirectory() as folder:
        bad = os.path.join(folder, "bad.gnxb")
        with open(bad, "w") as f:
            f.write("not bytecode")
        res = subprocess.run(
            [sys.executable, "geo.py", "run", bad],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 1
        assert "is not a valid .gnxb file" in res.stdout
        assert "Traceback" not in res.stderr


check("CLI run hello.gnx", test_cli_run_hello)
check("CLI check hello.gnx", test_cli_check_hello)
check("CLI runtime error clean", test_cli_runtime_error)
check("CLI build then run hello.gnxb", test_cli_build_and_run_gnxb)
check("CLI rejects invalid .gnxb", test_cli_run_invalid_gnxb)

print(f"\nResults: {passed} passed, {failed} failed")
if failed:
    sys.exit(1)
