import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler.lexer import lex
from compiler.parser import Parser
from compiler.semantic import SemanticAnalyzer
from compiler.codegen import CodeGenerator

passed = 0
failed = 0


def compile_source(source):
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    gen = CodeGenerator(optimize=False)
    return gen.generate(program)


def check(name, fn):
    global passed, failed
    try:
        fn()
        passed += 1
        print(f"PASS: {name}")
    except Exception as e:
        failed += 1
        print(f"FAIL: {name} -> {type(e).__name__}: {e}")


def has_op(code, op, arg=None):
    for instr in code:
        if instr[0] == op and (arg is None or instr[1] == arg):
            return True
    return False


def find_ops(code, op):
    return [(i, instr) for i, instr in enumerate(code) if instr[0] == op]


def registers_used(fn):
    """Every register number an instruction of `fn` names."""
    found = []
    for op, arg in fn["code"]:
        if op == "CALL":
            found += [arg[1] + i for i in range(arg[2])]
            if arg[3] is not None:
                found.append(arg[3])
        elif op in ("SET_GLOBAL",):
            found.append(arg[1])
        elif op == "GET_GLOBAL":
            found.append(arg[0])
        elif op.startswith(("JUMP_IF_", "INC_JUMP", "DEC_JUMP")):
            found += [x for x in arg[:-1] if not op.endswith("_K") or x is arg[0]]
        elif op == "LOAD_CONST":
            found.append(arg[0])
        elif op.endswith("_K"):
            found += arg[:2]
        elif isinstance(arg, list):
            found += arg
        elif isinstance(arg, int) and op in ("PRINT", "PRINTLN", "RETURN"):
            found.append(arg)
    return found


def test_arithmetic():
    bc = compile_source("int x = 2 + 3;")
    code = bc["<main>"]["code"]
    # x is global register 0; 2 goes into a temporary, then x = temp + 3.
    assert bc["<main>"]["globals"] == 1
    assert bc["<main>"]["locals"] == ["x"]
    assert code[0] == ("LOAD_CONST", [0, 0])  # default value first
    i2 = code.index(("LOAD_CONST", [1, 2]))
    iadd = code.index(("ADD_INT_K", [0, 1, 3]))
    assert i2 < iadd


def test_typed_instructions():
    code = compile_source(
        """
        int i = 2; float f = 1.5; string s = "a"; bool b = true;
        float g = f + f; float h = i + f; string t = s + s; string u = s + "b";
        bool c = f < g; bool d = i == 3; bool e = s == t; bool n = !b;
        int m = -i; float k = -f; float q = 1.0 / f; float r = 2.0 - f;
        int j = i % i; float w = f % f;
        """
    )["<main>"]["code"]
    ops = [op for op, _ in code]
    for op in ("ADD_FLOAT", "INT_TO_FLOAT", "CONCAT", "CONCAT_K", "LT_FLOAT",
               "EQ", "NOT", "NEG_INT", "NEG_FLOAT", "RDIV_FLOAT_K", "RSUB_FLOAT_K",
               "MOD_INT", "MOD_FLOAT"):
        assert op in ops, op
    assert "EQ_INT" in ops
    assert not any(op in ("ADD", "PUSH", "POP") for op in ops)


def test_greater_is_swapped_less():
    code = compile_source("int a = 1; int b = 2; bool c = a > b; bool d = a >= b;")["<main>"]["code"]
    assert ("LT_INT", [2, 1, 0]) in code
    assert ("LE_INT", [3, 1, 0]) in code


def test_if_else_jump_targets():
    bc = compile_source(
        """
        int x = 1;
        if (x > 0) {
            println(x);
        } else {
            println(0);
        }
        """
    )
    code = bc["<main>"]["code"]
    # "if x > 0" jumps to the else part when x <= 0: one compare-and-jump.
    conditional = find_ops(code, "JUMP_IF_LE_INT_K")
    jumps = find_ops(code, "JUMP")
    assert conditional, "expected JUMP_IF_LE_INT_K"
    assert jumps, "expected JUMP"
    for _, instr in conditional + jumps:
        target = instr[1][-1] if isinstance(instr[1], list) else instr[1]
        assert isinstance(target, int)
        assert 0 <= target <= len(code)


def test_while_jumps_back():
    bc = compile_source(
        """
        int n = 3;
        while (n > 0) {
            n--;
        }
        """
    )
    code = bc["<main>"]["code"]
    # The test is at the bottom and jumps back to the body.
    back = [(i, ins) for i, ins in enumerate(code)
            if ins[0].startswith("JUMP_IF") and ins[1][-1] < i]
    assert back, "while should have a backward jump"
    assert code[0][0] == "LOAD_CONST" and any(op == "JUMP" for op, _ in code)


