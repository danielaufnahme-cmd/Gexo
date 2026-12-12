# Errors

Gexo reports problems in three stages. An error stops the program and the process exits with code 1.

| Stage | Found by | When |
|---|---|---|
| syntax | lexer and parser | before anything runs |
| semantic | semantic analysis | before anything runs |
| runtime (`Runtime error:`) | the GVM | while the program runs |

Syntax and semantic errors are found before the program starts, so a program with one of them prints nothing. Only the first error is reported.

## How a compile error looks

`gexo check`, `gexo build` and `gexo run` print compile errors in the same shape:

```java
int count = 0;
void reset() {
    count = "five";
}
```

```text
error: mismatched types: cannot assign a string to `count`, which is an int
 --> hello.gx:3:13
  |
3 |     count = "five";
  |             ^^^^^^ this is a string
  |
note: `count` is declared as int here
 --> hello.gx:1:5
  |
1 | int count = 0;
  |     -----
  |
help: use an int value, for example `count = 5;`
```

- `error:` says what is wrong, in plain words.
- `-->` gives the file, line and column (`file:line:column`).
- The source line is shown with `^^^` under the exact mistake, and a short label.
- `note:` points at a second place that matters, such as where a variable was declared, or the function's signature.
- `help:` suggests a concrete fix when there is one.

In a terminal the output is coloured (red error, blue gutter, cyan help, green notes). It is plain text when the output goes to a file or a pipe, or when the `NO_COLOR` environment variable is set.

## Syntax errors

The code is not valid Gexo. For a missing `;` the caret points right after the last token of the statement, where the `;` belongs, not at the next line:

```java
int x = 5
println(x);
```

```text
error: missing `;` at the end of the statement
 --> hello.gx:1:10
  |
1 | int x = 5
  |          ^ add `;` here
  |
help: every statement in Gexo ends with `;`
```

```java
int x = 5 @ 2;
```

```text
error: unexpected character '@'
 --> hello.gx:1:11
  |
1 | int x = 5 @ 2;
  |           ^ Gexo does not know this character
  |
help: remove it, or put it inside a string
```

```java
string s = "open;
```

```text
error: unterminated string
 --> hello.gx:1:12
  |
1 | string s = "open;
  |            ^^^^^^ this string has no closing `"`
  |
help: add a closing `"` before the end of the line (a string cannot span several lines)
```

Common mistakes from other languages get their own message:

```java
int x = 5;
if (x = 5) {
    println(x);
}
```

```text
error: `=` assigns a value; to compare in a condition, use `==`
 --> hello.gx:2:7
  |
