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


def compile_program(source):
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    gen = CodeGenerator()
    return gen.generate(program)


def run_source(source):
    # Compile in Python, run on the Rust GVM.
    bytecode = compile_program(source)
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
# Arrays
expect_output("array literal prints", "int[] xs = [1, 2, 3];\nprintln(xs);", "[1, 2, 3]\n")
expect_output("arrays of every element type",
              'float[] f = [0.5];\nbool[] b = [true, false];\nstring[] s = ["a b", ""];\nint[][] n = [[1], []];\n'
              'println(f); println(b); println(s); println(n);',
              '[0.5]\n[true, false]\n["a b", ""]\n[[1], []]\n')
expect_output("new arrays hold zero values",
              "int[] a = new int[2];\nfloat[] b = new float[1];\nstring[] c = new string[1];\nbool[][] d = new bool[2][];\n"
              "println(a); println(b); println(c); println(d);",
              '[0, 0]\n[0.0]\n[""]\n[[], []]\n')
expect_output("index, compound assignment, ++, push, pop, len",
              "int[] xs = [5];\nxs[0] += 2;\nxs[0]++;\nxs.push(xs[0] * 2);\nprintln(len(xs));\nprintln(xs.pop());\nprintln(xs);",
              "2\n16\n[8]\n")
expect_output("arrays are shared by assignment, parameters and results",
              "int[] a = [1];\nint[] b = a;\nvoid set(int[] t) { t[0] = 3; }\nint[] same(int[] t) { return t; }\n"
              "set(b);\nprintln(a);\nprintln(same(a) == b);\nprintln(a == [3]);",
              "[3]\ntrue\nfalse\n")
expect_output("for-each over an array", "int s = 0;\nfor (int x : [1, 2, 3]) { s += x; }\nprintln(s);", "6\n")
expect_output("a variable without a value is an empty array", "int[] xs;\nprintln(len(xs));\nglobal string[] g;\nprintln(g);",
              "0\n[]\n")
expect_runtime_error("index out of bounds", "int[] xs = [1];\nprintln(xs[1]);", "index 1 is out of bounds for length 1")
expect_runtime_error("negative index", "int[] xs = [1];\nprintln(xs[-1]);", "index -1 is out of bounds for length 1")
expect_runtime_error("pop on an empty array", "int[] xs = [];\nxs.pop();", "pop() on an empty array")
expect_runtime_error("negative size", "int n = -1;\nint[] xs = new int[n];", "negative array size -1")
expect_runtime_error("too big", "int n = 1000000000;\nint[] xs = new int[n];", "array size 1000000000 is too big")

expect_runtime_error("division by zero", "int x = 1 / 0;", "division by zero")
expect_runtime_error("mod by zero", "int x = 1 % 0;", "division by zero")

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


def test_classes_programs():
    expect_output("classes: constructor, fields, methods", """
class Point {
    int x;
    int y;
    Point(int x, int y) { this.x = x; this.y = y; }
    int sum() { return x + y; }
    void move(int dx) { this.x += dx; }
}
Point p = new Point(1, 2);
println(p.sum());
p.x = 5;
p.move(2);
println(p);
Point[] ps = [p, new Point(3, 4)];
println(ps);
println(ps[0] == p);
println(new Point(7, 2) == new Point(7, 2));
""", "3\nPoint{x: 7, y: 2}\n[Point{x: 7, y: 2}, Point{x: 3, y: 4}]\ntrue\nfalse\n")
    expect_output("classes: default values and initializers", """
class D { int i; float f; bool b; string s; char c = 'z'; int[] xs; D next; int n = 4; }
println(new D());
""", "D{i: 0, f: 0.0, b: false, s: \"\", c: 'z', xs: [], next: null, n: 4}\n")
    expect_output("classes: recursion through a list", """
class L { int v; L rest; L(int v, L rest) { this.v = v; this.rest = rest; }
    int sum() { if (rest == null) { return v; } return v + rest.sum(); } }
L l = null;
for (int i = 1; i <= 100; i++) { l = new L(i, l); }
println(l.sum());
""", "5050\n")
    expect_runtime_error("classes: field of null", "class A { int x; }\nA a = null;\nprintln(a.x);", "null object")
    expect_runtime_error("classes: method on null", "class A { void f() { } }\nA[] xs = new A[2];\nxs[1].f();",
                         "null object")
    expect_runtime_error("classes: set a field of null", "class A { int x; }\nA a = null;\na.x = 1;", "null object")