def test_counting_loop_is_one_instruction():
    bc = compile_source(
        """
        void f(int n) {
            for (int i = 0; i < 10; i++) { println(i); }
            for (int i = 0; i <= n; i++) { println(i); }
            for (int i = 9; i > 0; i--) { println(i); }
            for (int i = 9; i >= n; i--) { println(i); }
            for (int i = 0; i < 10; i = i + 2) { println(i); }
        }
        """
    )
    ops = [op for op, _ in bc["f"]["code"]]
    for op in ("INC_JUMP_IF_LT_INT_K", "INC_JUMP_IF_LE_INT",
               "DEC_JUMP_IF_GT_INT_K", "DEC_JUMP_IF_GE_INT"):
        assert op in ops, op
    # i = i + 2 is not a counting loop: an add, then a compare-and-jump.
    assert "JUMP_IF_LT_INT_K" in ops


def test_nonvoid_call_statement_keeps_result_in_temp():
    bc = compile_source(
        """
        int add(int a, int b) { return a + b; }
        add(1, 2);
        """
    )
    code = bc["<main>"]["code"]
    calls = find_ops(code, "CALL")
    assert calls
    # The arguments go into registers 0 and 1 (main has no globals); the
    # result goes into register 0 and is then simply not used.
    _, (op, arg) = calls[0]
    assert arg == ["add", 0, 2, 0]


def test_void_call_statement_has_no_result():
    bc = compile_source(
        """
        void ping() { println("hi"); }
        ping();
        """
    )
    code = bc["<main>"]["code"]
    calls = find_ops(code, "CALL")
    assert calls
    for _, (op, arg) in calls:
        if arg[0] == "ping":
            assert arg[3] is None


def test_globals_are_main_registers():
    bc = compile_source(
        """
        int count = 0;
        void bump() { count = count + 1; }
        bump();
        """
    )
    main, bump = bc["<main>"], bc["bump"]
    assert main["globals"] == 1 and main["locals"][0] == "count"
    assert ("GET_GLOBAL", [0, "count"]) in bump["code"]
    assert ("ADD_INT_K", [0, 0, 1]) in bump["code"]
    assert ("SET_GLOBAL", ["count", 0]) in bump["code"]
    # The call's arguments start above the global registers.
    assert all(arg[1] >= 1 for op, arg in main["code"] if op == "CALL")


def test_global_read_before_call_is_copied():
    bc = compile_source(
        """
        int g = 1;
        int f() { g = 5; return 1; }
        int x = g + f();
        """
    )
    code = bc["<main>"]["code"]
    # g must be read before f() runs, so it is copied to a temporary first.
    assert ("MOVE", [2, 0]) in code


def test_registers_cover_every_instruction():
    for path in ("hello.gx", "stress_test.gx"):
        with open(os.path.join(ROOT_DIR, "examples", path)) as f:
            bc = compile_source(f.read())
        for name, fn in bc.items():
            used = registers_used(fn)
            assert all(isinstance(r, int) and 0 <= r < fn["registers"] for r in used), (path, name)
            for p, local in zip(fn["params"], fn["locals"]):
                assert p == local


def test_big_int_literal_is_an_error_instruction():
    code = compile_source("int x = 9223372036854775808;")["<main>"]["code"]
    assert ("ERROR", "integer overflow") in code
    code = compile_source("int x = -9223372036854775808;")["<main>"]["code"]
    assert ("LOAD_CONST", [0, -9223372036854775808]) in code


def test_hello_gx_generates():
    path = os.path.join(ROOT_DIR, "examples", "hello.gx")
    with open(path) as f:
        source = f.read()
    bc = compile_source(source)
    assert "<main>" in bc
    assert "factorial" in bc
    assert "run_demo" in bc
    assert bc["<main>"]["code"][-1][0] == "HALT"


def test_stress_gx_generates():
    path = os.path.join(ROOT_DIR, "examples", "stress_test.gx")
    with open(path) as f:
        source = f.read()
    bc = compile_source(source)
    assert "<main>" in bc
    assert isinstance(bc["<main>"]["code"], list)
    assert len(bc["<main>"]["code"]) > 0


def test_factorial_shape():
    bc = compile_source(
        """
        int factorial(int n) {
            if (n <= 1) {
                return 1;
            } else {
                return n * factorial(n - 1);
            }
        }
        """
    )
    fn = bc["factorial"]
    assert fn["params"] == ["n"]
    ops = [i[0] for i in fn["code"]]
    assert ops.count("RETURN") >= 2
    # n - 1 goes straight into the argument register 1, the result into 1.
    assert ("SUB_INT_K", [1, 0, 1]) in fn["code"]
    assert ("CALL", ["factorial", 1, 1, 1]) in fn["code"]
    assert ("MUL_INT", [1, 0, 1]) in fn["code"]
    # "if (n <= 1)" jumps to the else part when n > 1.
    assert "JUMP_IF_GT_INT_K" in ops


def test_emit_println_empty():
    bc = compile_source("println();")
    code = bc["<main>"]["code"]
    assert ("PRINTLN_EMPTY", None) in code


# ---- the optimizer (CodeGenerator(optimize=True), the default) ----

def compile_optimized(source):
    program = Parser(lex(source)).parse_program()
    SemanticAnalyzer().analyze(program)
    return CodeGenerator().generate(program)


