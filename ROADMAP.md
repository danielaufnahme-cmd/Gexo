# Gexo Roadmap

This roadmap describes the planned development of Gexo.

The roadmap may change as the language develops.

## Release Plan

Gexo is mainly a backend language: fast, statically typed, and able to use libraries from other languages. A UI library for desktop apps comes later.

Versions: `0.0.x` is alpha, `0.x` is beta and `1.x` and up is release (each number 0 to 99). The current version is `0.0.15` (alpha).

### Done so far

* [x] Lexer, parser, AST, semantic analysis and type checking
* [x] Compiler with an optimizer: constant folding, inlining of small functions, dead-code removal
* [x] The GVM in Rust, a typed register machine with a load-time verifier (bytecode version 5)
* [x] Machine code with a Cranelift JIT, falling back to a fast interpreter and then a checked one (`GVM_MODE`)
* [x] Native executables: `gexo build --native`
* [x] Rust/Elm-style compile errors, and runtime errors with file, line, column, source line, help and call stack
* [x] Versions, `gexo update`, `gexo get` and the release rules (`0.0.x` alpha, `0.x` beta, `1.x` release)
* [x] The GVM as a library that builds for WebAssembly
* [x] Hidden extras: `import gexo.zen;`, `gexo coffee`, `gexo --origin`
* [x] Online playground at https://getgexo.dev/playground/

### Alpha (now, `0.0.x`)

In this order:

* [x] `break` and `continue`
* [x] Arrays (`int[]`, `new int[n]`, `push`/`pop`/`len`, for-each) with a tracing garbage collector in every GVM engine
* [x] Small standard library: `math`, `strings`, `files`, `io`
* [x] Gexo modules (`import math;`, and your own files: `import utils;`)
* [x] First Python imports (`import py.math;`, `import py.numpy as np;`, `gexo pip install`), see [Python imports plan](#python-imports-plan)
* [x] C imports (`import c.sqlite3;`): Gexo reads the library's header itself; if it is missing, the error gives the install command
* [x] `const` and `char`
* [x] Classes / objects (Java-style: `class`, `new`, `this`, `null`; same garbage collector as arrays)

### Python imports plan

Done in the alpha, as planned below. Still to come: keyword arguments, maths directly on `py` values, and Pyodide in the playground. The GVM stays Rust only; the compiler and tools stay Python.

* `import py.numpy;` loads a real Python module. The GVM embeds CPython (through PyO3) and loads it only when a program has a `py.` import, so programs without one are exactly as fast as before.
* A new type `py` holds a Python value. `int`, `float`, `bool`, `string` and arrays convert automatically at the boundary; number arrays are shared with NumPy without copying.
* If the package is missing, the compiler stops with a clear error and the fix: `gexo pip install numpy`. `gexo pip` installs into the Python that Gexo itself uses, so it works right after installing.
* Works in the JIT and in native executables (they then need Python on the computer). The playground can use Pyodide.
* Speed: Gexo code keeps full JIT speed; each call into Python costs about 0.1 to 0.5 microseconds plus the time Python needs. Big library calls (NumPy, pandas) run as fast as in Python.
* Later: read `.pyi` type hints to give Python functions real Gexo types.

### Beta

* [ ] Concurrency: lightweight tasks (`spawn handle(request);`) and channels, built into the GVM. Done before the HTTP server, so the server does not need a rewrite.
* [ ] HTTP server (`import http;`)
* [ ] JSON (`import json;`)
* [ ] Databases as normal Gexo imports (`import db;`): SQLite first, then Postgres
* [ ] Package manager: `gexo add <name>`, one `gexo.toml` per project
* [ ] MCP server for AI agents (Claude, ChatGPT, Cursor and others): tools to check, run and test Gexo code, look up the docs, and compare a program rewritten into Gexo with the original, so AI can write and translate Gexo code that is proven to work
* [ ] Release pipeline: tests on Linux, macOS and Windows for every push, and ready-made GVM downloads for every version tag (done, not published yet)

### Release (1.0)

* [ ] Stable syntax and standard library
* [ ] UI library for desktop apps (built on a Rust toolkit such as egui)
* [ ] Rust imports
* [ ] JavaScript imports
* [ ] Clear error messages and editor support

### Easter eggs

Three small hidden extras. Each one runs only when someone asks for it on purpose, only prints text, and stays out of the compiler and the GVM core.

* [x] Reserve the `gexo.` name for official modules (the compiler already reserves it); later the package manager refuses to publish any package whose name starts with `gexo.`, so nothing can clash with them
* [x] `import gexo.zen;` prints the Zen of Gexo, a few short principles of the language
* [x] `gexo coffee` prints an ASCII coffee cup and a reminder to take a break
* [x] `gexo --origin` tells how Gexo started, as Geonex in 2026, and how it got its name
* [x] A test for each one, to prove it works and that normal programs are not affected

## Phase 1 — Lexer

* [x] Create lexer
* [x] Create token system
* [x] Add keywords
* [x] Add operators
* [x] Add punctuation
* [x] Add identifiers
* [x] Add integers
* [x] Add floats
* [x] Add strings
* [x] Add booleans
* [x] Add line and column tracking
* [x] Add basic lexer error handling
* [x] Add `//` and `/* */` comments
* [x] Add `&&`, `||` and `!` operators
* [x] Remove the `and`, `or` and `not` keywords (Gexo uses `&&`, `||`, `!`)
* [x] Add the `void` keyword
* [x] Add the `global` keyword
* [x] Add the `import` keyword
* [x] Stop the lexer from reading `examples/hello.gx` when it is imported

## Phase 2 — Parser

* [x] Create parser
* [x] Parse type declarations
* [x] Parse variable names
* [x] Parse assignment operator
* [x] Parse integer values
* [x] Parse float values
* [x] Parse string values
* [x] Parse boolean values
* [x] Parse semicolons
* [x] Parse expressions
* [x] Parse arithmetic operators
* [x] Parse comparison operators
* [x] Parse logical operators
* [x] Parse `!`
* [x] Parse assignments (`x = 10;`)
* [x] Parse variable declarations without a value (`int x;`)
* [x] Parse compound assignments as statements (`y += 5;`)
* [x] Parse `++` / `--` as statements (`y++;`)
* [x] Parse `if`
* [x] Parse `else`
* [x] Parse `else if`
* [x] Parse `while`
* [x] Parse `for`
* [x] Parse `print` / `println`
* [x] Parse function declarations
* [x] Parse function parameters
* [x] Parse explicit function return types (`int`, `float`, `string`, `bool`)
* [x] Parse the `void` return type
* [x] Parse `return` with a value
* [x] Parse `return;` without a value
* [x] Parse function calls as statements (`add(5, 10);`)
* [x] Parse function calls inside expressions (`int x = add(5, 10);`, `println(add(5, 10));`, `return add(5, 10);`)
* [x] Require commas between function arguments
* [x] Parse `global` variable declarations (`global int y = 20;`)
* [x] Parse imports (`import math;`, `import lib.utils;`)
* [ ] Parse data-file and Python imports (`import earnings.json;`, `import py.math;`)
* [x] Improve parser error handling
* [x] Add EOF handling
* [x] Report a syntax error instead of crashing when a file ends right after a type

## Phase 3 — Abstract Syntax Tree

* [x] Create AST architecture
* [x] Create variable declaration nodes
* [x] Create literal nodes
* [x] Create identifier nodes
* [x] Create binary expression nodes
* [x] Create unary expression nodes
* [x] Create assignment nodes
* [x] Create conditional nodes
* [x] Create loop nodes
* [x] Create function declaration nodes
* [x] Create function call nodes
* [x] Create return nodes
* [x] Create program/root node

## Phase 4 — Semantic Analysis

* [x] Create semantic analyzer
* [x] Implement symbol tables
* [x] Implement variable scope
* [x] Implement type checking
* [x] Detect undefined variables
* [x] Detect invalid assignments (a variable keeps its declared type: `int x = 5; x = "hello";` is an error)
* [x] Require `bool` conditions in `if`, `while` and `for` (no truthiness)
* [x] Check function arguments
* [x] Check function return types
* [x] Check that non-void functions return a value
* [x] Allow `return;` only in `void` functions
* [x] Implement `global` variables
* [x] Detect invalid operations
* [x] Improve semantic error messages

## Phase 5 — Execution

* [x] Decide final execution architecture
* [x] GVM in Rust (typed register machine, bytecode version 5, load-time verifier)
* [x] Optimizer in the compiler (constant folding, inlining, dead code)
* [x] Machine code with a Cranelift JIT, interpreter fallbacks
* [x] Standalone executables (`gexo build --native`)
* [x] Runtime errors with file, line, column, help and call stack
* [x] Design Gexo runtime
* [x] Design memory management (strings are freed automatically; arrays and objects use a tracing mark-and-sweep garbage collector)
* [x] Implement runtime values
* [x] Implement execution of expressions
* [x] Implement execution of statements
* [x] Implement function execution
* [x] Implement standard runtime functionality
* [x] Import Gexo modules (`import math;` finds `math.gx`)
* [ ] Import data files (`import earnings.json;`)
* [x] Import Python modules through the `py` namespace (`import py.math;`)

## Phase 6 — Standard Library

* [x] Create standard library structure (`std/*.gx`)
* [x] String utilities
* [x] Math utilities
* [x] File handling
* [x] Input/output
* [x] Collections (arrays)
* [ ] Useful system functionality

## Phase 7 — Tooling

* [x] Gexo command-line interface (`check`, `build`, `build --native`, `run`, `update`, `get`, `version`, `help`)
* [x] Versions and updating (`gexo update`, `gexo get`)
* [ ] Gexo formatter
* [x] Better error messages (Rust/Elm style, with carets and help)
* [x] Online playground
* [ ] Project/package system
* [ ] Documentation tooling
* [ ] Testing framework
* [ ] Language server
* [ ] Editor integration

## Phase 8 — Cross-Platform Support

* [x] Linux
* [ ] macOS (install script exists)
* [ ] Windows (install script exists)

## Phase 9 — Self-Hosting

* [ ] Implement more Gexo tooling in Gexo
* [ ] Implement Gexo standard library in Gexo where practical
* [ ] Begin implementing compiler/runtime components in Gexo
* [ ] Build Gexo using Gexo
* [ ] Reduce dependence on the original implementation

## Phase 10 — Stable Release

* [ ] Finalize language specification
* [ ] Stabilize syntax
* [ ] Stabilize standard library
* [ ] Complete documentation
* [ ] Comprehensive test suite
* [ ] Performance testing
* [ ] Security review
* [ ] Release candidate
* [ ] Gexo 1.0

## Future Language Features

Planned, but intentionally not part of the language yet:

* [x] `const`
* [x] Arrays
* [x] `char`
* [x] Objects / classes
* [ ] More data-file formats for imports
* [ ] Interoperability with languages other than Python

## Open Design Decisions

These need a decision before they can be implemented:

* Whether `global` declarations and imports may appear only at the top of a file or anywhere
* How `import a.b;` is told apart: a data file (`earnings.json`) or a nested module
* How Python modules are loaded and called at runtime
