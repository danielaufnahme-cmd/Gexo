# Variables

A variable is a named place that holds a value of one fixed type.

## Declaring

Write the type, the name, and optionally `= value`. End with a semicolon.

```java
int age = 14;
float height = 1.80;
string name = "Daniel";
bool active = true;
char grade = 'A';
println(name);
println(age);
```

```text
Daniel
14
```

A declaration without a value gives the variable the default for its type (`0`, `0.0`, `""`, `false`, and for a `char` the character with code 0):

```java
int count;
println(count);
```

```text
0
```

The initial value can be any expression of the right type:

```java
int a = 3;
int b = a * 2 + 1;
println(b);
```

```text
7
```

## Assigning

Use `=` to give an existing variable a new value. The type must match the variable's declared type.

```java
int x = 1;
x = 5;
println(x);
x = "five";
```

```text
error: mismatched types: cannot assign a string to `x`, which is an int
 --> prog.gx:4:5
  |
4 | x = "five";
  |     ^^^^^^ this is a string
  |
note: `x` is declared as int here
 --> prog.gx:1:5
  |
1 | int x = 1;
  |     -
  |
help: use an int value, for example `x = 5;`
```

## Compound assignment

`+=`, `-=`, `*=` and `/=` change a variable using its own value. `x += 3;` means `x = x + 3;`.

```java
int n = 10;
n += 5;
n -= 3;
n *= 2;
n /= 4;
println(n);
```

```text
6
```

`+=` also works on strings:

```java
string s = "Ge";
s += "xo";
println(s);
```

```text
Gexo
```

> [!IMPORTANT]
> The value on the right must have the **same type** as the variable. Because `int` does not convert to `float`, `float f = 1.5; f += 1;` is an error. Write `f += 1.0;` instead.

```java
float f = 1.5;
f += 1;
```

```text
error: mismatched types: cannot add an int to `f` with `+=`, because `f` is a float
 --> prog.gx:2:6
  |
2 | f += 1;
  |      ^ this is an int
  |
note: `f` is declared as float here
 --> prog.gx:1:7
  |
1 | float f = 1.5;
  |       -
  |
help: write `1.0` to make it a float
```

```java
float f = 1.5;
f += 1.0;
println(f);
```

```text
2.5
```

## Increment and decrement

`x++` and `x--` add or subtract 1. They work on `int` and `float` variables. They are statements, not expressions, so you cannot write `println(x++);`.

```java
int i = 0;
i++;
i++;
i--;
println(i);
```

```text
1
```

```java
bool b = true;
b++;
```

```text
error: `++` only works on int and float, but `b` is a bool
 --> prog.gx:2:1
  |
2 | b++;
  | ^^^ `b` is a bool
```

## Constants

`const` before the type makes a constant: a variable whose value never changes. It must get its value where it is declared.

```java
const int MAX_LIVES = 3;
const string GREETING = "Hello";
println(GREETING);
println(MAX_LIVES * 2);
```

```text
Hello
6
```

A constant can be declared at the top level (then it is global, like any top-level variable), inside a function, or with `global const` inside a function. Its value can be any expression of the right type, also one only known while the program runs, like `const int SIZE = compute();`.

Changing a constant is a compile error, with `=`, a compound assignment such as `+=`, or `++` and `--`:

```java
const int MAX = 10;
MAX = 20;
```

```text
error: cannot assign to `MAX`, because it is a constant
 --> prog.gx:2:1
  |
2 | MAX = 20;
  | ^^^ a constant cannot change
  |
note: `MAX` is declared as a constant here
 --> prog.gx:1:11
  |
1 | const int MAX = 10;
  |           ---
  |
help: if `MAX` needs to change, declare it without `const`
```

A constant without a value is an error too:

```java
const int LIMIT;
```

```text
error: the constant `LIMIT` needs a value
 --> prog.gx:1:11
  |
1 | const int LIMIT;
  |           ^^^^^ no value given
  |
help: a constant gets its value once, where it is declared: `const int LIMIT = ...;`
```

When a constant's value is written directly (a number, string, char or `true`/`false`), the compiler puts that value straight into the code that uses it, so a constant costs nothing at run time.

## Names

A variable must be declared before it is used. Each name can be declared once in the same scope. The rules for where a name is visible are on the [Globals and scope](globals-and-scope.md) page.

```java
int x = 5;
int x = 6;
```

```text
error: variable `x` is already declared
 --> prog.gx:2:5
  |
2 | int x = 6;
  |     ^ declared again here
  |
note: first declared here
 --> prog.gx:1:5
  |
1 | int x = 5;
  |     -
  |
help: to change its value, leave out the type: `x = ...;`, or pick another name
```

```java
y = 5;
```

```text
error: cannot find variable `y` in this scope
 --> prog.gx:1:1
  |
1 | y = 5;
  | ^ not found
  |
help: to create a new variable, give it a type: `int y = 5;`
```

Names cannot be keywords such as `int`, `char`, `const`, `if`, `break`, `class`, `this`, `null`, `print` or `println`.

Next: [Operators](operators.md)