def jump_targets(code):
    targets = []
    for op, arg in code:
        if op == "JUMP":
            targets.append(arg)
        elif op.startswith(("JUMP_IF_", "INC_JUMP", "DEC_JUMP")):
            targets.append(arg[-1])
    return targets


def test_void_function_falls_off_end_after_if():
    # The if jumps to the end: there must be a RETURN there (was a bug:
    # "Instruction pointer out of range").
    fn = compile_source("void f(int x) { if (x > 0) { return; } }")["f"]
    assert fn["code"][-1] == ("RETURN", None)
    assert all(t < len(fn["code"]) for t in jump_targets(fn["code"]))


def test_constants_are_folded():
    code = compile_optimized("println(2 * 3 + 4 - 10 / 3 % 2); println(0.1 + 0.2); println(\"ab\" + \"c\");")["<main>"]["code"]
    assert ("LOAD_CONST", [0, 9]) in code
    assert ("LOAD_CONST", [0, 0.30000000000000004]) in code
    assert ("LOAD_CONST", [0, "abc"]) in code
    assert not any(op.startswith(("ADD", "MUL", "SUB", "DIV", "MOD", "CONCAT")) for op, _ in code)


def test_overflow_and_division_by_zero_are_not_folded():
    code = compile_optimized("println(4611686018427387904 * 2); println(7 / 0); println(-9223372036854775807 - 2);")["<main>"]["code"]
    ops = [op for op, _ in code]
    # Left for the GVM, which stops with the error at that point.
    assert "MUL_INT_K" in ops and "DIV_INT_K" in ops and "SUB_INT_K" in ops


def test_known_operand_uses_constant_instruction():
    code = compile_optimized("int f(int x) { int three = 3; return x * three + three; }")["f"]["code"]
    assert [op for op, _ in code] == ["MUL_INT_K", "ADD_INT_K", "RETURN"]


def test_code_after_return_is_removed():
    fn = compile_optimized("int f(int x) { if (x > 0) { return 1; } else { return 2; } println(x); }")["f"]
    ops = [op for op, _ in fn["code"]]
    assert "PRINTLN" not in ops and "JUMP" not in ops


def test_jumps_go_straight_to_the_end():
    code = compile_optimized(
        "void f(int x) { if (x > 0) { if (x > 5) { println(1); } else { println(2); } } else { println(3); } }"
    )["f"]["code"]
    for target in jump_targets(code):
        assert target >= len(code) or code[target][0] != "JUMP", code


def test_small_function_is_inlined():
    bc = compile_optimized("int sq(int x) { return x * x; } int g(int y) { return sq(y) + 1; } println(g(3));")
    assert not any(op == "CALL" for op, _ in bc["g"]["code"])
    # g itself is then small and makes no calls, so <main> gets it too, and
    # with known arguments everything is folded.
    assert [op for op, _ in bc["<main>"]["code"]] == ["LOAD_CONST", "PRINTLN", "HALT"]
    assert bc["<main>"]["code"][0][1][1] == 10


def test_line_table_points_at_failing_code():
    source = "int f(int a, int b) {\n    return a / b;\n}\nint n = 0;\nprintln(f(1, n));\n"
    bc = compile_source(source)
    assert bc["f"]["lines"] == [[0, 2, 12, 5, {"zero": [2, 16, 1, "b"]}]], bc["f"]["lines"]
    main = bc["<main>"]
    calls = [pc for pc, (op, _) in enumerate(main["code"]) if op == "CALL"]
    assert [entry[:4] for entry in main["lines"]] == [[calls[0], 5, 9, 7]], main["lines"]
    # Only instructions that can fail are in the table.
    lines = {entry[0] for entry in main["lines"]}
    assert all(main["code"][pc][0] in ("CALL",) for pc in lines)


def test_line_table_survives_inlining():
    source = "int f(int a, int b) {\n    return a / b;\n}\nint n = 0;\nprintln(f(1, n));\n"
    main = compile_optimized(source)["<main>"]
    divisions = [pc for pc, (op, _) in enumerate(main["code"]) if op.startswith("DIV")]
    assert len(divisions) == 1, main["code"]
    entry = [e for e in main["lines"] if e[0] == divisions[0]][0]
    # The division's own place, and the call it was inlined through.
    assert entry == [divisions[0], 2, 12, 5, {"zero": [2, 16, 1, "b"], "inlined": [["<main>", 5, 9, 7]]}], entry


def test_line_table_for_updates_and_literals():
    bc = compile_optimized("int s = 0;\nfor (int i = 0; i < 9; i++) {\n    s += i;\n    s++;\n}\nint x = 9223372036854775808;\n")
    places = sorted(tuple(e[1:4]) for e in bc["<main>"]["lines"])
    assert places == [(2, 24, 3), (3, 5, 7), (4, 5, 3), (6, 9, 19)], places


