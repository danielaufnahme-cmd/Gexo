# Roadmap and limits

What Gexo `0.0.15` (alpha) cannot do yet, and what comes next.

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
| `break` and `continue` | done |
| `const` (constants) | done |
| `char` type (`'a'`, escapes, `int(c)`, `char(n)`) | done |

## Not in the alpha

| Feature | State |
|---|---|
| Arrays | done: `int[]`, `char[]`, `new int[n]`, `push`, `pop`, for-each ([Arrays](reference/arrays.md)). Maps and other collections are planned |
| Standard library (math, strings, files) | done: `math`, `strings`, `files`, `io` ([stdlib](reference/stdlib.md)); split / chars / lines returning arrays are planned |
| Imports (`import math;`) | done: standard modules and your own files ([modules](reference/modules.md)) |
| Python imports (`import py.numpy as np;`) | done in every engine and in executables ([Python imports](reference/python-imports.md)); not yet: math on `py` values, `p[i] = v`, keyword arguments, Python names that are Gexo keywords after a `.`, the playground |
| Classes and objects | done: fields, one constructor, methods, `this`, `null`, objects in arrays and modules ([Classes](reference/classes.md)). Inheritance, interfaces, static members, access modifiers, generics and overloading are planned |
| Garbage collector | done for arrays and objects (tracing, in every engine, cycles included) |
| C libraries (`import c.sqlite3;`, `extern`) | done: numbers, `bool`, strings and pointers, in every engine ([C libraries](reference/c-imports.md)). Callbacks written in Gexo, structs by value and variadic functions are planned |
| Self-hosting (Gexo compiler written in Gexo) | long-term goal |
| Reading input from the user | not available |
| Escape sequences in strings (`\n`, `\"`) | not available (a `char` has them: `'\n'`) |
| Other conversions (`int(2.5)`, `float(n)`, `string(x)`) | not available; only `int(c)` and `char(n)` |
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
- **Classes are simple.** No inheritance or interfaces, no `static` members, no `public`/`private`, no generics, no operator or method overloading, and one constructor per class. A field or method of `null` is a runtime error (`null object`).
- **Only 1000 nested calls.** Deeper recursion is a runtime error (`maximum call depth exceeded`).
- **`.gxb` files are checked when they load**, but they are still only meant for programs you built yourself. A `.gxb` file from another Gexo version is refused.
- **`gexo build --native` needs a C linker**, the same one Rust needs.
- **C libraries are not checked.** A C function that gets a bad pointer crashes the program like a C program. C functions cannot call back into Gexo, take structs by value or a variable number of arguments, and are not available in the playground. Only tested on Linux x86-64 so far; macOS, Windows and ARM64 are expected to work but are not yet tested.
- **Speed.** Programs run as machine code and are about as fast as Java and C on number-heavy code. A program the JIT cannot compile runs in the interpreter, which is slower (but still faster than Python). See [Speed](compared-to-other-languages.md#speed).

## Where Gexo is going

The language aims to combine readability with the structure of Java and C++. Planned steps, roughly in order:

1. Arrays, with a garbage collector in the GVM (done).
2. A standard library (started: `math`, `strings`, `files`, `io`).
3. Imports and modules: Gexo files, Python modules and C libraries (done); data files later.
4. Classes (done); next for classes: inheritance and interfaces, static members, access modifiers.
5. Better tooling: a formatter, a project system, editor support.
6. Self-hosting.

Follow [`ROADMAP.md`](../ROADMAP.md) for the current state.

Next: back to the [documentation home](README.md)
