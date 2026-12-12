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


if __name__ == "__main__":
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
    check("break and continue jump to the end and the test", test_break_and_continue_targets)
    check("continue in a for-loop runs the update", test_continue_in_for_runs_the_update)
    check("break leaves only the innermost loop", test_break_in_nested_loops_leaves_the_inner_one)
    check("void function ending in a loop with break returns", test_void_function_ending_in_a_loop_with_break_returns)

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed:
        sys.exit(1)