def test_import_zen_prints_once():
    bc = compile_source("import gexo.zen;\nprintln(1);\nimport gexo.zen;\n")
    code = bc["<main>"]["code"]
    texts = [arg[1] for op, arg in code if op == "LOAD_CONST" and isinstance(arg[1], str)]
    assert len(texts) == 1 and texts[0].startswith("The Zen of Gexo\n\nTypes are decided once.\n")
    assert texts[0].endswith("Every program starts with hello.\n")
    assert [op for op, _ in code].count("PRINT") == 1


def test_recursion_is_not_inlined():
    bc = compile_optimized("int f(int n) { if (n < 1) { return 0; } return f(n - 1) + 1; } println(f(5));")
    assert any(op == "CALL" for op, _ in bc["f"]["code"])
    assert any(op == "CALL" for op, _ in bc["<main>"]["code"])


def test_no_inlining_into_recursive_function():
    # rec can be any depth deep, so its call to show may be the one that
    # goes past the limit: it must stay a call.
    bc = compile_optimized("void show(int n) { println(n); } void rec(int n) { show(n); rec(n + 1); } rec(0);")
    assert ("CALL", ["show", 1, 1, None]) in bc["rec"]["code"]


def test_inlined_global_access_in_main_uses_registers():
    bc = compile_optimized("int g = 1; void bump() { g = g + 1; } bump(); println(g);")
    ops = [op for op, _ in bc["<main>"]["code"]]
    assert "CALL" not in ops and "GET_GLOBAL" not in ops and "SET_GLOBAL" not in ops


def test_optimized_registers_cover_every_instruction():
    for path in ("examples/hello.gx", "examples/stress_test.gx"):
        with open(os.path.join(ROOT_DIR, path)) as f:
            bc = compile_optimized(f.read())
        for name, fn in bc.items():
            for r in registers_used(fn):
                assert r is None or r < fn["registers"], (name, r)
            assert all(t <= len(fn["code"]) for t in jump_targets(fn["code"])), name


def test_break_and_continue_targets():
    # while: break goes past the test, continue to the test.
    code = compile_source("int i = 0; while (i < 9) { i++; if (i == 2) { continue; } if (i == 5) { break; } }")["<main>"]["code"]
    jumps = [arg for op, arg in code if op == "JUMP"]
    test = jumps[0]  # the first JUMP goes to the test at the bottom
    assert code[test][0] == "JUMP_IF_LT_INT_K", code
    assert jumps[1:] == [test, len(code) - 1], code  # continue, break (to HALT)


def test_continue_in_for_runs_the_update():
    # Not a counting loop (the update is `i += 2`): continue jumps to the update.
    code = compile_source("for (int i = 0; i < 9; i += 2) { if (i == 4) { continue; } println(i); }")["<main>"]["code"]
    update = [pc for pc, (op, arg) in enumerate(code) if op == "ADD_INT_K" and arg[1] == arg[0]]
    continues = [arg for op, arg in code if op == "JUMP"][1:]
    assert continues == update, code
    # A counting loop: continue jumps to the INC_JUMP instruction.
    code = compile_source("for (int i = 0; i < 9; i++) { if (i == 4) { continue; } if (i == 6) { break; } }")["<main>"]["code"]
    inc = [pc for pc, (op, _) in enumerate(code) if op == "INC_JUMP_IF_LT_INT_K"]
    jumps = [arg for op, arg in code if op == "JUMP"]
    assert jumps == [inc[0], inc[0] + 1], code


def test_break_in_nested_loops_leaves_the_inner_one():
    code = compile_optimized("""
        for (int a = 0; a < 3; a++) {
            for (int b = 0; b < 3; b++) { if (b == a) { break; } println(b); }
            println(a);
        }""")["<main>"]["code"]
    # The inner break jumps to `println(a)`, which is right after the inner loop.
    exits = [arg[-1] for op, arg in code if op == "JUMP_IF_EQ_INT"]
    assert len(exits) == 1 and code[exits[0]][0] == "PRINTLN", code


def test_void_function_ending_in_a_loop_with_break_returns():
    fn = compile_optimized("void f(int n) { while (true) { if (n > 3) { break; } n++; } }")["f"]
    assert ("RETURN", None) in fn["code"]
    assert all(t < len(fn["code"]) for t in jump_targets(fn["code"]))


def test_global_constants_are_folded_into_functions():
    bc = compile_optimized("const int MAX = 10;\nint f(int x) { return x * MAX; }\nint g(int x) { for (int i = 0; i < MAX; i++) { x++; } return x; }\nprintln(f(g(1)));")
    assert ("MUL_INT_K", [1, 0, 10]) in bc["f"]["code"], bc["f"]["code"]
    assert any(op == "INC_JUMP_IF_LT_INT_K" and arg[1] == 10 for op, arg in bc["g"]["code"]), bc["g"]["code"]
    assert not any(op == "GET_GLOBAL" for fn in bc.values() for op, _ in fn["code"])
    # A local with the same name is not the constant.
    bc = compile_optimized("const int N = 1;\nint f(int N) { return N + 1; }\nprintln(f(5));")
    assert bc["<main>"]["code"][0] == ("LOAD_CONST", [1, 6]) or ("LOAD_CONST", [2, 6]) in bc["<main>"]["code"], bc