def test_hello_full():
    path = os.path.join(ROOT_DIR, "examples", "hello.gx")
    with open(path) as f:
        source = f.read()
    out = run_source(source)
    assert out == HELLO_EXPECTED, f"hello.gx output mismatch:\n--- got ---\n{out}\n--- expected ---\n{HELLO_EXPECTED}"


check("full hello.gx output", test_hello_full)
test_classes_programs()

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
expect_runtime_error("int division by zero", "int z = 0; println(1 / z);", "division by zero")
expect_runtime_error("int overflow", "int x = 9223372036854775807; println(x + 1);", "integer overflow")
expect_runtime_error("too deep recursion", "int f(int n) { return f(n + 1); } println(f(0));", "maximum call depth exceeded")


# Register GVM: every instruction family
expect_output("int with constants", "int a = 7; println(a + 2); println(a - 2); println(a * 3); println(a / 2); println(a % 4); println(10 - a);", "9\n5\n21\n3\n3\n3\n")
expect_output("int with registers", "int a = -7; int b = 2; println(a + b); println(a - b); println(a * b); println(a / b); println(a % b);", "-5\n-9\n-14\n-3\n-1\n")
expect_output("float with constants", "float x = 3.0; println(x + 0.5); println(x - 0.5); println(x * 0.5); println(x / 0.5); println(1.5 - x); println(1.5 / x);", "3.5\n2.5\n1.5\n6.0\n-1.5\n0.5\n")
expect_output("float with registers", "float x = 3.0; float y = -2.0; println(x + y); println(x - y); println(x * y); println(x / y); println(x % y); println(-x);", "1.0\n5.0\n-6.0\n-1.5\n-1.0\n-3.0\n")
expect_output("int mixed into float", "int i = 3; float f = 0.25; println(i * f); println(f + i); println(i < f); println(i == 3.0);", "0.75\n3.25\nfalse\ntrue\n")
expect_output("compare int", "int a = 1; int b = 2; println(a < b); println(a > b); println(a <= 1); println(b >= 3); println(a == 1); println(a != b);", "true\nfalse\ntrue\nfalse\ntrue\ntrue\n")
expect_output("compare string and bool", 'string s = "x"; bool t = true; println(s == "x"); println(s != "x"); println(t == false);', "true\nfalse\nfalse\n")
expect_output("string append in place keeps copies apart", 'string a = "x"; string b = a; a += "y"; a += "z"; println(b); println(a); a = a + a; println(a);', "x\nxyz\nxyzxyz\n")
expect_output("string append in a loop", 'string s = ""; for (int i = 0; i < 1000; i++) { s += "ab"; } println(s == "ab" + s); string t = ""; for (int i = 0; i < 3; i++) { t = t + "ab"; } println(t);', "false\nababab\n")
expect_output("and/or in values and conditions", "bool a = true; bool b = false; println(a && b); println(a || b); if (a && !b) { println(1); } while (b || false) { println(2); }", "false\ntrue\n1\n")
expect_output("counting loops up and down", "int n = 3; for (int i = 0; i <= n; i++) { print(i); } for (int i = n; i > 0; i--) { print(i); } for (int i = 5; i >= 4; i--) { print(i); } println();", "012332154\n")
expect_output("loop limit changed in body", "int n = 10; int c = 0; for (int i = 0; i < n; i++) { n--; c++; } println(c);", "5\n")
expect_output("nested calls put arguments in place", "int add(int a, int b) { return a + b; } int sq(int x) { return x * x; } println(add(sq(add(1, 2)), add(sq(2), 1)));", "14\n")
expect_output("function locals start fresh each call", "int f(int n) { int t; t += n; return t; } println(f(2)); println(f(3));", "2\n3\n")
expect_output("deep recursion just under the limit", "int d(int n) { if (n == 0) { return 0; } return 1 + d(n - 1); } println(d(998));", "998\n")
expect_runtime_error("recursion one deeper fails", "int d(int n) { if (n == 0) { return 0; } return 1 + d(n - 1); } println(d(999));", "maximum call depth exceeded")
expect_output("globals from functions", "int g = 1; void inc() { g++; } for (int i = 0; i < 5; i++) { inc(); } println(g);", "6\n")
expect_output("global read before a call that changes it", "int g = 1; int f() { g = 100; return 1; } println(g + f()); println(g);", "2\n100\n")
expect_runtime_error("int sub overflow", "int x = -9223372036854775807; println(x - 2);", "integer overflow")
expect_runtime_error("int mul overflow", "int x = 3037000500; println(x * x);", "integer overflow")
expect_runtime_error("int negate overflow", "int x = -9223372036854775807 - 1; println(-x);", "integer overflow")
expect_runtime_error("int MIN / -1 overflow", "int x = -9223372036854775807 - 1; int m = -1; println(x / m);", "integer overflow")
expect_output("float literal is read exactly", "println(-0.0025078369905956114); println(2 / -797.5);",
              "-0.0025078369905956114\n-0.0025078369905956114\n")
