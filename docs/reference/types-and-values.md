# Types and values

Gexo has five value types. Every variable, parameter and return value has one of them.

## Summary

| Type | Holds | Literal examples | Default |
|---|---|---|---|
| `int` | whole numbers | `0`, `42`, `-7` | `0` |
| `float` | decimal numbers | `1.5`, `0.25` | `0.0` |
| `string` | text | `"hello"`, `""` | `""` (empty) |
| `bool` | true or false | `true`, `false` | `false` |
| `char` | one character | `'a'`, `'\n'`, `'😀'` | the character with code 0 |
| `int[]`, `string[]`, ... | an array of values ([Arrays](arrays.md)) | `[1, 2]`, `new int[3]` | an empty array |
| a class, like `Point` | a reference to an object ([Classes](classes.md)) | `new Point(1, 2)`, `null` | `null` |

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

A `string` is text between double quotes. Single quotes are for one [`char`](#char).

```java
string name = "Gexo";
println("Hello, " + name);
```

```text
Hello, Gexo
```

Rules for string literals:

- A string must end on the same line it starts. A missing closing quote is a syntax error.
- There are **no escape sequences** in strings. A backslash is an ordinary character, and `\n` is two characters. (A [`char`](#char) does have escapes: `'\n'` is a newline.)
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

Strings can be joined with `+` (also with a `char`) and compared with `==` and `!=`. See [Operators](operators.md).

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

## char

A `char` is one character between single quotes: `'a'`, `'7'`, `' '`. Any Unicode character works, like `'é'` or `'😀'` (one Unicode code point; a character built from several code points, like some flags, does not fit in a `char`). Printing a `char` prints the character.

These escapes write characters that are hard to type:

| Escape | Character |
|---|---|
| `'\n'` | newline |
| `'\t'` | tab |
| `'\r'` | carriage return |
| `'\0'` | the character with code 0 |
| `'\\'` | backslash |
| `'\''` | single quote |
| `'\"'` | double quote (`'"'` works too) |

```java
char letter = 'G';
char newline = '\n';
char smile = '😀';
print(letter);
print(newline);
println(smile);
```

```text
G
😀
```

What you can do with chars:

- Compare two chars with `==`, `!=`, `<`, `<=`, `>` and `>=`. They compare by their code (`'a' < 'b'`, and `'Z' < 'a'`).
- Join a char and a string with `+`, in either order. The result is a string.
- Convert: `int(c)` gives the character's code, `char(n)` gives the character with code `n`.

```java
char a = 'a';
println(a < 'b');
string word = "g" + a + 'p';
println(word);
println(int('A'));
println(char(66));
println(char(int('a') + 1));
```

```text
true
gap
65
B
b
```

A char is not a number: `'a' + 1` is an error (write `char(int('a') + 1)`), and two chars cannot be added to each other (start with a string: `"" + a + b`). A char is also not a one-character string: `char c = "a";` is an error that suggests `'a'`.

`char(n)` stops the program with a runtime error if `n` is not the code of a character (below 0, above 1114111, or a code between 55296 and 57343, which Unicode keeps for other uses):

```java
println(char(-5));
```

```text
error: invalid character code
 --> prog.gx:1:9
  |
1 | println(char(-5));
  |         ^^^^^^^^ this is not the code of a character
  |
help: `char(n)` needs a Unicode code point: 0 to 1114111, but not 55296 to 57343
```

Character literals have their own errors: `''` is empty, `'ab'` has more than one character (for text, use `"ab"`), and an unknown escape such as `'\q'` lists the escapes there are.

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

Conversions are written like a call with the type's name. So far there are two: `int(c)` (the code of a char) and `char(n)` (the char with code `n`). Others, such as `int(2.5)` or `string(c)`, are a compile error for now.

## Default values

A variable declared without a value gets the default of its type. See [Variables](variables.md).

```java
int i;
float f;
string s;
bool b;
char c;
println(i);
println(f);
println("[" + s + "]");
println(b);
println(int(c));
```

```text
0
0.0
[]
false
0
```

Next: [Variables](variables.md)
