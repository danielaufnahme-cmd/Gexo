"""Writes gvm/src/fuzz_seeds.json: real compiler output that the GVM's Rust
tests (`cargo test`) use as the starting point for random bytecode mutations.

Run it again after a change to the compiler or the bytecode format:

    python tests/make_gvm_fuzz_seeds.py
"""

import json
import os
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
)
from gexo import bytecode_document  # noqa: E402

EXTRA = [
    ("strings in functions", """
string twice(string s) { return s + s; }
string build(int n) { string t = ""; for (int i = 0; i < n; i++) { t += "x"; } return t; }
global string last = "";
void keep(string s) { last = s; }
for (int i = 0; i < 4; i++) { keep(twice(build(i))); println(last); }
println(twice("ab") == "abab");
"""),
    ("mixed calls", """
float half(int x) { return x / 2.0; }
bool small(float f) { return f < 3.0; }
int count = 0;
void bump() { count++; }
for (int i = 0; i < 10; i++) { if (small(half(i))) { bump(); } }
println(count);
"""),
]


def compile_program(source, optimize, files=None):
    """`files`: other modules ({"name.gx": source}) next to the program."""
    program = Parser(lex(source)).parse_program()
    with tempfile.TemporaryDirectory() as folder:
        for name, text in (files or {}).items():
            with open(os.path.join(folder, name), "w") as f:
                f.write(text)
        SemanticAnalyzer(os.path.join(folder, "main.gx") if files else None).analyze(program)
        return CodeGenerator(optimize=optimize).generate(program)


def main():
    sources = (PROGRAMS + OPTIMIZER_PROGRAMS + FEATURE_PROGRAMS + EXTRA
               + [(n, src) for n, src, _ in ARRAY_PROGRAMS])
    sources = [(n, src, None) for n, src in sources] + [(n, src, files) for n, src, _, files in MIXED_PROGRAMS + CLASS_PROGRAMS]
    for example in ("hello.gx", "stress_test.gx"):
        with open(os.path.join(ROOT_DIR, "examples", example)) as f:
            sources.append((example, f.read(), None))
    # Both the plain translation and the optimized code.
    seeds = []
    for name, source, files in sources:
        seeds.append({"name": name, "program": bytecode_document(compile_program(source, True, files))})
        seeds.append({"name": name + " (plain)",
                      "program": bytecode_document(compile_program(source, False, files))})
    target = os.path.join(ROOT_DIR, "gvm", "src", "fuzz_seeds.json")
    with open(target, "w") as f:
        json.dump(seeds, f, separators=(",", ":"))
        f.write("\n")
    print(f"Wrote {len(seeds)} programs to {target}")


if __name__ == "__main__":
    main()
