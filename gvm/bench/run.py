"""Times the GVM benchmarks.

    python gvm/bench/run.py                 time the built GVM (best of 3 runs)
    python gvm/bench/run.py --python        also time the plain Python 3 versions
    python gvm/bench/run.py --gvm PATH      time another gvm binary
    python gvm/bench/run.py --runs 5        best of 5 runs
    python gvm/bench/run.py --mode interp   time an engine (GVM_MODE: jit, interp, checked)

Each benchmark is compiled once to a .gxb file in a temporary folder, so the
times are for the GVM alone (no Python compiler start-up). The GVM output must
match the Python output, so the numbers also check that the GVM is right.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from gexo import bytecode_document, compile_source, find_gvm  # noqa: E402

BENCHMARKS = ["fib", "loops", "floats", "strings", "calls", "globals", "arrays", "objects"]


def best_time(command, runs, env=None):
    best = None
    output = None
    for _ in range(runs):
        start = time.perf_counter()
        result = subprocess.run(command, capture_output=True, text=True, env=env)
        elapsed = time.perf_counter() - start
        if result.returncode != 0:
            sys.exit(f"{' '.join(command)} failed:\n{result.stdout}{result.stderr}")
        output = result.stdout
        best = elapsed if best is None else min(best, elapsed)
    return best, output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gvm", default=find_gvm())
    parser.add_argument("--python", action="store_true", help="also time the Python versions")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--mode", default="", help="GVM_MODE for the GVM (default: the JIT if it can)")
    parser.add_argument("names", nargs="*", default=BENCHMARKS)
    args = parser.parse_args()

    print(f"{'benchmark':10} {'gvm (s)':>9} {'python (s)':>11}")
    with tempfile.TemporaryDirectory() as folder:
        for name in args.names:
            with open(os.path.join(HERE, f"{name}.gx")) as f:
                _, _, bytecode = compile_source(f.read())
            gxb = os.path.join(folder, f"{name}.gxb")
            with open(gxb, "w") as f:
                json.dump(bytecode_document(bytecode), f)

            env = dict(os.environ, GVM_MODE=args.mode)
            gvm_time, gvm_out = best_time([args.gvm, gxb], args.runs, env)
            py_text = ""
            if args.python:
                py_time, py_out = best_time([sys.executable, os.path.join(HERE, f"{name}.py")], 1)
                py_text = f"{py_time:11.3f}"
                if py_out != gvm_out:
                    sys.exit(f"{name}: output differs\n gvm:    {gvm_out!r}\n python: {py_out!r}")
            print(f"{name:10} {gvm_time:9.3f} {py_text}", flush=True)


if __name__ == "__main__":
    main()