def test_global_constant_has_its_value_from_the_start():
    # Even a constant declared in a function that never runs.
    bc = compile_source("void setup() { global const int LIMIT = 7; }\nint f() { return LIMIT; }\nprintln(f());")
    assert bc["<main>"]["code"][0] == ("LOAD_CONST", [0, 7]), bc["<main>"]["code"]
    assert ("LOAD_CONST", [0, 7]) in bc["f"]["code"], bc["f"]["code"]


def test_char_code():
    bc = compile_source("char c = 'a'; char d = char(int(c) + 1); println(c); string s = \"x\" + d; s = d + s; bool b = c < d;")
    code = bc["<main>"]["code"]
    ops = [op for op, _ in code]
    assert ("LOAD_CONST", [0, 97]) in code  # a char is its code point
    assert "INT_TO_CHAR" in ops and "CHAR_TO_STRING" in ops and "LT_INT" in ops
    # String + char literal: one CONCAT_K with the character as text.
    code = compile_source('string s = "a"; s += \'b\'; s = s + \'\\n\';')["<main>"]["code"]
    assert ("CONCAT_K", [0, 0, "b"]) in code and ("CONCAT_K", [0, 0, "\n"]) in code, code


def test_char_conversions_fold_when_valid():
    code = compile_optimized("println(char(65)); println(char(-1));")["<main>"]["code"]
    assert ("LOAD_CONST", [0, "A"]) in code, code
    # An invalid code stays for the GVM, which stops with the error.
    assert [op for op, _ in code].count("INT_TO_CHAR") == 1, code

CLASS_SOURCE = """
class Point {
    int x;
    int y = 3;
    char c;
    Point next;
    string[] names;
    Point(int x) { this.x = x; }
    int sum() { return x + y; }
    int twice() { return sum() * 2; }
}
class Empty { int n; }
Point p = new Point(1);
println(p.sum());
p.next = null;
Empty e = new Empty();
e.n++;
"""


def test_class_table_and_methods():
    code = compile_source(CLASS_SOURCE)
    assert code.classes == {
        "Point": {"fields": [["x", "int"], ["y", "int"], ["c", "char"], ["next", "Point"], ["names", "string[]"]]},
        "Empty": {"fields": [["n", "int"]]},
    }, code.classes
    assert code["Point.sum"]["params"] == ["this"]
    assert code["Point.new"]["params"] == ["this", "x"]
    assert ("OBJ_GET_INT", [1, 0, "Point", 0]) in [tuple(i) for i in code["Point.sum"]["code"]]
    # Nothing to set up and no constructor: `new Empty()` is just OBJ_NEW.
    assert "Empty.new" not in code
    main = code["<main>"]["code"]
    assert has_op(main, "OBJ_NEW") and has_op(main, "OBJ_NULL") and has_op(main, "OBJ_SET")


def test_constructor_sets_initializers_and_returns_this():
    ctor = compile_source(CLASS_SOURCE)["Point.new"]["code"]
    ops = [op for op, _ in ctor]
    # y = 3 and names = [] first, then the body, then `this` comes back.
    assert ops[-1] == "RETURN" and ctor[-1][1] == 0, ctor
    sets = [arg[2] for op, arg in ctor if op == "OBJ_SET"]
    assert sets == [1, 4, 0], sets


def test_method_calls_check_for_null():
    code = compile_source(CLASS_SOURCE)
    main = code["<main>"]["code"]
    checks = find_ops(main, "OBJ_CHECK")
    calls = find_ops(main, "CALL")
    assert any(arg[0] == "Point.sum" for _, (_, arg) in calls)
    assert checks and checks[0][1][1] == [checks[0][1][1][0], "Point"]
    # A call on `this` needs no check: `this` is never null.
    assert not has_op(code["Point.twice"]["code"], "OBJ_CHECK")


def test_optimized_classes_keep_object_instructions():
    code = compile_optimized(CLASS_SOURCE)
    assert code.classes["Point"]["fields"][0] == ["x", "int"]
    all_ops = {op for fn in code.values() for op, _ in fn["code"]}
    assert {"OBJ_NEW", "OBJ_GET_INT", "OBJ_SET"} <= all_ops, all_ops


# ---- Python imports ----

PY_SOURCE = """import py.math;
float half(float x) { return float(math.sqrt(x)) / 2.0; }
float r = math.sqrt(2.0);
py p = math.pi;
int f = int(p);
string s = p;
math.floor(1.5);
for (py x : math.e.as_integer_ratio()) { println(x); }
println(half(4.0));
println(p == 3);
"""


