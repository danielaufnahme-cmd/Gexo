# Gexo Language Specification

## Overview

Gexo is a statically typed programming language designed to be
readable and easier to use than C++ and Java while still providing
strong performance.

Gexo programs are compiled into Gexo bytecode and executed by
the Gexo Virtual Machine (GVM).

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

The current compiler and GVM are written in Python.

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
