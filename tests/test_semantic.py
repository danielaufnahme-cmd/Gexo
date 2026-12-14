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


def test_break_continue_const_char():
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

    expect_valid("constants of every type", """
        const int A = 1;
        const float B = 2.5;
        const string C = "c";
        const bool D = true;
        const char E = 'e';
        global const int F = A + 1;
        int g(int x) { const int LOCAL = 3; return x * LOCAL + A; }
    """)
    expect_valid("a local may shadow a global constant", "const int N = 1; void f(int N) { N = 2; } void h() { int N = 3; N++; }")
    expect_semantic_error("assign to a constant", "const int N = 1; N = 2;", "cannot assign to `N`, because it is a constant")
    expect_semantic_error("+= on a constant", "const float X = 1.0; X += 1.0;", "cannot use `+=` on `X`, because it is a constant")
    expect_semantic_error("-- on a local constant", "void f() { const int i = 0; i--; }", "cannot use `--` on `i`, because it is a constant")
    expect_semantic_error("assign to a global constant in a function", "const string S = \"a\"; void f() { S = \"b\"; }", "cannot assign to `S`")
    expect_semantic_error("constant with a wrong type", "const int N = 1.5;", "`N` is declared as int, but the value is a float")
    expect_semantic_error("constant declared twice", "const int N = 1; const int N = 2;", "variable `N` is already declared")
    expect_semantic_error("constant as a for counter", "const int i = 0; for (i = 0; i < 3; i++) { }", "cannot assign to `i`")

    expect_valid("chars", """
        char c = 'a';
        char d;
        bool b = c < 'b' && c <= c && c > '0' && c >= 'a' && c == 'a' && c != d;
        string s = "x" + c;
        s = c + s;
        s += c;
        s += 'z';
        int n = int(c);
        char e = char(n + 1);
        char f(char x) { return x; }
        global char last = f('q');
        println(c);
        print(int(c) + 1);
    """)
    expect_semantic_error("char + int", "char c = 'a'; char d = c + 1;", "cannot add a char and an int")
    expect_semantic_error("char - char", "char c = 'a'; int d = c - c;", "cannot subtract a char from a char")
    expect_semantic_error("negative char", "char c = 'a'; char d = -c;", "`-` needs an int or a float, but this is a char")
    expect_semantic_error("char compared with string", "char c = 'a'; bool b = c == \"a\";", "cannot compare a char with a string")
    expect_semantic_error("char ordered against int", "char c = 'a'; bool b = c < 5;", "cannot compare a char and an int with `<`")
    expect_semantic_error("char() of a string", "char c = char(\"a\");", "cannot convert a string to a char with `char(...)`")
    expect_semantic_error("float() of an int", "float f = float(1);", "cannot convert an int to a float")
    expect_semantic_error("char used as a bool", "char c = 'a'; if (c) { }", "the `if` condition must be a bool, but this is a char")
    expect_semantic_error("++ on a char", "char c = 'a'; c++;", "`++` only works on int and float, but `c` is a char")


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


