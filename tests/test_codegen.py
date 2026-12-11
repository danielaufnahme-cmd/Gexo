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
    gen = CodeGenerator()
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
    assert ("ERROR", "Integer overflow (the number is too big for an int)") in code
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

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed:
        sys.exit(1)
