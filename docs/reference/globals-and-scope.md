# Globals and scope

Scope decides where a name can be used. Gexo scopes follow braces `{ }`.

## Local variables

A variable declared inside a function, `if`, `while` or `for` block is local to that block. It disappears at the closing brace. Function parameters are local to their function.

```java
void f() {
    int local = 1;
    println(local);
}
f();
println(local);
```

```text
error: cannot find variable `local` in this scope
 --> prog.gx:6:9
  |
6 | println(local);
  |         ^^^^^ not found
  |
help: declare it first, for example `int local = 0;`
```

A `for` loop has its own scope for the variable in its initialiser.

## No redeclaring inside a function

Inside a function, a block may not declare a name that is already declared in an outer block of the same function, or in its parameters. This is the same rule as in Java.

```java
void f() {
    int a = 1;
    if (true) {
        int a = 2;
    }
}
```

```text
error: variable `a` is already declared
 --> prog.gx:4:13
  |
4 |         int a = 2;
  |             ^ declared again here
  |
note: first declared here
 --> prog.gx:2:9
  |
2 |     int a = 1;
  |         -
  |
help: a block cannot reuse a name from an outer block of the same function; pick another name
```

Two separate blocks may reuse a name, because neither is inside the other.

```java
void f() {
    for (int i = 0; i < 2; i++) {
        print(i);
    }
    for (int i = 5; i < 7; i++) {
        print(i);
    }
    println();
}
f();
```

```text
0156
```

## Top-level variables

A variable declared outside any function is a **top-level variable**. Functions defined after it can read and change it.

```java
int counter = 0;

void bump() {
    counter++;
}

bump();
bump();
println(counter);
```

```text
2
```

> [!NOTE]
> At the top level, an inner block may re-use the name of a top-level variable. This differs from the rule inside functions and may change.

```java
int a = 1;
if (true) {
    int a = 2;
    println(a);
}
println(a);
```

```text
2
1
```

## A local may share a name with a global

A local variable or parameter inside a function may have the same name as a top-level or `global` variable. Inside the function, the local one wins and the outer one is left unchanged.

```java
global int level = 1;

void f() {
    int level = 99;
    println(level);
}

f();
println(level);
```

```text
99
1
```

## global

`global` declares a variable that lives for the whole program. Unlike a normal declaration, it can appear **anywhere**: at the top level or inside a function.

```java
global int total = 0;
global string title = "Report";
println(title);
```

```text
Report
```

Every global exists from the start of the program with the default value of its type. The `= value` part runs when the program reaches the declaration.

```java
void setup() {
    global int ready = 5;
}

println(ready);
setup();
println(ready);
```

```text
0
5
```

Reaching the declaration again runs `= value` again:

```java
void setup(int n) {
    global int last = n;
}
setup(1);
setup(2);
println(last);
```

```text
2
```

Rules:

- A global name must not already be declared at the top level, and the reverse.
- A name can be used only **after** its declaration in the source text. A function that mentions a global declared further down the file is an error, even though the global exists at runtime.

```java
void show() {
    println(total);
}
global int total = 10;
show();
```

```text
error: cannot find variable `total` in this scope
 --> prog.gx:2:13
  |
2 |     println(total);
  |             ^^^^^ not found
  |
help: declare it first, for example `int total = 0;`
```

```java
global int a = 1;
int a = 2;
```

```text
error: variable `a` is already declared
 --> prog.gx:2:5
  |
2 | int a = 2;
  |     ^ declared again here
  |
note: first declared here
 --> prog.gx:1:12
  |
1 | global int a = 1;
  |            -
  |
help: to change its value, leave out the type: `a = ...;`, or pick another name
```

Move the declaration above the function to fix it.

> [!TIP]
> Use parameters and return values to pass data to and from functions. Globals are best for state that really is shared by the whole program.

Next: [Printing](printing.md)