expect_output("void function ending in an if returns", "void f(int x) { if (x > 0) { return; } } f(0); println(1);", "1\n")
expect_output("int MIN % -1 is 0", "int x = -9223372036854775807 - 1; int m = -1; println(x % m);", "0\n")
expect_runtime_error("too big int literal", "int x = 9223372036854775808;", "integer overflow")
expect_runtime_error("counting loop overflow", "for (int i = 9223372036854775806; i <= 9223372036854775807; i++) { }", "integer overflow")
expect_runtime_error("int division by constant zero", "int a = 1; println(a / 0);", "division by zero")
expect_runtime_error("int modulo by zero", "int z = 0; println(1 % z);", "division by zero")
expect_runtime_error("float division by zero", "float z = 0.0; println(1.5 / z);", "division by zero")
expect_runtime_error("constant divided by float zero", "float z = 0.0; println(2.0 / z);", "division by zero")
expect_runtime_error("float modulo by zero", "float z = 0.0; println(1.5 % z);", "division by zero")


# break, continue, const and char
expect_output("break and continue in while", "int i = 0; while (true) { i++; if (i % 2 == 0) { continue; } if (i > 7) { break; } print(i); } println();", "1357\n")
expect_output("continue in for runs the update", "for (int i = 0; i < 10; i += 3) { if (i == 3) { continue; } print(i); } println();", "069\n")
expect_output("break leaves the innermost loop", "for (int a = 0; a < 3; a++) { for (int b = 0; b < 3; b++) { if (b > a) { break; } print(b); } print(\"|\"); } println();", "0|01|012|\n")
expect_output("break in a function's loop", "int find(int n) { int i = 0; while (true) { if (i * i >= n) { break; } i++; } return i; } println(find(50));", "8\n")
expect_output("constants", "const int MAX = 3; global const string S = \"ab\"; int f(int x) { const int K = 2; return x * K + MAX; } println(f(4)); println(S + S);", "11\nabab\n")
expect_output("chars print as characters", "char c = 'G'; println(c); print('\\''); print('\\\\'); print('\\t'); println('é'); println('😀');", "G\n'\\\té\n😀\n")
expect_output("char comparisons", "char a = 'a'; char z = 'z'; println(a < z); println(a <= a); println(z > a); println(a >= z); println(a == 'a'); println(a != 'a');", "true\ntrue\ntrue\nfalse\ntrue\nfalse\n")
expect_output("string and char join", "char c = 'x'; string s = \"<\" + c + \">\"; s = c + s; s += c; s += '!'; println(s);", "x<x>x!\n")
expect_output("char conversions", "char c = 'a'; println(int(c)); println(char(int(c) + 2)); println(int('😀')); println(char(9731)); char z; println(int(z));", "97\nc\n128512\n☃\n0\n")
expect_output("chars as parameters, returns and globals", "global char last = 'a'; char next(char c) { last = char(int(c) + 1); return last; } next(next('a')); println(last);", "c\n")
expect_runtime_error("char() of a negative number", "int n = -1; println(char(n));", "invalid character code")
expect_runtime_error("char() of a surrogate", "int n = 55296; char c = char(n);", "invalid character code")
expect_runtime_error("char() past the last code point", "println(char(1114112));", "invalid character code")


# Hand-written bytecode (the compiler never makes these)
def run_bytecode(functions, version=None, mode="", python=None):
    document = {"format": "gxb", "version": version, "functions": functions}
    if python is not None:
        document["python"] = python
    if version is None:
        document["version"] = bytecode_document({})["version"]
    res = subprocess.run([GVM_PATH, "-"], input=json.dumps(document), capture_output=True, text=True,
                         env=dict(os.environ, GVM_MODE=mode))
    return res.returncode, res.stdout


