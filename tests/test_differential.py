"""Differential test: small Gexo programs must print exactly the same text
as they did on the old stack-machine GVM (bytecode version 3).

The programs are in differential_programs.py. EXPECTED below was recorded by
running them on the old GVM, so a difference means the new GVM changed what a
program does (including its error messages).

Every program runs eight ways: optimized and plain bytecode
(CodeGenerator(optimize=False)), each on the GVM's fast loop, on its
checked loop (GVM_MODE=checked), as machine code from the JIT
(GVM_MODE=jit) and as a standalone executable (gvm --native-out, what
`gexo build --native` makes). All must print the same. The
ARRAY_PROGRAMS carry their expected output with them. The
OPTIMIZER_PROGRAMS have no recorded output: there the plain bytecode on the
checked loop is the reference. The FEATURE_PROGRAMS (break/continue,
const, char: newer than the old GVM) have outputs checked by hand in
FEATURE_EXPECTED. The MIXED_PROGRAMS (arrays with char, break/continue,
const, the standard library and modules) and the CLASS_PROGRAMS carry
their expected output. The C_PROGRAMS (tests/c_programs.py: C functions
from libc, libm and, where installed, SQLite) do too, and the
C_PY_PROGRAMS use C and Python together.

    python tests/test_differential.py
"""

import json
import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT_DIR, os.path.dirname(os.path.abspath(__file__))):
    if path not in sys.path:
        sys.path.insert(0, path)

from compiler.codegen import CodeGenerator  # noqa: E402
from compiler.lexer import lex  # noqa: E402
from compiler.parser import Parser  # noqa: E402
from compiler.semantic import SemanticAnalyzer  # noqa: E402
from differential_programs import (  # noqa: E402
    ARRAY_PROGRAMS, CLASS_PROGRAMS, FEATURE_PROGRAMS, MIXED_PROGRAMS, OPTIMIZER_PROGRAMS, PROGRAMS,
    PY_PROGRAMS,
)
from gexo import bytecode_document, find_gvm  # noqa: E402
from c_programs import (  # noqa: E402
    C_PROGRAMS, C_PY_PROGRAMS, C_PY_SQLITE_PROGRAMS, SQLITE_PROGRAMS, has_library,
)

if has_library("sqlite3"):
    C_PROGRAMS = C_PROGRAMS + SQLITE_PROGRAMS
    C_PY_PROGRAMS = C_PY_PROGRAMS + C_PY_SQLITE_PROGRAMS
else:
    print("SKIP: the SQLite programs (the C library sqlite3 is not installed)")