def test_python_instructions():
    code = compile_source(PY_SOURCE)
    main = code["<main>"]["code"]
    assert ("PY_IMPORT", [0, "math"]) in [tuple(i) for i in main], main
    # `float r = math.sqrt(2.0)`: the conversion is part of the call.
    calls = [arg for op, arg in main if op == "PY_CALL_METHOD"]
    assert any(arg[2] == "sqrt" and arg[3][0][1] == "float" and arg[4] == "float" for arg in calls), calls
    # A call as a statement keeps no result.
    assert any(arg[0] is None and arg[2] == "floor" for arg in calls), calls
    assert has_op(main, "PY_GETATTR") and has_op(main, "PY_LIST") and has_op(main, "PY_LEN")
    assert has_op(main, "PY_EQ") and has_op(main, "PY_FROM") and has_op(main, "PY_GETITEM")
    to = [arg for op, arg in main if op == "PY_TO"]
    assert {arg[2] for arg in to} == {"int", "string"}, to
    assert code.python is not None and code.python["path"], code.python


def test_python_optimized_and_inlined():
    code = compile_optimized(PY_SOURCE)
    main = code["<main>"]["code"]
    # half() is small: inlined, with its Python call.
    assert not has_op(main, "CALL"), main
    sqrt_calls = [arg for op, arg in main if op == "PY_CALL_METHOD" and arg[2] == "sqrt"]
    assert len(sqrt_calls) == 2, main
    # Optimized code names only registers it has.
    count = code["<main>"]["registers"]
    from compiler.codegen_py import py_reads
    for op, arg in main:
        if op.startswith("PY_"):
            assert all(0 <= r < count for r in py_reads(op, arg)), (op, arg)
            assert arg[0] is None or 0 <= arg[0] < count, (op, arg)


def test_no_python_section_without_python_imports():
    import json
    from gexo import BYTECODE_VERSION, bytecode_document
    code = compile_source("println(1);")
    assert getattr(code, "python", None) is None
    document = json.loads(json.dumps(bytecode_document(code)))
    assert "python" not in document and BYTECODE_VERSION == 7
    document = bytecode_document(compile_source(PY_SOURCE))
    assert set(document["python"]) == {"lib", "home", "executable", "version", "path", "site"}


if __name__ == "__main__":
    check("python: instructions", test_python_instructions)
    check("python: optimizer and inlining", test_python_optimized_and_inlined)
    check("python: bytecode section only when used", test_no_python_section_without_python_imports)


if __name__ == "__main__":
    check("break and continue jump to the end and the test", test_break_and_continue_targets)
    check("continue in a for-loop runs the update", test_continue_in_for_runs_the_update)
    check("break leaves only the innermost loop", test_break_in_nested_loops_leaves_the_inner_one)
    check("void function ending in a loop with break returns", test_void_function_ending_in_a_loop_with_break_returns)
    check("global constants are folded into functions", test_global_constants_are_folded_into_functions)
    check("a global constant has its value from the start", test_global_constant_has_its_value_from_the_start)
    check("chars are code points; conversions and joins", test_char_code)
    check("optimizer: char conversions fold when valid", test_char_conversions_fold_when_valid)


# ---- arrays ----

def test_array_instructions():
    bc = compile_source(
        "int[] xs = [1, 2];\nfloat[][] g = new float[3][];\nstring[] e;\n"
        "xs[0] = xs[1];\nxs.push(3);\nint n = len(xs) + xs.pop();\nbool b = g[0] == g[1];\n"
    )["<main>"]
    code = bc["code"]
    # Globals start as empty arrays (ARR_LIT with no elements).
    assert code[0] == ("ARR_LIT", [0, "int", 0, 0]), code[:4]
    assert code[1] == ("ARR_LIT", [1, "float[]", 1, 0]), code[:4]
    assert code[2] == ("ARR_LIT", [2, "string", 2, 0]), code[:4]
    assert has_op(code, "ARR_NEW") and find_ops(code, "ARR_NEW")[0][1][1][1] == "float[]"
    for op in ("ARR_GET_INT", "ARR_SET", "ARR_PUSH", "ARR_LEN", "ARR_POP_INT", "ARR_GET_ARR", "EQ"):
        assert has_op(code, op), op
    # Failing array instructions are in the line table; ARR_LIT/ARR_LEN cannot fail.
    lines = {entry[0] for entry in bc["lines"]}
    for pc, (op, _) in enumerate(code):
        if op in ("ARR_NEW", "ARR_GET_INT", "ARR_SET", "ARR_PUSH", "ARR_POP_INT", "ARR_GET_ARR"):
            assert pc in lines, (pc, op)


def test_array_literal_elements_are_consecutive():
    code = compile_source("int a = 4;\nint[] xs = [a, a + 1, 6];")["<main>"]["code"]
    _, (op, arg) = find_ops(code, "ARR_LIT")[-1]
    first, count = arg[2], arg[3]
    assert count == 3
    loaded = [instr for instr in code if instr[0] in ("MOVE", "ADD_INT_K", "LOAD_CONST")]
    assert {instr[1][0] for instr in loaded[-3:]} == {first, first + 1, first + 2}, code


def test_index_assignment_reads_global_before_call():
    # xs is a global register of <main>; f() may replace it, so xs is copied first.
    code = compile_source("global int[] xs = [1];\nint f() { xs = [2]; return 0; }\nxs[f()] = 5;\n")["<main>"]["code"]
    moves = find_ops(code, "MOVE")
    calls = find_ops(code, "CALL")
    sets = find_ops(code, "ARR_SET")
    assert moves and moves[0][1][1][1] == 0 and moves[0][0] < calls[0][0], code
    assert sets[0][1][1][0] == moves[0][1][1][0], code


