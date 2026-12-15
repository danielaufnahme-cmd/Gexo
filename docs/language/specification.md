# Gexo Language Specification

## Overview

Gexo is a statically typed programming language designed to be
readable and easier to use than C++ and Java while still providing
strong performance.

Gexo programs are compiled into Gexo bytecode and executed by
the Gexo Virtual Machine (GVM).

The current version is 0.0.15 (alpha). Not part of the language yet,
for classes: inheritance, interfaces, static members, access
modifiers, generics and overloading.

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
char grade = 'A';
const int MAX = 10;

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
    if (done) { break; }       // leave the loop
    if (skip) { continue; }    // next round
}

## Conversions

int code = int('A');    // 65
char letter = char(66); // 'B'

## Functions

int add(int a, int b) {
    return a + b;
}

## Arrays

int[] scores = [90, 72, 85];
int[] empty = [];
float[] zeros = new float[10];
int[][] grid = new int[3][];
scores[0] = 95;
scores[1] += 3;
scores.push(60);
int last = scores.pop();
println(len(scores));

for (int s : scores) {
    if (s < 0) { continue; }
    println(s);
}

char[] letters = ['g', 'x'];   // prints ['g', 'x']
const int[] LIMITS = [1, 2];   // LIMITS cannot be reassigned; its elements can change

Arrays are references; `==` is true for the same array. See `docs/reference/arrays.md`.

## Classes

class Point {
    int x;                          // starts at 0
    int y = 3;                      // field initializer
    Point next;                     // starts as null
    Point(int x, int y) {           // the constructor (at most one)
        this.x = x;
        this.y = y;
    }
    int sum() { return x + y; }     // bare field names mean this.x, this.y
    void move(int dx) { this.x += dx; }
}

Point p = new Point(1, 2);
println(p.sum());                   // 3
p.x = 5;
p.move(2);
println(p);                         // Point{x: 7, y: 2, next: null}
Point[] ps = [p, new Point(3, 4), null];
Point[] blank = new Point[2];       // [null, null]
p.next = p;                         // cycles are fine (garbage collected)

Rules:

- `class Name { fields, constructor, methods }` only at the top level.
  A class name is a type: variables, globals, parameters, results,
  array elements and fields (including the class's own type).
- Fields start at their zero value (`0`, `0.0`, `false`, `'\0'`, `""`,
  a new empty array, `null`), then the initializers run in order, then
  the constructor's body. Without a constructor, `new Name()` takes no
  arguments. A constructor cannot return a value (`return;` is fine).
- Inside a method or the constructor, `this` is the object; fields and
  methods can be used by their bare names (a local or parameter of the
  same name hides the field). `this` cannot be assigned.
- `null` can be stored wherever a class type is expected and compared
  with `==` / `!=`. A field or method of `null` is the runtime error
  `null object`.
- Objects are references: `==` / `!=` compare identity, and only two
  values of the same class (or `null`) can be compared.
- A module's classes are `module.Name` outside the module:
  `shapes.Circle c = new shapes.Circle(1.0);`.
- Printing shows the class's own name and the fields in order:
  `Point{x: 1, y: 2}`; strings in double quotes, chars in single quotes,
  `null` as `null`, an object inside itself as `Point{...}`.
- `class`, `this` and `null` are keywords.

See `docs/reference/classes.md`.
