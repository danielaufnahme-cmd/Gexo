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


def test_arithmetic():
    bc = compile_source("int x = 2 + 3;")
    code = bc["<main>"]["code"]
    # expect PUSH 2, PUSH 3, ADD somewhere
    ops = [c[0] for c in code]
    assert "PUSH" in ops
    assert "ADD" in ops
    # check order: PUSH 2 appears before PUSH 3 appears before ADD
    i2 = ops.index("PUSH")
    # find PUSH 3
    i3 = None
    for i, instr in enumerate(code):
        if instr == ("PUSH", 3):
            i3 = i
            break
    iadd = ops.index("ADD")
    assert i2 is not None and i3 is not None
    assert i2 < i3 < iadd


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
    # There should be a JUMP_IF_FALSE that points into the else body and a JUMP that skips else
    jumps_if_false = find_ops(code, "JUMP_IF_FALSE")
    jumps = find_ops(code, "JUMP")
    assert jumps_if_false, "expected JUMP_IF_FALSE"
    assert jumps, "expected JUMP"
    # all jump targets must be valid indices
    for _, instr in jumps_if_false + jumps:
        target = instr[1]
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
    jumps = find_ops(code, "JUMP")
    jumps_if_false = find_ops(code, "JUMP_IF_FALSE")
    assert jumps_if_false
    # the unconditional JUMP should go backwards (to condition)
    back_jumps = [(i, instr) for i, instr in jumps if instr[1] < i]
    assert back_jumps, "while should have a backward jump"


def test_nonvoid_call_statement_gets_pop():
    bc = compile_source(
        """
        int add(int a, int b) { return a + b; }
        add(1, 2);
        """
    )
    code = bc["<main>"]["code"]
    ops = [c[0] for c in code]
    # CALL should be followed by POP (for statement context)
    call_indices = [i for i, op in enumerate(ops) if op == "CALL"]
    assert call_indices
    # at least one CALL followed by POP
    assert any(i + 1 < len(ops) and ops[i + 1] == "POP" for i in call_indices)


def test_void_call_statement_no_pop():
    bc = compile_source(
        """
        void ping() { println("hi"); }
        ping();
        """
    )
    code = bc["<main>"]["code"]
    ops = [c[0] for c in code]
    call_indices = [i for i, op in enumerate(ops) if op == "CALL"]
    assert call_indices
    # no CALL to ping should be followed by POP
    for i in call_indices:
        instr = code[i]
        if instr[1][0] == "ping":
            assert not (i + 1 < len(ops) and ops[i + 1] == "POP")


def test_hello_gnx_generates():
    path = os.path.join(ROOT_DIR, "examples", "hello.gnx")
    with open(path) as f:
        source = f.read()
    bc = compile_source(source)
    assert "<main>" in bc
    assert "factorial" in bc
    assert "run_demo" in bc
    assert bc["<main>"]["code"][-1][0] == "HALT"


def test_stress_gnx_generates():
    path = os.path.join(ROOT_DIR, "examples", "stress_test.gnx")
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
    assert "CALL" in ops
    assert ("CALL", ("factorial", 1)) in fn["code"]
    assert "LE" in ops


def test_emit_println_empty():
    bc = compile_source("println();")
    code = bc["<main>"]["code"]
    assert ("PRINTLN_EMPTY", None) in code


if __name__ == "__main__":
    check("2 + 3 generates PUSH PUSH ADD", test_arithmetic)
    check("if/else jump targets are valid", test_if_else_jump_targets)
    check("while jumps back to condition", test_while_jumps_back)
    check("non-void call statement gets POP", test_nonvoid_call_statement_gets_pop)
    check("void call statement has no POP", test_void_call_statement_no_pop)
    check("examples/hello.gnx generates", test_hello_gnx_generates)
    check("examples/stress_test.gnx generates", test_stress_gnx_generates)
    check("factorial has expected shape", test_factorial_shape)
    check("println() emits PRINTLN_EMPTY", test_emit_println_empty)

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed:
        sys.exit(1)