EXPECTED = {
    'int maths': '12\n22\n-85\n-3\n2\n-3\n-2\n3\n2\n20\n20\n14\n-14\n68\n68\n4\n1\n-17\n17\n9223372036854775807\n-9223372036854775808\n',
    'float maths': '1.75\n3.25\n-1.875\n-3.3333333333333335\n-0.5\n1.5\n-1.5\n0.0\n0.0\n0.3333333333333333\n2.0\n0.30000000000000004\n-1.5\n4.0\n5.0\n-2.5\n1e+17\n0.0001\n1e-05\n123456789.125\ninf\n-inf\nnan\n',
    'mixed int and float': '7.5\n7.5\n6.5\n3.5\n14.0\n2.0\n1.5\n1.5\n7.0\nfalse\ntrue\ntrue\nfalse\ntrue\n4.0\n2.0\n',
    'comparisons': 'true\nfalse\ntrue\nfalse\nfalse\ntrue\nfalse\ntrue\nfalse\ntrue\ntrue\nfalse\nfalse\ntrue\ntrue\nfalse\ntrue\nfalse\ntrue\ntrue\ntrue\nfalse\ntrue\nfalse\nfalse\ntrue\ntrue\nfalse\n',
    'nan comparisons': 'nan\nfalse\nfalse\nfalse\nfalse\nfalse\ntrue\nnot lt\nnot lt 2\nnot ge\n0\n',
    'logic': 'false\nfalse\ntrue\ntrue\n6\nfalse\n8\nboth\nneither\n13\nfalse\ntrue\ntrue\ntrue\n',
    'strings': 'ababababab\nababababab\nababababab!\nababababab!ababababab!\nxababababab!ababababab!y\ntrue\nno newline\ntab\\there\n',
    'string aliasing in functions': 'ho\nhoho\na;b;\n',
    'globals': '3\n6\n36\n2\n11\n6\n2.5\n',
    'locals shadow globals': '6\n9\n1\n',
    'recursion and nested calls': '6765\n2432902008176640000\n15\n60\n900\n21\n',
    'void functions': 'hi gexo\nsmall\nbig\ndone\n',
    'loops': '45\n35\n46\n646\n2646\n2\n3 2 1 \n6\n2656\n024\n2.0\n',
    'nested loops in a function': '198\n',
    'if chains': 'negative\nzero\nsmall\nlarge\ntrue\ntrue\nfalse\n',
    'defaults and compound assignment': '0\n0.0\n\nfalse\n10\n10.0\nz\n',
    'int overflow error': '9223372036854775806\nRuntime error: integer overflow at line 4, column 9\n',
    'int overflow multiply': 'Runtime error: integer overflow at line 3, column 9\n',
    'int overflow negate': 'Runtime error: integer overflow at line 3, column 9\n',
    'int overflow divide': '0\nRuntime error: integer overflow at line 5, column 9\n',
    'division by zero int': '2\nRuntime error: division by zero at line 4, column 13\n',
    'modulo by zero int': 'Runtime error: division by zero at line 3, column 13\n',
    'division by constant zero': 'before\nRuntime error: division by zero at line 4, column 13\n',
    'division by zero float': 'Runtime error: division by zero at line 3, column 15\n',
    'division of a constant by zero float': 'Runtime error: division by zero at line 3, column 15\n',
    'modulo by zero float': 'Runtime error: division by zero at line 3, column 15\n',
    'too deep recursion': 'start\nRuntime error: maximum call depth exceeded at line 2, column 23\n',
    'counting loop overflow': 'Runtime error: integer overflow at line 3, column 61\n',
}

FEATURE_EXPECTED = {
    'break and continue': '1 2 4 5 7 8 10 \n0246810\n20,16,8,4,\n/0/0/02/023/\n8\n431\n2525\n3\n',
    'constants': '12\n6.0\ngexo:x\n0123\nquiet\n10\n71\n#\n-9223372036854775808\n',
    'chars': "a\n'\\\t\n0\n97\n233\n128512\ntrue\nfalse\ntrue\ntrue\ntrue\ntrue\na<a>a!\nACEGI\nf\nλ\n😀!\n14\n",
    'invalid char error': 'A\nRuntime error: invalid character code at line 5, column 9\n',
}


def compile_program(source, optimize, files=None):
    """`files`: other modules ({"name.gx": source}) next to the program."""
    program = Parser(lex(source)).parse_program()
    if not files:
        SemanticAnalyzer().analyze(program)
        return CodeGenerator(optimize=optimize).generate(program)
    with tempfile.TemporaryDirectory() as folder:
        for name, text in files.items():
            with open(os.path.join(folder, name), "w") as f:
                f.write(text)
        SemanticAnalyzer(os.path.join(folder, "main.gx")).analyze(program)
        return CodeGenerator(optimize=optimize).generate(program)


def run(source, optimize=True, mode="fast", files=None):
    """Output of the program. mode "fast" also checks that the GVM can use
    its fast loop (compiler output always can), "jit" that it can compile
    it. "native" builds an executable and runs that."""
    bytecode = json.dumps(bytecode_document(compile_program(source, optimize, files)))
    if mode == "native":
        with tempfile.TemporaryDirectory() as folder:
            exe = os.path.join(folder, "program")
            build = subprocess.run([find_gvm(), "--native-out", exe, "-"], input=bytecode,
                                   capture_output=True, text=True)
            if build.returncode != 0:
                return "build failed: " + build.stdout + build.stderr
            if os.name == "nt":
                exe += ".exe"
            return subprocess.run([exe], capture_output=True, text=True).stdout
    result = subprocess.run(
        [find_gvm(), "-"], input=bytecode,
        capture_output=True, text=True, env=dict(os.environ, GVM_MODE=mode),
    )
    return result.stdout


