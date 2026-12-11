# Roadmap and limits

What the `0.1.0-alpha` cannot do yet, and what comes next.

Geonex is a hobby project and the alpha is early. Everything on this page can change. The detailed plan is in [`ROADMAP.md`](../ROADMAP.md) and the history is in [`CHANGELOG.md`](../CHANGELOG.md).

## Not in the alpha

| Feature | State |
|---|---|
| Imports (`import math;`) | planned, not implemented |
| Arrays and collections | planned |
| `const` | planned |
| `char` type | planned |
| Classes and objects | planned, keyword not chosen |
| Standard library (math, strings, files) | planned |
| Reading input from the user | not available |
| `break` and `continue` | not available |
| Escape sequences in strings (`\n`, `\"`) | not available |
| Comparing strings with `<` and `>` | not available |
| Mixed `int`/`float` assignment (`float f = 2;`) | an error, by design for now |
| Garbage collector | not needed yet, because Python manages memory |
| A GVM written in C or Rust | planned |
| Self-hosting (Geonex compiler written in Geonex) | long-term goal |

## Current limits

These behave in ways you should know about.

- **Integers have no fixed size.** They are Python integers, so they do not overflow.
- **No exponent floats.** `1e3` and `.5` are not valid numbers.
- **One error at a time.** Compilation stops at the first error.
- **Names must be declared before use** in the source text, including `global` variables.
- **Braces are required** on `if`, `else`, `while` and `for`. A bare `{ }` block is not a statement.
- **No printing of several values** in one `print` call.
- **Only 1000 nested calls.** Deeper recursion is a runtime error.
- **Speed.** The GVM is a Python program, so it is slow. A faster VM is on the roadmap.
- **`.gnxb` files are not checked again.** Do not run untrusted ones.

## Where Geonex is going

The language aims to combine the readability of Python with the structure of Java and C++. Planned steps, roughly in order:

1. Imports and modules, including Geonex files, data files and Python modules.
2. A standard library.
3. Arrays, `const`, `char` and classes.
4. A faster GVM in C or Rust, with a garbage collector.
5. Better tooling: a formatter, a project system, editor support.
6. Self-hosting.

Follow [`ROADMAP.md`](../ROADMAP.md) for the current state.

Next: back to the [documentation home](README.md)
