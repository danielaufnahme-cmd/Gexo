# Variables

A variable is a named place that holds a value of one fixed type.

## Declaring

Write the type, the name, and optionally `= value`. End with a semicolon.

```java
int age = 14;
float height = 1.80;
string name = "Daniel";
bool active = true;
println(name);
println(age);
```

```text
Daniel
14
```

A declaration without a value gives the variable the default for its type (`0`, `0.0`, `""`, `false`):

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
Semantic error: Cannot assign STRING_TYPE to variable 'x' of type INT_TYPE at line 4, column 1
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
string s = "Geo";
s += "nex";
println(s);
```

```text
Geonex
```

> [!IMPORTANT]
> The value on the right must have the **same type** as the variable. Because `int` does not convert to `float`, `float f = 1.5; f += 1;` is an error. Write `f += 1.0;` instead.

```java
float f = 1.5;
f += 1;
```

```text
Semantic error: Operator 'PLUS_EQUALS' cannot assign INT_TYPE to 'f' of type FLOAT_TYPE at line 2, column 1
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
Semantic error: Increment operator 'PLUS_PLUS' requires INT_TYPE or FLOAT_TYPE, but 'b' is BOOL_TYPE at line 2, column 1
```

## Names

A variable must be declared before it is used. Each name can be declared once in the same scope. The rules for where a name is visible are on the [Globals and scope](globals-and-scope.md) page.

```java
int x = 5;
int x = 6;
```

```text
Semantic error: Variable 'x' is already declared at line 2, column 1
```

```java
y = 5;
```

```text
Semantic error: Variable 'y' does not exist at line 1, column 1
```

Names cannot be keywords such as `int`, `if`, `print` or `println`.

Next: [Operators](operators.md)