def main_only(code, registers=2, locals_=(), globals_=0):
    return {"<main>": {"params": [], "locals": list(locals_), "globals": globals_,
                       "registers": registers, "code": code}}


def expect_bytecode(name, functions, expected, code=0, version=None, python=None):
    def fn():
        rc, out = run_bytecode(functions, version, python=python)
        assert rc == code, (rc, out)
        assert expected in out, f"expected {expected!r} in {out!r}"
    check(name, fn)


expect_bytecode("old bytecode version is refused", main_only([["HALT", None]]),
                "has bytecode version 3, but this GVM runs version", 1, version=3)
expect_bytecode("hand-written program runs",
                main_only([["LOAD_CONST", [0, 40]], ["ADD_INT_K", [1, 0, 2]], ["PRINTLN", 1], ["HALT", None]]),
                "42\n")
expect_bytecode("wrong type is caught, not trusted",
                main_only([["LOAD_CONST", [0, "a"]], ["LOAD_CONST", [1, 1]], ["ADD_INT", [1, 0, 1]], ["HALT", None]]),
                "Operator 'ADD_INT' cannot be applied to string and int", 1)
expect_bytecode("wrong type on one path only",
                main_only([["LOAD_CONST", [0, 1]], ["LOAD_CONST", [1, True]], ["JUMP_IF_FALSE", [1, 4]],
                           ["LOAD_CONST", [0, 2.5]], ["ADD_INT_K", [0, 0, 1]], ["PRINTLN", 0], ["HALT", None]]),
                "cannot be applied to float", 1)
expect_bytecode("undefined local", main_only([["PRINTLN", 0], ["NEG_INT", [1, 0]], ["HALT", None]], locals_=["x"]),
                "Undefined local variable 'x'", 1)
expect_bytecode("undefined global", main_only([["GET_GLOBAL", [0, "nope"]], ["HALT", None]]),
                "Undefined global variable 'nope'", 1)
expect_bytecode("unset global read from a function",
                {"<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 2,
                            "code": [["CALL", ["f", 1, 0, None]], ["HALT", None]]},
                 "f": {"params": [], "locals": [], "registers": 1,
                       "code": [["GET_GLOBAL", [0, "g"]], ["RETURN", None]]}},
                "Undefined global variable 'g'", 1)
expect_bytecode("invalid register", main_only([["PRINTLN", 5], ["HALT", None]]), "Invalid register", 1)
expect_bytecode("unknown function", main_only([["CALL", ["nope", 0, 0, None]], ["HALT", None]]),
                "Unknown function 'nope'", 1)
expect_bytecode("wrong argument count",
                {"<main>": {"params": [], "registers": 2, "code": [["CALL", ["f", 0, 2, None]], ["HALT", None]]},
                 "f": {"params": ["a"], "registers": 1, "code": [["RETURN", None]]}},
                "Function 'f' expected 1 argument(s), got 2", 1)
expect_bytecode("running off the end", main_only([["LOAD_CONST", [0, 1]]]),
                "Instruction pointer out of range in '<main>': 1", 1)
expect_bytecode("bad jump target", main_only([["JUMP", 7], ["HALT", None]]), "Invalid jump target: 7", 1)
expect_bytecode("unknown instruction", main_only([["PUSH", 1], ["HALT", None]]), "Unknown instruction: PUSH", 1)
expect_bytecode("CHAR_TO_STRING of an invalid code", main_only([["LOAD_CONST", [0, -5]], ["CHAR_TO_STRING", [1, 0]], ["PRINTLN", 1], ["HALT", None]]), "invalid character code", 1)
expect_bytecode("CHAR_TO_STRING and INT_TO_CHAR", main_only([["LOAD_CONST", [0, 955]], ["INT_TO_CHAR", [0, 0]], ["CHAR_TO_STRING", [1, 0]], ["PRINTLN", 1], ["HALT", None]]), "λ\n")
expect_bytecode("call window over the globals still runs",
                {"<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 2,
                            "code": [["LOAD_CONST", [0, 5]], ["CALL", ["f", 0, 1, 1]], ["ADD_INT_K", [1, 1, 1]],
                                     ["PRINTLN", 1], ["HALT", None]]},
                 "f": {"params": ["a"], "registers": 1,
                       "code": [["SET_GLOBAL", ["g", 0]], ["MUL_INT_K", [0, 0, 2]], ["RETURN", 0]]}},
                "11\n")