2 | if (x = 5) {
  |       ^ this assigns
  |
help: write `if (x == 5)`
```

```java
int x = 5;
if x > 3 {
    println(x);
}
```

```text
error: `if` needs parentheses around its condition
 --> hello.gx:2:4
  |
2 | if x > 3 {
  |    ^ expected `(` before this
  |
help: write `if (x > 3) {`
```

Other syntax messages with a suggested fix:

| Message | Typical cause |
|---|---|
| ``missing `;` at the end of the statement`` | forgot `;` |
| ``missing `)` `` | unclosed `(`; a note points at the `(` |
| ``unclosed block: the body of ... has no closing `}` `` | missing `}`; a note may point at the `{` whose `}` does not line up |
| ``expected `{` to start the body of this `if` `` | body without braces |
| ``Gexo writes `and` as `&&` `` | also `or` → `\|\|`, `not` → `!` |
| ``Gexo writes `elif` as `else if` `` | Python habit |
| ``Gexo has no `def` keyword`` | functions start with their return type |
| ``Gexo has no `var`; a variable is declared with its type`` | also `let`, `const`, `auto` |
| ``Gexo has no type `double` `` | use `float` (also `String` → `string`, `boolean` → `bool`, ...) |
| ``parameter `a` needs a type`` | `int add(a, b)` |
| ``unexpected character ':'`` | Python-style `if x:` / `for i in ...:` |
| ``unexpected character "'"`` | strings use double quotes |
| ``Gexo has no `===` operator`` | write `==` |
| ``` `else` without a matching `if` ``` | `else` not right after an `if` block |
| ``Gexo writes `++` after the name`` | `++i` → `i++` |
| ``expected `;` after `break`, found ...`` | `break` and `continue` take no value |

## Semantic errors

The code is valid but breaks a language rule: wrong types, unknown names, wrong argument counts, missing returns and so on. Types are shown as `int`, `float`, `string`, `bool` and `void`.

```java
int age = "ten";
```

```text
error: mismatched types: `age` is declared as int, but the value is a string
 --> hello.gx:1:11
  |
1 | int age = "ten";
  |           ^^^^^ this is a string
  |
help: use an int value, for example `int age = 5;`
```

```java
int total = 10;
println(totl);
```

```text
error: cannot find variable `totl` in this scope
 --> hello.gx:2:9
  |
2 | println(totl);
  |         ^^^^ not found
  |
help: did you mean `total`?
```

The `did you mean` hint lists the closest name in scope. If the variable is declared further down, the message says it is used before it is declared and points at the declaration; if it was declared in a block that has already ended, or in another function, a note points there.

```java
int twice(int n) {
    return n * 2;
}
println(twice(1, 2));
```

```text
error: `twice` expects 1 argument, but 2 were given
 --> hello.gx:4:9
  |
4 | println(twice(1, 2));
  |         ^^^^^^^^^^^ 2 given here
  |
note: `twice` is defined here
 --> hello.gx:1:1
  |
1 | int twice(int n) {
  | ----------------
  |
help: call it like `twice(n)`
```

```java
int sign(int x) {
    if (x > 0) {
        return 1;
    }
}
```

```text
error: function `sign` must return a value on all paths
 --> hello.gx:1:5
  |
1 | int sign(int x) {
  |     ^^^^ must return an int
  |
note: returns only when this condition is true
 --> hello.gx:2:9
  |
2 |     if (x > 0) {
  |         -----
  |
note: the function can reach its end here without a `return`
 --> hello.gx:5:1
  |
5 | }
  | -
  |
help: this `if` has no `else`, so the function can get past it without returning; add a `return` after it, or an `else` that returns
```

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
 --> hello.gx:4:13
  |
4 |         int a = 2;
  |             ^ declared again here
  |
note: first declared here
 --> hello.gx:2:9
  |
2 |     int a = 1;
  |         -
  |
help: a block cannot reuse a name from an outer block of the same function; pick another name
```

Common semantic errors:

| Message | Cause |
|---|---|
| ``cannot find variable `x` in this scope`` | typo, used before declaration, or out of scope |
| ``variable `x` is used before it is declared`` | declaration comes later |
| ``variable `x` is already declared`` | duplicate name in scope (note shows the first one) |
| ``mismatched types: ...`` | wrong type in a declaration, assignment, argument, return or operator |
| ``the `if` condition must be a bool`` | non-bool condition (also `while`, `for`) |
| ``cannot find function `f` `` | unknown function |
| ``` `f` expects N arguments, but M were given ``` | wrong argument count (note shows the signature) |
| ``function `f` must return a value on all paths`` | missing `return` |
| ``` `f` returns nothing (void), so `return` cannot give a value ``` | `return value;` in `void` |
| ``` `f` returns nothing (void), so it cannot be used as a value ``` | using a `void` call in an expression |
| ``functions cannot be defined inside other functions`` | function inside function |
| ``` `break` outside of a loop``` | `break` or `continue` not inside a `while` or `for` of the same function |

## Runtime errors

The program was valid but failed while running. Output printed before the error is kept.

```java
println("before");
int zero = 0;
println(10 / zero);
println("never printed");
```

```text
before
error: division by zero
 --> prog.gx:3:14
  |
3 | println(10 / zero);
  |              ^^^^ this is 0
  |
help: check that `zero` is not 0 before dividing
```

Like a compile error, it shows the line and underlines the mistake. Inside a function, `note:` lines name the calls that led there (innermost first; calls repeated by recursion are counted, like `(998 times)`).

The runtime errors:

| Message | Cause | Help |
|---|---|---|
| `division by zero` | `/` or `%` with a zero right side (the underline shows it) | check that the right side is not 0 |
| `integer overflow` | an int result past 9223372036854775807 or -9223372036854775808, or an int literal that is too big | use a float for bigger numbers |
| `maximum call depth exceeded` | more than 1000 calls running at once, usually endless recursion | check the stop condition of the function |

Without `gexo` (running a `.gxb` file with `gvm`, or an executable from `gexo build --native`), or when the source file is gone, the error is one line with its place: `Runtime error: division by zero at prog.gx:3:14`.

Running a damaged or outdated `.gxb` file also gives a `Runtime error:`. See [Command line](../cli.md).

Next: [Gexo compared to Python, Java and C++](../compared-to-other-languages.md)
