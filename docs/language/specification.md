# Gexo Language Specification

## Overview

Gexo is a statically typed programming language designed to be
readable and easier to use than C++ and Java while still providing
strong performance.

Gexo programs are compiled into Gexo bytecode and executed by
the Gexo Virtual Machine (GVM).

The current version is 0.0.1 (alpha). Not part of the language yet:
arrays, classes, a standard library, imports (only `import gexo.zen;`),
`break` / `continue`, `char` and `const`.

## Execution Model

Gexo source
    ↓
Compiler
    ↓
Gexo bytecode
    ↓
GVM
    ↓
Operating system

The compiler is written in Python and optimizes the bytecode. The GVM is written in Rust (a typed register machine); by default it runs the program as machine code (a Cranelift JIT) and falls back to an interpreter. `gexo build --native` makes a standalone executable. See `docs/how-it-works.md` and `docs/language/bytecode.md`.

## Variables

int age = 14;
string name = "Daniel";
float height = 1.80;
bool isFlying = true;

## Printing

print("Hello");
println("Hello");

## Conditions

if (condition) {
    // code
} else {
    // code
}

## Loops

for (int i = 0; i < 10; i++) {
    println(i);
}

while (condition) {
    // code
}

## Functions

int add(int a, int b) {
    return a + b;
}