# Python instructions (bytecode.md, "Python"): hand-written, every engine.
PY_CODE = [["PY_IMPORT", [0, "math"]], ["LOAD_CONST", [1, 2.0]],
           ["PY_CALL_METHOD", [2, 0, "pow", [[1, "float"], [1, "float"]], "int"]],
           ["PRINTLN", 2], ["PY_GETATTR", [3, 0, "pi", "string"]], ["PRINTLN", 3],
           ["PY_FROM", [4, [3, "string"]]], ["PY_LEN", [5, 4]], ["PRINTLN", 5],
           ["PY_GETITEM", [6, 4, [5, "int"], "py"]], ["HALT", None]]
from compiler.py_imports import python_section  # noqa: E402

PYTHON = python_section(None)


def test_python_instructions():
    for mode in ("checked", "fast", "jit"):
        rc, out = run_bytecode(main_only(PY_CODE, registers=7), mode=mode, python=PYTHON)
        assert rc == 1 and out.startswith("4\n3.141592653589793\n17\n"), (mode, out)
        assert "Python error: IndexError: string index out of range" in out, (mode, out)


check("python instructions in every engine", test_python_instructions)
expect_bytecode("malformed python instruction",
                main_only([["PY_CALL", [0, 0, [[1, "Point"]], "py"]], ["HALT", None]]),
                "Invalid instruction", 1, python=PYTHON)
expect_bytecode("python result type must be a Gexo value type",
                main_only([["PY_IMPORT", [0, "math"]], ["PY_GETATTR", [1, 0, "pi", "char"]], ["HALT", None]]),
                "Invalid instruction", 1, python=PYTHON)
expect_bytecode("python argument of the wrong type is caught",
                main_only([["PY_IMPORT", [0, "math"]], ["LOAD_CONST", [1, "x"]],
                           ["PY_CALL_METHOD", [None, 0, "sqrt", [[1, "float"]], "py"]], ["HALT", None]]),
                "cannot be applied to", 1, python=PYTHON)
expect_bytecode("invalid python section",
                main_only([["HALT", None]]), "Invalid python section", 1, python={"path": [5]})


# The fast loop (registers without type tags) is only used for programs that
# gvm/src/verify.rs proves well typed. GVM_MODE=fast refuses the others.
def test_examples_use_fast_loop():
    for example in ("hello.gx", "stress_test.gx"):
        with open(os.path.join(ROOT_DIR, "examples", example)) as f:
            bytecode = compile_program(f.read())
        res = subprocess.run([GVM_PATH, "-"], input=json.dumps(bytecode_document(bytecode)),
                             capture_output=True, text=True, env=dict(os.environ, GVM_MODE="fast"))
        assert res.returncode == 0, (example, res.stdout[-300:])


def test_fast_mode_refuses_badly_typed_code():
    bad = main_only([["LOAD_CONST", [0, "a"]], ["LOAD_CONST", [1, 1]], ["ADD_INT", [1, 0, 1]], ["HALT", None]])
    rc, out = run_bytecode(bad, mode="fast")
    assert rc == 1 and "not proven well typed" in out, out
    rc, out = run_bytecode(bad, mode="checked")
    assert rc == 1 and "cannot be applied to string and int" in out, out


def test_arrays_in_every_engine():
    source = open(os.path.join(ROOT_DIR, "gvm", "tests", "programs", "arrays.gx")).read()
    expected = open(os.path.join(ROOT_DIR, "gvm", "tests", "programs", "arrays.out")).read()
    document = json.dumps(bytecode_document(compile_program(source)))
    for mode in ("checked", "fast", "jit"):
        res = subprocess.run([GVM_PATH, "-"], input=document, capture_output=True, text=True,
                             env=dict(os.environ, GVM_MODE=mode))
        assert res.returncode == 0 and res.stdout == expected, (mode, res.stdout[-300:])


def test_garbage_collector_keeps_memory_bounded():
    # 200000 arrays of 100 ints (160 MB in all); far less may be alive at once.
    source = ("int total = 0;\nfor (int i = 0; i < 200000; i++) {\n    int[] xs = new int[100];\n"
              "    xs[i % 100] = i;\n    total += xs[i % 100];\n}\nprintln(total);\n")
    document = json.dumps(bytecode_document(compile_program(source)))
    for mode in ("checked", "fast", "jit"):
        res = subprocess.run([GVM_PATH, "-"], input=document, capture_output=True, text=True,
                             env=dict(os.environ, GVM_MODE=mode, GVM_GC_STATS="1"))
        assert res.stdout == "19999900000\n", (mode, res.stdout)
        words = res.stderr.split()
        assert words[0] == "gc:" and int(words[1]) > 10 and int(words[4]) < 8_000_000, (mode, res.stderr)