def test_arrays():
    global passed, failed
    program, _ = expect_valid("arrays: valid uses", """
int[] xs = [1, 2, 3];
int[] e = [];
int[][] g = [[], [1]];
float[] fs = new float[len(xs)];
string[] ss = new string[2];
global bool[] flags;
int[] make(int n) { return []; }
int sum(int[] t) { int s = 0; for (int x : t) { s += x; } return s; }
xs[0] = sum(make(3)) + xs[1];
xs[1] += 2; xs[2]--; fs[0] /= 2.0; ss[0] += "x";
g[1].push(4); g.push([]);
int top = xs.pop();
println(xs == e); println(xs != [1]);
flags = [true];
int len2 = len(g[1]) + len([[1]]);
""")
    if program is not None:
        literal = program.statements[2].value
        ok = literal.resolved_type == "INT_TYPE[][]" and literal.elements[0].resolved_type == "INT_TYPE[]"
        passed, failed = (passed + 1, failed) if ok else (passed, failed + 1)
        print(("PASS" if ok else "FAIL") + ": arrays: empty literal takes its type from where it goes")
    expect_valid("arrays: a user function named len wins", "int len(int x) { return x; } println(len(3));")
    cases = [
        ("mixed literal", "int[] xs = [1, 2.5];", "element 2 is a float"),
        ("empty literal without a type", "println([]);", "cannot tell the type of an empty array"),
        ("wrong declared type", "int[] xs = [1.5];", "the elements of this array are int, but element 1 is a float"),
        ("index needs an array", "int x = 1; println(x[0]);", "`[...]` needs an array"),
        ("index must be an int", "int[] xs = [1]; println(xs[1.0]);", "an array index must be an int"),
        ("size must be an int", "int[] xs = new int[true];", "the size of an array must be an int"),
        ("wrong element type", "int[] xs = [1]; xs[0] = \"a\";", "cannot assign a string to `xs[0]`"),
        ("push wrong type", "int[] xs = [1]; xs.push(1.5);", "`xs` holds int values"),
        ("push is void", "int[] xs = [1]; int y = xs.push(1);", "`push` gives nothing"),
        ("unknown method", "int[] xs = [1]; xs.pusj(1);", "arrays have no method `pusj`"),
        ("method on an int", "int y = 1; y.pop();", "has no methods"),
        ("pop with arguments", "int[] xs = [1]; xs.pop(1);", "`pop` expects 0 arguments"),
        ("len of an int", "println(len(5));", "`len` needs an array"),
        ("len arity", "int[] xs = []; println(len(xs, xs));", "`len` expects 1 argument"),
        ("for-each type", "int[] xs = []; for (float x : xs) { }", "`xs` holds int values"),
        ("for-each over an int", "int n = 3; for (int x : n) { }", "a for-each loop needs an array"),
        ("for-each name taken", "int[] xs = []; for (int i = 0; i < 1; i++) { for (int i : xs) { } }",
         "variable `i` is already declared"),
        ("compound on bools", "bool[] bs = [true]; bs[0] += true;", "only works on numbers"),
        ("increment on strings", "string[] ss = [\"a\"]; ss[0]++;", "only works on int and float"),
        ("ordering arrays", "int[] a = []; int[] b = []; println(a < b);", "cannot compare an int[] and an int[] with `<`"),
        ("arrays of different types", "int[] a = []; float[] b = []; println(a == b);", "cannot compare"),
        ("add arrays", "int[] a = []; println(a + a);", "cannot add"),
        ("array in a condition", "int[] a = []; if (a) { }", ""),
        ("return type", "int[] f() { float[] x = []; return x; }", "returns"),
        ("argument type", "void f(int[] a) { } float[] b = []; f(b);", "int[]"),
    ]
    for name, source, message in cases:
        expect_semantic_error("arrays: " + name, source, message)

    # Arrays with break / continue, const, char and modules.
    expect_valid("arrays: mixed with the newer features", """
import strings;
const int[] PRIMES = [2, 3];
PRIMES[0] = 5;
PRIMES.push(7);
char[] cs = ['a', 'b'];
cs[0] = char(int(cs[1]) + 1);
string s = "";
for (char c : cs) { if (c == 'b') { continue; } s += c; break; }
string[] words = [s];
words[0] += 'x';
int n = len(cs) + strings.len(s);
""")
    mixed = [
        ("const array reassigned", "const int[] A = [1];\nA = [2];", "because it is a constant"),
        ("break outside after for-each", "for (int x : [1]) { }\nbreak;", "outside of a loop"),
        ("len of a string", 'int n = len("ab");', "`len` needs an array, but this is a string"),
        ("string method", 'string s = "a";\nint n = s.len();', "has no `.` member access"),
        ("module call without import", 'int n = strings.len("a");', "cannot find module `strings`"),
        ("char array element type", "char[] cs = [1];", "mismatched types"),
    ]
    for name, source, message in mixed:
        expect_semantic_error("arrays: " + name, source, message)


