# Types and values

Gexo has four value types. Every variable, parameter and return value has one of them.

## Summary

| Type | Holds | Literal examples | Default |
|---|---|---|---|
| `int` | whole numbers | `0`, `42`, `-7` | `0` |
| `float` | decimal numbers | `1.5`, `0.25` | `0.0` |
| `string` | text | `"hello"`, `""` | `""` (empty) |
| `bool` | true or false | `true`, `false` | `false` |

Functions that return nothing use the return type `void`. `void` is not a type for variables. See [Functions](functions.md).

## int

An `int` is a whole number. Integer literals are written in decimal, with no suffix.

```java
int a = 42;
int b = -7;
println(a + b);
```

```text
35
```

Integer division cuts off the decimals toward zero:

```java
println(7 / 2);
println(-7 / 2);
println(-7 % 2);
```

```text
3
-3
-1
```

> [!NOTE]
> An `int` is 64 bits: from `-9223372036854775808` to `9223372036854775807`. Going past that, for example `9223372036854775807 + 1`, stops the program with the runtime error `integer overflow`.

## float

A `float` is a decimal number. A float literal needs digits on both sides of the dot: `1.5` is valid, `.5` and `5.` are not. Exponent notation such as `1.5e3` is not supported.

```java
float pi = 3.14159;
println(pi * 2.0);
println(0.1 + 0.2);
```

```text
6.28318
0.30000000000000004
```

Floats are binary floating-point numbers, so `0.1 + 0.2` is not exactly `0.3`.

## string

A `string` is text between double quotes. Single quotes are not supported.

```java
string name = "Gexo";
println("Hello, " + name);
```

```text
Hello, Gexo
```

Rules for string literals:

- A string must end on the same line it starts. A missing closing quote is a syntax error.
- There are **no escape sequences**. A backslash is an ordinary character, and `\n` is two characters.
- There is no way to write a double quote inside a string yet.

```java
println("a\nb");
```

```text
a\nb
```

```java
string s = "no closing quote;
```

```text
error: unterminated string
 --> prog.gx:1:12
  |
1 | string s = "no closing quote;
  |            ^^^^^^^^^^^^^^^^^^ this string has no closing `"`
  |
help: add a closing `"` before the end of the line (a string cannot span several lines)
```

Strings can be joined with `+` and compared with `==` and `!=`. See [Operators](operators.md).

## bool

A `bool` is `true` or `false`. Conditions in `if`, `while` and `for` must be `bool`. Gexo has no "truthy" values.

```java
bool done = false;
println(!done);
println(3 > 2);
```

```text
true
true
```

## No automatic conversion

A value never changes type on its own when you store it. An `int` does not turn into a `float`, and a `bool` is not a number.

```java
float y = 2;
```

```text
error: mismatched types: `y` is declared as float, but the value is an int
 --> prog.gx:1:11
  |
1 | float y = 2;
  |           ^ this is an int
  |
help: write `2.0` to make it a float
```

Write `2.0` instead:

```java
float y = 2.0;
println(y);
```

```text
2.0
```

The same rule applies to function arguments and return values. See [Functions](functions.md).

The only mixing the language allows is in arithmetic and comparison: an `int` and a `float` in the same expression give a `float` result. See [Operators](operators.md).

## Default values

A variable declared without a value gets the default of its type. See [Variables](variables.md).

```java
int i;
float f;
string s;
bool b;
println(i);
println(f);
println("[" + s + "]");
println(b);
```

```text
0
0.0
[]
false
```

Next: [Variables](variables.md)
