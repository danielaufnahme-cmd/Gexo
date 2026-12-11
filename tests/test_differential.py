"""Differential test: small Gexo programs must print exactly the same text
as they did on the old stack-machine GVM (bytecode version 3).

The programs are in differential_programs.py. EXPECTED below was recorded by
running them on the old GVM, so a difference means the new GVM changed what a
program does (including its error messages).

    python tests/test_differential.py
"""

import json
import os
import subprocess
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT_DIR, os.path.dirname(os.path.abspath(__file__))):
    if path not in sys.path:
        sys.path.insert(0, path)

from differential_programs import PROGRAMS  # noqa: E402
from gexo import bytecode_document, compile_source, find_gvm  # noqa: E402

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
    'int overflow error': '9223372036854775806\nRuntime error: Integer overflow (the number is too big for an int)\n',
    'int overflow multiply': 'Runtime error: Integer overflow (the number is too big for an int)\n',
    'int overflow negate': 'Runtime error: Integer overflow (the number is too big for an int)\n',
    'int overflow divide': '0\nRuntime error: Integer overflow (the number is too big for an int)\n',
    'division by zero int': '2\nRuntime error: Division by zero\n',
    'modulo by zero int': 'Runtime error: Division by zero\n',
    'division by constant zero': 'before\nRuntime error: Division by zero\n',
    'division by zero float': 'Runtime error: Division by zero\n',
    'division of a constant by zero float': 'Runtime error: Division by zero\n',
    'modulo by zero float': 'Runtime error: Division by zero\n',
    'too deep recursion': 'start\nRuntime error: Maximum call depth exceeded\n',
    'counting loop overflow': 'Runtime error: Integer overflow (the number is too big for an int)\n',
}


def run(source):
    _, _, bytecode = compile_source(source)
    result = subprocess.run(
        [find_gvm(), "-"], input=json.dumps(bytecode_document(bytecode)),
        capture_output=True, text=True,
    )
    return result.stdout


def differences():
    found = []
    for name, source in PROGRAMS:
        got = run(source)
        if got != EXPECTED[name]:
            found.append(f"{name}:\n  expected {EXPECTED[name]!r}\n  got      {got!r}")
    return found


def test_programs_match_old_gvm():
    assert set(EXPECTED) == {name for name, _ in PROGRAMS}
    found = differences()
    assert not found, "\n".join(found)


if __name__ == "__main__":
    found = differences()
    for line in found:
        print("FAIL: " + line)
    print(f"\nResults: {len(PROGRAMS) - len(found)} passed, {len(found)} failed")
    if found:
        sys.exit(1)
