import json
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
from gexo import bytecode_document, find_gvm

GVM_PATH = find_gvm()
if GVM_PATH is None:
    sys.exit("The Rust GVM is not built. Run: cargo build --release --manifest-path gvm/Cargo.toml")


class GVMError(Exception):
    pass


passed = 0
failed = 0


def run_source(source):
    # Compile in Python, run on the Rust GVM.
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    gen = CodeGenerator()
    bytecode = gen.generate(program)
    res = subprocess.run(
        [GVM_PATH, "-"], input=json.dumps(bytecode_document(bytecode)),
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        marker = "Runtime error: "
        raise GVMError(res.stdout[res.stdout.rfind(marker) + len(marker):].strip())
    return res.stdout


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

# Full hello.gx
HELLO_EXPECTED = """\
> Welcome to Gexo 0.1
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
    path = os.path.join(ROOT_DIR, "examples", "hello.gx")
    with open(path) as f:
        source = f.read()
    out = run_source(source)
    assert out == HELLO_EXPECTED, f"hello.gx output mismatch:\n--- got ---\n{out}\n--- expected ---\n{HELLO_EXPECTED}"


check("full hello.gx output", test_hello_full)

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
    path = os.path.join(ROOT_DIR, "examples", "stress_test.gx")
    with open(path) as f:
        source = f.read()
    out = run_source(source)
    assert out == "App: Gexo\n\nlarge\nFailed check\n", f"got {out!r}"


check("full stress_test.gx output", test_stress_full)


# Rust GVM: number printing and limits
expect_output("float always has a decimal point", "println(6.0 / 2.0);", "3.0\n")
expect_output("shortest float digits", "println(0.1 + 0.2);", "0.30000000000000004\n")
expect_output("big float uses exponent", "println(10000000000.0 * 10000000.0);", "1e+17\n")
expect_output("negative int division truncates", "println(-7 / 2); println(-7 % 2);", "-3\n-1\n")
expect_runtime_error("int division by zero", "int z = 0; println(1 / z);", "Division by zero")
expect_runtime_error("int overflow", "int x = 9223372036854775807; println(x + 1);", "Integer overflow")
expect_runtime_error("too deep recursion", "int f(int n) { return f(n + 1); } println(f(0));", "Maximum call depth exceeded")


# CLI
def test_cli_run_hello():
    res = subprocess.run(
        [sys.executable, "gexo.py", "run", "examples/hello.gx"],
        cwd=ROOT_DIR, capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert res.stdout == HELLO_EXPECTED, f"got:\n{res.stdout!r}"


def test_cli_check_hello():
    res = subprocess.run(
        [sys.executable, "gexo.py", "check", "examples/hello.gx"],
        cwd=ROOT_DIR, capture_output=True, text=True,
    )
    assert res.returncode == 0
    assert "Semantic check passed" in res.stdout


def test_cli_runtime_error():
    bad = os.path.join(ROOT_DIR, "_tmp_bad.gx")
    with open(bad, "w") as f:
        f.write("int x = 1 / 0;\n")
    try:
        res = subprocess.run(
            [sys.executable, "gexo.py", "run", bad],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 1
        assert "Runtime error: Division by zero" in res.stdout
        assert "Traceback" not in res.stderr
    finally:
        os.remove(bad)


def test_cli_build_and_run_gxb():
    with tempfile.TemporaryDirectory() as folder:
        gx = os.path.join(folder, "hello.gx")
        with open(os.path.join(ROOT_DIR, "examples", "hello.gx")) as f:
            source = f.read()
        with open(gx, "w") as f:
            f.write(source)
        res = subprocess.run(
            [sys.executable, "gexo.py", "build", gx],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 0, res.stdout
        gxb = os.path.join(folder, "hello.gxb")
        assert os.path.exists(gxb)
        res = subprocess.run(
            [sys.executable, "gexo.py", "run", gxb],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 0, res.stdout
        assert res.stdout == HELLO_EXPECTED, f"got {res.stdout!r}"


def test_cli_run_invalid_gxb():
    with tempfile.TemporaryDirectory() as folder:
        bad = os.path.join(folder, "bad.gxb")
        with open(bad, "w") as f:
            f.write("not bytecode")
        res = subprocess.run(
            [sys.executable, "gexo.py", "run", bad],
            cwd=ROOT_DIR, capture_output=True, text=True,
        )
        assert res.returncode == 1
        assert "is not a valid .gxb file" in res.stdout
        assert "Traceback" not in res.stderr


check("CLI run hello.gx", test_cli_run_hello)
check("CLI check hello.gx", test_cli_check_hello)
check("CLI runtime error clean", test_cli_runtime_error)
check("CLI build then run hello.gxb", test_cli_build_and_run_gxb)
check("CLI rejects invalid .gxb", test_cli_run_invalid_gxb)

print(f"\nResults: {passed} passed, {failed} failed")
if failed:
    sys.exit(1)
