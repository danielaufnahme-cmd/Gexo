# Geonex Roadmap

This roadmap describes the planned development of Geonex.

The roadmap may change as the language develops.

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
* [x] Remove the `and`, `or` and `not` keywords (Geonex uses `&&`, `||`, `!`)
* [x] Add the `void` keyword
* [x] Add the `global` keyword
* [ ] Add the `import` keyword
* [x] Stop the lexer from reading `examples/hello.gnx` when it is imported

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
* [ ] Parse imports (`import math;`, `import earnings.json;`, `import py.math;`)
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
* [x] Design Geonex runtime
* [ ] Design memory management
* [x] Implement runtime values
* [x] Implement execution of expressions
* [x] Implement execution of statements
* [x] Implement function execution
* [ ] Implement standard runtime functionality
* [ ] Import Geonex modules (`import math;` finds `math.gnx`)
* [ ] Import data files (`import earnings.json;`)
* [ ] Import Python modules through the `py` namespace (`import py.math;`)

## Phase 6 — Standard Library

* [ ] Create standard library structure
* [ ] String utilities
* [ ] Math utilities
* [ ] File handling
* [ ] Input/output
* [ ] Collections
* [ ] Useful system functionality

## Phase 7 — Tooling

* [ ] Geonex command-line interface
* [ ] Geonex formatter
* [ ] Better error messages
* [ ] Project/package system
* [ ] Documentation tooling
* [ ] Testing framework
* [ ] Language server
* [ ] Editor integration

## Phase 8 — Cross-Platform Support

* [ ] Linux
* [ ] macOS
* [ ] Windows

## Phase 9 — Self-Hosting

* [ ] Implement more Geonex tooling in Geonex
* [ ] Implement Geonex standard library in Geonex where practical
* [ ] Begin implementing compiler/runtime components in Geonex
* [ ] Build Geonex using Geonex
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
* [ ] Geonex 1.0

## Future Language Features

Planned, but intentionally not part of the language yet:

* [ ] `const`
* [ ] Arrays
* [ ] `char`
* [ ] Objects / classes (keyword not chosen yet)
* [ ] More data-file formats for imports
* [ ] Interoperability with languages other than Python

## Open Design Decisions

These need a decision before they can be implemented:

* Whether `global` declarations and imports may appear only at the top of a file or anywhere
* How `import a.b;` is told apart: a data file (`earnings.json`) or a nested module
* How Python modules are loaded and called at runtime