def test_objects_in_every_engine():
    for name in ("objects", "object_null"):
        source = open(os.path.join(ROOT_DIR, "gvm", "tests", "programs", name + ".gx")).read()
        expected = open(os.path.join(ROOT_DIR, "gvm", "tests", "programs", name + ".out")).read()
        document = json.dumps(bytecode_document(compile_program(source)))
        for mode in ("checked", "fast", "jit"):
            res = subprocess.run([GVM_PATH, "-"], input=document, capture_output=True, text=True,
                                 env=dict(os.environ, GVM_MODE=mode))
            assert res.stdout == expected, (name, mode, res.stdout[-300:])


def test_object_cycles_are_collected():
    # 300000 objects in pairs that point at each other: cycles, all garbage.
    source = ("class N { N other; int[] data; }\nint total = 0;\n"
              "for (int i = 0; i < 150000; i++) {\n    N a = new N();\n    N b = new N();\n"
              "    a.other = b;\n    b.other = a;\n    a.data = new int[40];\n    a.data[0] = i;\n"
              "    total += b.other.data[0];\n}\nprintln(total);\n")
    document = json.dumps(bytecode_document(compile_program(source)))
    for mode in ("checked", "fast", "jit"):
        res = subprocess.run([GVM_PATH, "-"], input=document, capture_output=True, text=True,
                             env=dict(os.environ, GVM_MODE=mode, GVM_GC_STATS="1"))
        assert res.stdout == "11249925000\n", (mode, res.stdout)
        words = res.stderr.split()
        assert words[0] == "gc:" and int(words[1]) > 10 and int(words[4]) < 8_000_000, (mode, res.stderr)


check("compiler output runs in the fast loop", test_examples_use_fast_loop)
check("objects run the same in every engine", test_objects_in_every_engine)
check("object cycles are collected", test_object_cycles_are_collected)
check("arrays run the same in every engine", test_arrays_in_every_engine)
check("the garbage collector keeps memory bounded", test_garbage_collector_keeps_memory_bounded)
check("GVM_MODE=fast refuses badly typed code", test_fast_mode_refuses_badly_typed_code)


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
        assert res.stdout.startswith("error: division by zero\n"), res.stdout
        assert f"--> {bad}:1:13" in res.stdout, res.stdout
        assert "Traceback" not in res.stderr
        assert res.stderr == "", res.stderr
    finally:
        os.remove(bad)


RUNTIME_ERROR_SOURCE = """int average(int total, int count) {
    return total / count;
}

int count = 0;
println("before");
println(average(10, count));
"""


def test_cli_runtime_error_with_source():
    # Output first, then the error with the source line, help and the call.
    with tempfile.TemporaryDirectory() as folder:
        gx = os.path.join(folder, "prog.gx")
        with open(gx, "w") as f:
            f.write(RUNTIME_ERROR_SOURCE)
        for mode in ("", "interp", "checked", "fast", "jit"):
            res = subprocess.run(
                [sys.executable, "gexo.py", "run", gx], cwd=ROOT_DIR, capture_output=True, text=True,
                env=dict(os.environ, GVM_MODE=mode),
            )
            assert res.returncode == 1, (mode, res.stdout)
            assert res.stdout == (
                "before\n"
                "error: division by zero\n"
                f" --> {gx}:2:20\n"
                "  |\n"
                "2 |     return total / count;\n"
                "  |                    ^^^^^ this is 0\n"
                "  |\n"
                "help: check that `count` is not 0 before dividing\n"
                f"note: called from `main` at {gx}:7:9\n"
            ), (mode, res.stdout)