def test_classes():
    point = (
        "class P {\n    int x;\n    string s;\n    P(int x) { this.x = x; }\n"
        "    int get() { return x; }\n}\n"
    )
    expect_valid("classes: full example", point + """
class Node { int value; Node next; Node(int v, Node n) { value = v; next = n; } }
class Tree { Tree left; Tree right; int size() { int n = 1; if (left != null) { n += left.size(); } return n; } }
P p = new P(1);
p.x = 5;
p.x += 2;
p.x++;
p.s = "a";
p.s += "b";
println(p.get() + p.x);
P[] ps = [p, new P(2), null];
ps[0].x = 3;
P q = null;
println(q == null);
println(p == ps[0]);
Node head = null;
head = new Node(1, head);
println(head.next == null);
for (P each : ps) { println(each); }
P make(int x) { return new P(x); }
global P last = make(4);
println(last.get());
println(new Tree().size());
""")
    expect_valid("classes: bare fields and methods inside methods", """
class C {
    int n;
    int[] xs;
    void add(int k) { n += k; xs.push(k); bump(); }
    void bump() { n++; this.n++; }
    int twice() { return get() * 2; }
    int get() { return n; }
    C self() { return this; }
}
C c = new C();
c.add(3);
println(c.self().twice());
""")
    expect_valid("classes: a local may hide a field", "class A { int x; void f() { int x = 2; println(x); } }")
    expect_valid("classes: null argument", "class A { }\nvoid f(A a) { println(a); }\nf(null);")
    errors = [
        ("unknown field", point + "P p = new P(1);\nprintln(p.y);", "the class `P` has no field `y`"),
        ("unknown method", point + "P p = new P(1);\np.foo();", "the class `P` has no method `foo`"),
        ("field type", point + "P p = new P(1);\np.x = \"a\";", "cannot assign a string to `p.x`"),
        ("constructor argument count", point + "P p = new P();", "the constructor of `P` expects 1 argument"),
        ("constructor argument type", point + "P p = new P(\"a\");", "expects an int for `x`"),
        ("arguments without a constructor", "class E { int x; }\nE e = new E(1);", "the class `E` has no constructor"),
        ("unknown class", "Q q = new Q();", "unknown type `Q`"),
        ("other class", point + "class R { }\nP p = new R();", "`p` is declared as P, but the value is a R"),
        ("null into an int", "int x = null;", "but the value is `null`"),
        ("field of null", point + "println(null.x);", "`null` has no fields"),
        ("this outside a class", "println(this);", "`this` can only be used inside a method"),
        ("duplicate field", "class A { int x; int x; }", "already has a field `x`"),
        ("duplicate class", "class A { }\nclass A { }", "class `A` is already defined"),
        ("field and method with one name", "class A { int x; int x() { return 1; } }", "a field and a method both called `x`"),
        ("constructor returns a value", "class A { A() { return 1; } }", "a constructor cannot return a value"),
        ("method must return", "class A { int f() { } }", "must return a value on all paths"),
        ("class used as an object", point + "println(P.x);", "`P` is a class, not an object"),
        ("class called like a function", point + "P p = P(1);", "`P` is a class, not a function"),
        ("compare two classes", point + "class R { }\nP p = new P(1);\nR r = new R();\nprintln(p == r);",
         "cannot compare a P with a R"),
        ("math on an object", point + "P p = new P(1);\nprintln(p + 1);", "cannot add a P and an int"),
        ("method argument type", "class A { void f(int y) { } }\nA a = new A();\na.f(\"s\");", "expects an int for `y`"),
        ("void method as a value", "class A { void f() { } }\nA a = new A();\nint z = a.f();", "returns nothing (void)"),
        ("field initializer type", "class A { int x = \"s\"; }", "the field `x` is declared as int"),
        ("unknown module class", "import strings;\nstrings.Foo f = null;", "the module `strings` has no class `Foo`"),
        ("push another class", "class A { }\nclass B { }\nA[] xs = [];\nxs.push(new B());", "`xs` holds A values"),
        ("array field length", "int[] xs = [1];\nprintln(xs.length);", "arrays have no field `length`"),
    ]
    for name, source, message in errors:
        expect_semantic_error("classes: " + name, source, message)


def test_python_values():
    expect_valid("python module calls and conversions",
                 "import py.math;\nfloat r = math.sqrt(2.0);\nint f = math.floor(2.5);\n"
                 "py p = math.pi;\nstring s = string(p);\nbool b = bool(p);\nprintln(p);\n")
    expect_valid("py values in functions, classes and arrays",
                 "import py.json;\nclass Box { py value; }\npy load(string text) { return json.loads(text); }\n"
                 "py[] all = [load(\"1\"), null];\nBox b = new Box();\nb.value = all[0];\nint n = b.value;\n")
    expect_valid("py equality, null, len, indexing and for-each",
                 "import py.json;\npy xs = json.loads(\"[1, 2]\");\nbool same = xs == xs;\n"
                 "bool one = xs[0] == 1;\nbool none = xs != null;\nint n = len(xs);\n"
                 "for (int x : xs) { println(x); }\nfor (py x : xs) { println(x); }\n")
    expect_valid("calling a py variable and py(x)",
                 "import py.math;\npy f = math.sqrt;\nfloat r = f(4.0);\npy five = py(5);\npy t = py(\"text\");\n")
    expect_semantic_error("math on a py value", "import py.math;\nfloat x = math.pi + 1.0;",
                          "`+` does not work on py values")
    expect_semantic_error("py value to a char", "import py.math;\nchar c = char(math.pi);",
                          "cannot convert a py value to a char")
    expect_semantic_error("py value where an array is needed", "import py.math;\nint[] xs = math.pi;",
                          "mismatched types")
    expect_semantic_error("python module not installed", "import py.no_such_module_xyz;",
                          "cannot find the Python module `no_such_module_xyz`")
    expect_semantic_error("python module is a constant", "import py.math;\nmath = null;",
                          "cannot assign to `math`, because it is a constant")