def test_optimizer_keeps_array_aliasing():
    # b is a copy of a; both name one array. Copy propagation may read a for
    # b, but the element write must stay and be seen through both names.
    bc = compile_optimized(
        "int[] a = [1];\nint[] b = a;\nb[0] = 7;\nprintln(a[0]);\nint[] c = new int[2];\nc.push(1);\n"
    )["<main>"]["code"]
    sets = find_ops(bc, "ARR_SET")
    gets = find_ops(bc, "ARR_GET_INT")
    assert sets and gets and sets[0][0] < gets[0][0], bc
    # push on an array nobody reads is kept (it can fail, and it changes the array).
    assert has_op(bc, "ARR_PUSH"), bc
    # An unused ARR_LIT can go (it cannot fail).
    unused = compile_optimized("void f() { int[] t = [1, 2]; }\nf();")
    assert not any(op == "ARR_LIT" for fn in unused.values() for op, _ in fn["code"]), unused


def test_inlining_with_arrays():
    bc = compile_optimized(
        "int first(int[] t) { return t[0]; }\nvoid put(int[] t, int v) { t[0] = v; }\n"
        "int[] a = [1];\nput(a, 5);\nprintln(first(a));\n"
    )["<main>"]["code"]
    assert not has_op(bc, "CALL"), bc
    assert has_op(bc, "ARR_SET") and has_op(bc, "ARR_GET_INT"), bc


def test_for_each_shape():
    code = compile_source("int[] xs = [1];\nfor (int x : xs) { println(x); }")["<main>"]["code"]
    ops = [op for op, _ in code]
    assert "ARR_LEN" in ops and "JUMP_IF_LT_INT" in ops and "ARR_GET_INT" in ops, ops
    loop = find_ops(code, "JUMP_IF_LT_INT")[0]
    get = find_ops(code, "ARR_GET_INT")[0]
    assert loop[1][1][2] == get[0], code


def test_for_each_break_and_continue():
    # continue goes to the index step (ADD_INT_K), break past the loop.
    code = compile_source("int[] xs = [1, 2];\nfor (int x : xs) { if (x == 1) { continue; } if (x == 2) { break; } }"
                          "\nprintln(0);")["<main>"]["code"]
    step = [pc for pc, (op, arg) in enumerate(code) if op == "ADD_INT_K"]
    loop = find_ops(code, "JUMP_IF_LT_INT")[0][0]
    jumps = [arg for op, arg in code if op == "JUMP"][1:]
    assert jumps == [step[0], loop + 1], code
    assert code[loop + 1][0] == "LOAD_CONST", code


def test_char_arrays_are_int_arrays():
    code = compile_source("char[] cs = ['a'];\nchar[][] g = new char[2][];\ncs.push('b');\nprintln(cs);")["<main>"]["code"]
    kinds = [arg[1] for op, arg in code if op in ("ARR_LIT", "ARR_NEW")]
    assert kinds and all(kind in ("int", "int[]") for kind in kinds), code
    # Printing builds the text `['a', 'b']` with CHAR_TO_STRING.
    assert any(op == "CHAR_TO_STRING" for op, _ in code), code


def test_array_registers_in_range():
    source = open(os.path.join(ROOT_DIR, "gvm", "tests", "programs", "arrays.gx")).read()
    for bc in (compile_source(source), compile_optimized(source)):
        for name, fn in bc.items():
            for op, arg in fn["code"]:
                if op == "ARR_LIT":
                    regs = [arg[0]] + list(range(arg[2], arg[2] + arg[3]))
                elif op == "ARR_NEW":
                    regs = [arg[0], arg[2]]
                elif op.startswith("ARR_"):
                    regs = list(arg)
                else:
                    continue
                assert all(r < fn["registers"] for r in regs), (name, op, arg)
            assert all(t <= len(fn["code"]) for t in jump_targets(fn["code"])), name


