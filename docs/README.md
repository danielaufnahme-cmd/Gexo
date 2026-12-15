# Gexo documentation

Official documentation for the Gexo programming language, version `0.0.15` (alpha).

Gexo is a statically typed hobby language with a simple, readable syntax. Programs are compiled to bytecode and run on the Gexo Virtual Machine (GVM). The compiler is written in Python and the GVM in Rust. The GVM runs programs as machine code (a JIT), so number-heavy programs are about as fast as Java and C.

Try Gexo in your browser: https://getgexo.dev/playground/ (in progress).

```java
int square(int n) {
    return n * n;
}

for (int i = 1; i <= 3; i++) {
    println(square(i));
}
```

```text
1
4
9
```

## Start here

| Page | What you get |
|---|---|
| [Getting started](getting-started.md) | install, first program, `check`, `build`, `run` |
| [Tutorial](tutorial.md) | a guided tour that builds small programs step by step |
| [Compared to Python, Java and C++](compared-to-other-languages.md) | what is the same and what is different |

## Language reference

One page per topic. Each page is short and has examples with real output.

| Page | Topic |
|---|---|
| [Types and values](reference/types-and-values.md) | `int`, `float`, `string`, `bool`, `char`, literals, defaults |
| [Variables](reference/variables.md) | declaring, assigning, `+=`, `++` |
| [Operators](reference/operators.md) | arithmetic, comparison, logical, precedence |
| [Control flow](reference/control-flow.md) | `if`, `else`, `while`, `for`, `break`, `continue` |
| [Functions](reference/functions.md) | parameters, return types, recursion, `void` |
| [Arrays](reference/arrays.md) | `int[]`, `[1, 2]`, `new int[n]`, `xs[i]`, `len`, `push`, `pop`, for-each |
| [Classes](reference/classes.md) | `class`, fields, constructor, methods, `this`, `new`, `null`, printing objects |
| [Globals and scope](reference/globals-and-scope.md) | blocks, shadowing, `global` |
| [Printing](reference/printing.md) | `print` and `println` |
| [Modules](reference/modules.md) | `import utils;`, `utils.add(1, 2)`, your own files |
| [Standard library](reference/stdlib.md) | `math`, `strings`, `files`, `io` |
| [Python imports](reference/python-imports.md) | `import py.math;`, `import py.numpy as np;`, the `py` type, `gexo pip install` |
| [C libraries](reference/c-imports.md) | `import c.sqlite3;`, `import c.m;`, `extern "lib" ...`, `c.ptr` |
| [Comments](reference/comments.md) | `//` and `/* */` |
| [Errors](reference/errors.md) | syntax, semantic and runtime errors |

## Tools and internals

| Page | What you get |
|---|---|
| [Command line](cli.md) | every `gexo` command and exit code |
| [Releasing](releasing.md) | for the maintainer: how to make a release |
| [Running and debugging](running-and-debugging.md) | running programs, reading errors, finding bugs with `println` |
| [How it works](how-it-works.md) | lexer, parser, semantic analysis, code generation, GVM, the `.gxb` file |
| [Gexo bytecode](language/bytecode.md) | full bytecode instruction list |
| [Roadmap and limits](roadmap-and-limits.md) | what is done, what is not in the alpha yet, and what comes next |

## Conventions

- Code is shown in `java`-highlighted blocks, because GitHub does not highlight Gexo. The code is Gexo, not Java.
- The block after an example, labelled `text`, is the real output of the program.
- Shell commands are in `sh` blocks.
- Every page ends with a `Next:` link.

Next: [Getting started](getting-started.md)
