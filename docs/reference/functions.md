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
Semantic error: Function 'add' expects 2 argument(s), but got 1 at line 4, column 9
```

```java
float half(float x) {
    return x / 2.0;
}
println(half(5));
```

```text
Semantic error: Function 'half' expects FLOAT_TYPE, but got INT_TYPE at line 4, column 14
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
Semantic error: Void function 'nothing' cannot be used as a value at line 3, column 9
```

```java
void f() {
    return 1;
}
```

```text
Semantic error: A void function cannot return a value at line 2, column 5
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
Semantic error: Function 'bad' must return a value on all paths at line 1, column 1
```

An `if` with `else` where both branches return counts as returning on all paths. A `while` loop does not, even `while (true)`, so put a `return` after the loop.

The returned value must match the declared type exactly:

```java
float f() {
    return 1;
}
```

```text
Semantic error: Return type mismatch: expected FLOAT_TYPE, but got INT_TYPE at line 2, column 5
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
Runtime error: Maximum call depth exceeded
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
Semantic error: Nested functions are not allowed at line 2, column 5
```

## Top-level code

Statements outside any function run in order, from top to bottom. That is where a Geonex program starts. See [Globals and scope](globals-and-scope.md).

Next: [Globals and scope](globals-and-scope.md)