def test_c_calls():
    """C functions are called with C_CALL and listed in the bytecode's
    "c_functions" table; unused ones are left out; null is 0."""
    source = ('import c.m;\nimport c.libc;\nextern "m" double cbrt(double x);\n'
              'println(m.cos(1.0));\nlibc.srand(7);\nc.ptr p = null;\nprintln(cbrt(8.0) + m.cos(0.0));\n'
              'c.ptr b = c.box();\nprintln(b == p);\n')
    for bc in (compile_source(source), compile_optimized(source)):
        code = bc["<main>"]["code"]
        calls = [arg for op, arg in code if op == "C_CALL"]
        assert sorted({a[0] for a in calls}) == ["c.libc.srand", "c.m.cos", "cbrt"], calls
        assert all(len(a) == 4 for a in calls)
        # srand returns nothing: no result register.
        assert [a[3] for a in calls if a[0] == "c.libc.srand"] == [None]
        assert any(op == "BUILTIN" and arg[0] == "c.box" for op, arg in code)
        table = bc.c_functions
        assert sorted(table) == ["c.libc.srand", "c.m.cos", "cbrt"], table
        assert table["c.m.cos"]["symbol"] == "cos" and table["c.m.cos"]["library"] == "m"
        assert table["c.m.cos"]["params"] == ["f64"] and table["c.m.cos"]["result"] == "f64"
        assert table["c.libc.srand"]["params"] == ["u32"] and table["c.libc.srand"]["result"] == "void"
        # libc and libm: the GVM knows their files.
        assert table["cbrt"]["files"] == [], table["cbrt"]
    # An unused C call stays: a C function can do anything.
    bc = compile_optimized("import c.libc;\nlibc.abs(-1);\n")
    assert any(op == "C_CALL" for op, _ in bc["<main>"]["code"])
    # No C functions: no table.
    assert compile_source("println(1);").c_functions is None


def test_c_functions_in_the_bytecode_file():
    from gexo import bytecode_document
    doc = bytecode_document(compile_source("import c.m;\nprintln(m.floor(2.5));\n"))
    assert doc["version"] == 7
    assert list(doc["c_functions"]) == ["c.m.floor"]
    assert "c_functions" not in bytecode_document(compile_source("println(1);"))


if __name__ == "__main__":
    check("arrays: instructions and line table", test_array_instructions)
    check("arrays: literal elements are consecutive registers", test_array_literal_elements_are_consecutive)
    check("arrays: xs[f()] = v reads a global xs before the call", test_index_assignment_reads_global_before_call)
    check("arrays: optimizer keeps aliasing and side effects", test_optimizer_keeps_array_aliasing)
    check("arrays: functions using arrays are inlined", test_inlining_with_arrays)
    check("arrays: for-each loop shape", test_for_each_shape)
    check("arrays: registers stay in range", test_array_registers_in_range)
    check("arrays: break and continue in a for-each loop", test_for_each_break_and_continue)
    check("arrays: a char[] is an int array in the GVM", test_char_arrays_are_int_arrays)
    check("2 + 3 generates LOAD_CONST then ADD_INT_K", test_arithmetic)
    check("typed instructions for int, float, string, bool", test_typed_instructions)
    check("a > b becomes b < a", test_greater_is_swapped_less)
    check("if/else jump targets are valid", test_if_else_jump_targets)
    check("while jumps back to the body", test_while_jumps_back)
    check("counting for-loops are one instruction", test_counting_loop_is_one_instruction)
    check("non-void call statement keeps its result in a temporary", test_nonvoid_call_statement_keeps_result_in_temp)
    check("void call statement has no result register", test_void_call_statement_has_no_result)
    check("globals are registers of <main>", test_globals_are_main_registers)
    check("a global read before a call is copied", test_global_read_before_call_is_copied)
    check("every register is below the register count", test_registers_cover_every_instruction)
    check("too big int literal becomes ERROR", test_big_int_literal_is_an_error_instruction)
    check("examples/hello.gx generates", test_hello_gx_generates)
    check("examples/stress_test.gx generates", test_stress_gx_generates)
    check("factorial has expected shape", test_factorial_shape)
    check("println() emits PRINTLN_EMPTY", test_emit_println_empty)
    check("void function gets a RETURN at the end after an if", test_void_function_falls_off_end_after_if)
    check("optimizer: constants are folded", test_constants_are_folded)
    check("optimizer: overflow and division by zero stay for the GVM", test_overflow_and_division_by_zero_are_not_folded)
    check("optimizer: a known operand gives a _K instruction", test_known_operand_uses_constant_instruction)
    check("optimizer: code after return is removed", test_code_after_return_is_removed)
    check("optimizer: no jumps to jumps", test_jumps_go_straight_to_the_end)
    check("optimizer: small functions are inlined", test_small_function_is_inlined)
    check("line table points at failing code", test_line_table_points_at_failing_code)
    check("line table survives inlining", test_line_table_survives_inlining)
    check("line table for updates and literals", test_line_table_for_updates_and_literals)
    check("import gexo.zen prints once", test_import_zen_prints_once)
    check("optimizer: recursion is not inlined", test_recursion_is_not_inlined)
    check("optimizer: nothing is inlined into recursive functions", test_no_inlining_into_recursive_function)
    check("optimizer: inlined globals in <main> are registers", test_inlined_global_access_in_main_uses_registers)
    check("optimizer: registers and jump targets stay in range", test_optimized_registers_cover_every_instruction)

    check("classes: class table and methods", test_class_table_and_methods)
    check("classes: constructor sets initializers and returns this", test_constructor_sets_initializers_and_returns_this)
    check("classes: method calls check for null", test_method_calls_check_for_null)
    check("classes: optimizer keeps object instructions", test_optimized_classes_keep_object_instructions)
    check("C: C_CALL and the c_functions table", test_c_calls)
    check("C: c_functions in the bytecode file", test_c_functions_in_the_bytecode_file)

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed:
        sys.exit(1)