def test_c_imports():
    """C functions: `c.ptr`, `null`, calls and their errors (compiler/c_semantic.py)."""
    global passed, failed
    program, analyzer = expect_valid("c: libm and libc", (
        "import c.m;\nimport c.libc;\nfloat x = m.cos(m.M_PI);\nint n = libc.strlen(\"abc\");\n"
        "string home = libc.getenv(\"HOME\");\nbool b = libc.isalpha(65) != 0;"))
    if analyzer is not None:
        try:
            assert analyzer.functions["c.m.cos"] == {"param_types": ["FLOAT_TYPE"], "return_type": "FLOAT_TYPE"}
            assert analyzer.functions["c.libc.getenv"]["return_type"] == "STRING_TYPE"
            passed += 1
            print("PASS: c: signatures")
        except (AssertionError, KeyError) as error:
            failed += 1
            print(f"FAIL: c: signatures -> {error!r}")
    program, analyzer = expect_valid("c: c.ptr and null", (
        "import c;\nc.ptr p = null;\nc.ptr q = c.box();\nbool same = p == q || null == p || q != null;\n"
        "c.ptr f(c.ptr x) { if (x == null) { return null; } return x; }\nc.ptr[] ps = [p, null, f(q)];\n"
        "class H { c.ptr h; }\nH h = new H();\nh.h = null;\np = null;"))
    if program is not None:
        try:
            # After the checks a c.ptr is an int and its null is 0.
            text = repr(vars(program.statements[1]))
            assert "C_PTR_TYPE" not in text and "INT_TYPE" in text
            passed += 1
            print("PASS: c: c.ptr becomes int")
        except AssertionError as error:
            failed += 1
            print(f"FAIL: c: c.ptr becomes int -> {error!r}")
    expect_valid("c: extern", 'extern "m" double cbrt(double x);\nfloat y = cbrt(8.0);')
    errors = [
        ("int is not a c.ptr", "import c;\nc.ptr p = 5;", "is declared as c.ptr"),
        ("c.ptr is not an int", "import c;\nint p = c.box();", "is declared as int"),
        ("print a c.ptr", "import c;\nprintln(c.box());", "a `c.ptr` cannot be printed"),
        ("math on a c.ptr", "import c;\nc.ptr p = c.box();\nc.ptr q = p + 1;", "cannot add"),
        ("compare c.ptr and int", "import c;\nc.ptr p = c.box();\nprintln(p == 0);", "cannot compare"),
        ("wrong argument type", "import c.m;\nfloat x = m.cos(\"1\");", "expects a float"),
        ("did you mean", "import c.m;\nfloat x = m.coss(1.0);", "the module `m` has no function `coss`"),
        ("variadic call", "import c.libc;\nlibc.printf(\"x\");", "cannot call the C function `printf`"),
        ("struct result", "import c.libc;\nlibc.div(7, 2);", "returns a struct by value"),
        ("missing library", "import c.gexo_surely_missing_library;", "cannot find the C library"),
        ("missing extern library", 'extern "gexo_surely_missing" int f(int x);', "cannot find the C library"),
        ("missing extern function", 'extern "m" double gexo_no_cos(double x);\nfloat y = gexo_no_cos(1.0);',
         "the C library `m` has no function `gexo_no_cos`"),
        ("void result as a value", 'extern "c" void srand(unsigned int s);\nint x = srand(1);', "returns nothing"),
    ]
    for name, source, message in errors:
        expect_semantic_error("c: " + name, source, message)


if __name__ == "__main__":
    test_python_values()
    test_c_imports()
    test_classes()
    test_arrays()
    test_stress_file()
    test_valid_semantics()
    test_broken_scopes_and_functions()
    test_broken_expressions()
    test_broken_statements()
    test_break_continue_const_char()
    test_cli_semantic_errors()

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed > 0:
        sys.exit(1)
