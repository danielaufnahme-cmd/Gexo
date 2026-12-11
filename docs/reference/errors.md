# Errors

Gexo reports problems in three stages. An error stops the program and the process exits with code 1.

| Message starts with | Stage | When |
|---|---|---|
| `Syntax error:` | lexer and parser | before anything runs |
| `Semantic error:` | semantic analysis | before anything runs |
| `Runtime error:` | the GVM | while the program runs |

Syntax and semantic errors are found before the program starts, so a program with one of them prints nothing. Only the first error is reported. Most messages include the `line` and `column` where the problem was found.

## Syntax errors

The code is not valid Gexo.

```java
int x = 5
println(x);
```

```text
Syntax error: Expected SEMICOLON, but got PRINTLN at line 2, column 1
```

The location is where the parser noticed the problem, which can be the line after the real mistake.

```java
int x = 5 @ 2;
```

```text
Syntax error: Unknown character '@' at line 1, column 11
```

```java
string s = "open;
```

```text
Syntax error: Unterminated string starting at line 1, column 12
```

## Semantic errors

The code is valid but breaks a language rule: wrong types, unknown names, wrong argument counts, missing returns and so on.

```java
int age = "ten";
```

```text
Semantic error: Cannot assign STRING_TYPE to variable 'age' of type INT_TYPE at line 1, column 1
```

```java
println(missing);
```

```text
Semantic error: Variable 'missing' does not exist at line 1, column 9
```

```java
int twice(int n) {
    return n * 2;
}
println(twice(1, 2));
```

```text
Semantic error: Function 'twice' expects 1 argument(s), but got 2 at line 4, column 9
```

Type names in messages are shown as `INT_TYPE`, `FLOAT_TYPE`, `STRING_TYPE`, `BOOL_TYPE` and `VOID_TYPE`.

Common semantic errors:

| Message | Cause |
|---|---|
| `Variable 'x' does not exist` | used before declaration, or out of scope |
| `Variable 'x' is already declared` | duplicate name in scope |
| `Cannot assign A to variable 'x' of type B` | type mismatch |
| `Operator '...' cannot be applied to A and B` | wrong operand types |
| `'if' condition must be BOOL_TYPE` | non-bool condition (also `while`, `for`) |
| `Function 'f' is not defined` | unknown function |
| `Function 'f' expects N argument(s), but got M` | wrong argument count |
| `Function 'f' expects A, but got B` | wrong argument type |
| `Function 'f' must return a value on all paths` | missing `return` |
| `Return type mismatch: expected A, but got B` | wrong returned type |
| `A void function cannot return a value` | `return value;` in `void` |
| `Void function 'f' cannot be used as a value` | using a `void` call in an expression |
| `Nested functions are not allowed` | function inside function |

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
Runtime error: Division by zero
```

There are two runtime errors in the alpha:

- `Division by zero`: `/` or `%` with a zero right side.
- `Maximum call depth exceeded`: more than 1000 nested calls, usually endless recursion.

Running a damaged or outdated `.gxb` file also gives a `Runtime error:`. See [Command line](../cli.md).

Next: [Gexo compared to Python, Java and C++](../compared-to-other-languages.md)
