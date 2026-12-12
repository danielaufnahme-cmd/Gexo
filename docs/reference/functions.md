# Functions

A function is a named, reusable block of code with typed parameters and a return type.

## Defining and calling

```text
returnType name(type param, type param) {
    body
}
```

```java
int add(int a, int b) {
    return a + b;
}

println(add(2, 3));
int total = add(10, 20) + 1;
println(total);
```

```text
5
31
```

- The return type is required. Use `int`, `float`, `string`, `bool` or `void`.
- Every parameter has a type. Parameters are separated by commas.
- A call is `name(arguments)`. It can be used as a statement or inside any expression.
- Arguments are checked: the count and every type must match exactly.

```java
int add(int a, int b) {
    return a + b;
}
println(add(1));
println(add(1, "2"));
```

```text
error: `add` expects 2 arguments, but 1 was given
 --> prog.gx:4:9
  |
4 | println(add(1));
  |         ^^^^^^ 1 given here
  |
note: `add` is defined here
 --> prog.gx:1:1
  |
1 | int add(int a, int b) {
  | ---------------------
  |
help: call it like `add(a, b)`
```

```java
float half(float x) {
    return x / 2.0;
}
println(half(5));
```

```text
error: mismatched types: `half` expects a float for `x`, but got an int
 --> prog.gx:4:14
  |
4 | println(half(5));
  |              ^ this is an int
  |
note: parameter `x` is declared as float here
 --> prog.gx:1:18
  |
1 | float half(float x) {
  |                  -
  |
help: write `5.0` to make it a float
```

An `int` is not accepted where a `float` is expected. Pass `5.0`.

## void functions

A `void` function returns no value. It may end with `return;` to leave early. A `void` call can only be used as a statement.

```java
void greet(string name) {
    if (name == "") {
        println("Hello, stranger");
        return;
    }
    println("Hello, " + name);
}

greet("Ada");
greet("");
```

```text
Hello, Ada
Hello, stranger
```

```java
void nothing() {
}
int x = nothing();
```

```text
error: `nothing` returns nothing (void), so it cannot be used as a value
 --> prog.gx:3:9
  |
3 | int x = nothing();
  |         ^^^^^^^^^ this call has no value
  |
note: `nothing` is defined here
 --> prog.gx:1:1
  |
1 | void nothing() {
  | --------------
  |
help: call it as a statement on its own line: `nothing();`, or give the function a return type
```

```java
void f() {
    return 1;
}
```

```text
error: `f` returns nothing (void), so `return` cannot give a value
 --> prog.gx:2:12
  |
2 |     return 1;
  |            ^ remove this value
  |
note: `f` is defined here
 --> prog.gx:1:1
  |
1 | void f() {
  | --------
  |
help: write `return;`, or change the return type of `f` to int
```

## Returning values

A function with a return type must return a value of that type on **every path**. The checker rejects a function that can reach its end without returning.

```java
int sign(int n) {
    if (n < 0) {
        return -1;
    }
    if (n > 0) {
        return 1;
    }
    return 0;
}
println(sign(-9));
println(sign(0));
```

```text
-1
0
```

```java
int bad(int n) {
    if (n > 0) {
        return 1;
    }
}
```

```text
error: function `bad` must return a value on all paths
 --> prog.gx:1:5
  |
1 | int bad(int n) {
  |     ^^^ must return an int
  |
note: returns only when this condition is true
 --> prog.gx:2:9
  |
2 |     if (n > 0) {
  |         -----
  |
note: the function can reach its end here without a `return`
 --> prog.gx:5:1
  |
5 | }
  | -
  |
help: this `if` has no `else`, so the function can get past it without returning; add a `return` after it, or an `else` that returns
```

An `if` with `else` where both branches return counts as returning on all paths. A `while` loop does not, even `while (true)`, so put a `return` after the loop.

The returned value must match the declared type exactly:

```java
float f() {
    return 1;
}
```

```text
error: mismatched types: `f` returns a float, but this is an int
 --> prog.gx:2:12
  |
2 |     return 1;
  |            ^ this is an int
  |
note: the return type is set here
 --> prog.gx:1:1
  |
1 | float f() {
  | ---------
  |
help: write `1.0` to make it a float
```

## Order of definition

Functions can be called before the place where they are defined, and they can call each other.

```java
println(double(21));

int double(int n) {
    return n * 2;
}
```

```text
42
```

## Recursion

A function may call itself.

```java
int factorial(int n) {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}

int fib(int n) {
    if (n < 2) {
        return n;
    }
    return fib(n - 1) + fib(n - 2);
}

println(factorial(10));
println(fib(15));
```

```text
3628800
610
```

Recursion that never stops ends with a runtime error at a depth of 1000 calls:

```java
int forever(int n) {
    return forever(n + 1);
}
println(forever(0));
```

```text
error: maximum call depth exceeded
 --> prog.gx:2:12
  |
2 |     return forever(n + 1);
  |            ^^^^^^^^^^^^^^ this call is one too many
  |
help: a function keeps calling itself; check the stop condition of `forever`
note: called from `forever` at prog.gx:2:12 (998 times)
note: called from `main` at prog.gx:4:9
```

## Restrictions

- Nested functions (a function inside a function) are not allowed.
- Two functions cannot have the same name. Overloading does not exist.
- Parameter names in one function must be unique.
- Functions are not values. You cannot store them in variables or pass them as arguments.

```java
void outer() {
    void inner() {
    }
}
```

```text
error: functions cannot be defined inside other functions
 --> prog.gx:2:10
  |
2 |     void inner() {
  |          ^^^^^ nested function
  |
note: inside `outer`, defined here
 --> prog.gx:1:6
  |
1 | void outer() {
  |      -----
  |
help: move `inner` out of `outer`, to the top level of the file
```

## Top-level code

Statements outside any function run in order, from top to bottom. That is where a Gexo program starts. See [Globals and scope](globals-and-scope.md).

Next: [Globals and scope](globals-and-scope.md)