def run_python_program(source, optimize, mode, files):
    """Like run(), for the PY_PROGRAMS: the program and its .py files stay
    in their folder while it runs (Python finds them there)."""
    with tempfile.TemporaryDirectory() as folder:
        for name, text in (files or {}).items():
            with open(os.path.join(folder, name), "w") as f:
                f.write(text)
        path = os.path.join(folder, "main.gx")
        program = Parser(lex(source)).parse_program()
        SemanticAnalyzer(path).analyze(program)
        bytecode = json.dumps(bytecode_document(CodeGenerator(optimize=optimize).generate(program)))
        if mode == "native":
            exe = os.path.join(folder, "program")
            build = subprocess.run([find_gvm(), "--native-out", exe, "-"], input=bytecode,
                                   capture_output=True, text=True)
            if build.returncode != 0:
                return "build failed: " + build.stdout + build.stderr
            if os.name == "nt":
                exe += ".exe"
            return subprocess.run([exe], capture_output=True, text=True).stdout
        return subprocess.run([find_gvm(), "-"], input=bytecode, capture_output=True, text=True,
                              env=dict(os.environ, GVM_MODE=mode)).stdout


WAYS = [(True, "fast"), (True, "checked"), (False, "fast"), (False, "checked"),
        (True, "jit"), (False, "jit"), (True, "native"), (False, "native")]


def differences():
    found = []
    for name, source in PROGRAMS:
        for optimize, mode in WAYS:
            got = run(source, optimize, mode)
            if got != EXPECTED[name]:
                found.append(f"{name} (optimize={optimize}, {mode}):\n"
                             f"  expected {EXPECTED[name]!r}\n  got      {got!r}")
    for name, source in FEATURE_PROGRAMS:
        for optimize, mode in WAYS:
            got = run(source, optimize, mode)
            if got != FEATURE_EXPECTED[name]:
                found.append(f"{name} (optimize={optimize}, {mode}):\n"
                             f"  expected {FEATURE_EXPECTED[name]!r}\n  got      {got!r}")
    for name, source in OPTIMIZER_PROGRAMS:
        reference = run(source, False, "checked")
        for optimize, mode in WAYS:
            if (optimize, mode) == (False, "checked"):
                continue
            got = run(source, optimize, mode)
            if got != reference:
                found.append(f"{name} (optimize={optimize}, {mode}):\n"
                             f"  expected {reference!r}\n  got      {got!r}")
    for name, source, expected, files in ([(n, s, e, None) for n, s, e in ARRAY_PROGRAMS]
                                          + MIXED_PROGRAMS + CLASS_PROGRAMS + C_PROGRAMS):
        for optimize, mode in WAYS:
            got = run(source, optimize, mode, files)
            if got != expected:
                found.append(f"{name} (optimize={optimize}, {mode}):\n"
                             f"  expected {expected!r}\n  got      {got!r}")
    for name, source, expected, files in PY_PROGRAMS + C_PY_PROGRAMS:
        for optimize, mode in WAYS:
            got = run_python_program(source, optimize, mode, files)
            if got != expected:
                found.append(f"{name} (optimize={optimize}, {mode}):\n"
                             f"  expected {expected!r}\n  got      {got!r}")
    return found


def test_programs_match_old_gvm():
    assert set(EXPECTED) == {name for name, _ in PROGRAMS}
    assert set(FEATURE_EXPECTED) == {name for name, _ in FEATURE_PROGRAMS}
    found = differences()
    assert not found, "\n".join(found)


if __name__ == "__main__":
    found = differences()
    for line in found:
        print("FAIL: " + line)
    total = ((len(PROGRAMS) + len(FEATURE_PROGRAMS) + len(ARRAY_PROGRAMS) + len(MIXED_PROGRAMS)
              + len(CLASS_PROGRAMS) + len(PY_PROGRAMS)
              + len(C_PROGRAMS) + len(C_PY_PROGRAMS)) * len(WAYS)
             + len(OPTIMIZER_PROGRAMS) * (len(WAYS) - 1))
    print(f"\nResults: {total - len(found)} passed, {len(found)} failed")
    if found:
        sys.exit(1)
