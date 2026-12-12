# Roadmap and limits

What Gexo `0.0.1` (alpha) cannot do yet, and what comes next.

Gexo is a hobby project and the alpha is early. Everything on this page can change. The detailed plan is in [`ROADMAP.md`](../ROADMAP.md) and the history is in [`CHANGELOG.md`](../CHANGELOG.md).

## Done

| Feature | State |
|---|---|
| A GVM written in Rust (typed register machine, load-time verifier) | done |
| An optimizer in the compiler (constant folding, inlining, dead code) | done |
| Machine code with a Cranelift JIT, interpreter fallbacks | done |
| Standalone executables (`gexo build --native`) | done |
| Rust/Elm-style compile errors and runtime errors with line, caret, help | done |
| Versions, `gexo update` and `gexo get` | done |
| Online playground: https://getgexo.dev/playground/ | in progress |

## Not in the alpha

| Feature | State |
|---|---|
| Arrays and collections | planned, next |
| `break` and `continue` | planned, next (the compiler says "no `break` statement yet") |
| Standard library (math, strings, files) | planned |
| Imports (`import math;`) | planned. Only the hidden `import gexo.zen;` works; any other import is an error |
| Classes and objects | planned, keyword not chosen |
| `const` | planned |
| `char` type | planned |
| Garbage collector | not needed yet: only numbers, booleans and strings exist, and strings are freed automatically. Comes with arrays and classes |
| Self-hosting (Gexo compiler written in Gexo) | long-term goal |
| Reading input from the user | not available |
| Escape sequences in strings (`\n`, `\"`) | not available |
| Comparing strings with `<` and `>` | not available |
| Mixed `int`/`float` assignment (`float f = 2;`) | an error, by design for now |

## Current limits

These behave in ways you should know about.

- **Integers are 64 bits.** Going past `9223372036854775807` stops the program with an `integer overflow` error.
- **No exponent floats.** `1e3` and `.5` are not valid numbers.
- **One error at a time.** Compilation stops at the first error.
- **Variables must be declared before use** in the source text, including `global` variables. Functions may be called before they are defined.
- **Braces are required** on `if`, `else`, `while` and `for`. A bare `{ }` block is not a statement.
- **No printing of several values** in one `print` call.
- **Only 1000 nested calls.** Deeper recursion is a runtime error (`maximum call depth exceeded`).
- **`.gxb` files are checked when they load**, but they are still only meant for programs you built yourself. A `.gxb` file from another Gexo version is refused.
- **`gexo build --native` needs a C linker**, the same one Rust needs.
- **Speed.** Programs run as machine code and are about as fast as Java and C on number-heavy code. A program the JIT cannot compile runs in the interpreter, which is slower (but still faster than Python). See [Speed](compared-to-other-languages.md#speed).

## Where Gexo is going

The language aims to combine the readability of Python with the structure of Java and C++. Planned steps, roughly in order:

1. `break` and `continue`.
2. Arrays, with a garbage collector in the GVM.
3. A standard library.
4. Imports and modules, including Gexo files, data files and Python modules.
5. `const`, `char` and classes.
6. Better tooling: a formatter, a project system, editor support.
7. Self-hosting.

Follow [`ROADMAP.md`](../ROADMAP.md) for the current state.

Next: back to the [documentation home](README.md)