def test_gvm_plain_and_json_errors():
    # Without gexo (a .gxb or a native executable): one located line.
    with tempfile.TemporaryDirectory() as folder:
        gx = os.path.join(folder, "prog.gx")
        with open(gx, "w") as f:
            f.write("int depth(int n) {\n    return depth(n + 1);\n}\nprintln(depth(0));\n")
        res = subprocess.run([sys.executable, "gexo.py", "build", gx], cwd=ROOT_DIR, capture_output=True, text=True)
        assert res.returncode == 0, res.stdout
        gxb = os.path.join(folder, "prog.gxb")
        for mode in ("", "checked", "jit"):
            res = subprocess.run([GVM_PATH, gxb], capture_output=True, text=True, env=dict(os.environ, GVM_MODE=mode))
            assert res.returncode == 1
            assert res.stdout == f"Runtime error: maximum call depth exceeded at {gx}:2:12\n", (mode, res.stdout)
            res = subprocess.run([GVM_PATH, "--json-errors", gxb], capture_output=True, text=True,
                                 env=dict(os.environ, GVM_MODE=mode))
            assert res.returncode == 1 and res.stdout == ""
            info = json.loads(res.stderr)
            assert info["error"] == "maximum call depth exceeded"
            assert (info["file"], info["line"], info["col"], info["len"]) == (gx, 2, 12, 12), info
            assert info["help"] == "a function keeps calling itself; check the stop condition of `depth`"
            # 1000 calls: 998 waiting in `depth`, the first from main; repeats are folded.
            assert info["stack"] == [
                {"function": "depth", "line": 2, "col": 12, "len": 12, "repeat": 998},
                {"function": "main", "line": 4, "col": 9, "len": 8, "repeat": 1},
            ], info["stack"]
        # gexo run of the .gxb finds the source next to it.
        res = subprocess.run([sys.executable, "gexo.py", "run", gxb], cwd=ROOT_DIR, capture_output=True, text=True)
        assert res.stdout.startswith("error: maximum call depth exceeded\n"), res.stdout
        assert "note: called from `depth` at" in res.stdout and "(998 times)" in res.stdout, res.stdout
        # Without the source: the located line.
        os.remove(gx)
        res = subprocess.run([sys.executable, "gexo.py", "run", gxb], cwd=ROOT_DIR, capture_output=True, text=True)
        assert res.stdout == f"Runtime error: maximum call depth exceeded at {gx}:2:12\n", res.stdout


def test_cli_import_zen():
    with tempfile.TemporaryDirectory() as folder:
        gx = os.path.join(folder, "zen.gx")
        with open(gx, "w") as f:
            f.write('println("hi");\nimport gexo.zen;\nimport gexo.zen;\nprintln("bye");\n')
        res = subprocess.run([sys.executable, "gexo.py", "run", gx], cwd=ROOT_DIR, capture_output=True, text=True)
        assert res.returncode == 0, res.stdout
        assert res.stdout == "hi\n" + ZEN + "bye\n", res.stdout


ZEN = """The Zen of Gexo

Types are decided once.
An error before running beats a surprise while running.
Say what you mean: braces, semicolons, no guessing.
Readable beats clever.
One clear way is better than three clever ones.
Fast should be the default, not a trick.
Error messages are part of the language.
Small is a feature.
Every program starts with hello.
"""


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
check("CLI runtime error shows the source", test_cli_runtime_error_with_source)
check("gvm plain and JSON runtime errors", test_gvm_plain_and_json_errors)
check("CLI import gexo.zen", test_cli_import_zen)
check("CLI build then run hello.gxb", test_cli_build_and_run_gxb)
check("CLI rejects invalid .gxb", test_cli_run_invalid_gxb)

# C functions (tests/test_c_imports.py has more).
expect_output("C: libm and libc", 'import c.m;\nimport c.libc;\nprintln(m.pow(2.0, 0.5));\n'
              'println(libc.strlen("ab") + libc.labs(-3));\nprintln(libc.getenv("GEXO_SURELY_NOT_SET_42"));\n',
              "1.4142135623730951\n5\n\n")
expect_output("C: narrow results", 'extern "c" { unsigned char abs(int x); short labs(long x); }\n'
              'println(abs(-300));\nprintln(labs(-70000));\n', "44\n4464\n")
expect_runtime_error("C: an int too big for an unsigned int",
                     'extern "c" void srand(unsigned int seed);\nsrand(-1);\n',
                     "-1 does not fit in the C type `unsigned int`")
expect_runtime_error("C: c.string_at of null", 'import c;\nc.ptr p = null;\nprintln(c.string_at(p));\n',
                     "c.string_at got a null pointer")

print(f"\nResults: {passed} passed, {failed} failed")
if failed:
    sys.exit(1)
