# Operators

Operators build new values out of other values.

## Precedence

From highest (binds tightest) to lowest:

| Level | Operators | Meaning |
|---|---|---|
| 1 | `-` `!` (unary) | negation, logical not |
| 2 | `*` `/` `%` | multiply, divide, remainder |
| 3 | `+` `-` | add or join, subtract |
| 4 | `<` `>` `<=` `>=` | order comparison |
| 5 | `==` `!=` | equality |
| 6 | `&&` | logical and |
| 7 | `\|\|` | logical or |

Operators of the same level are evaluated left to right. Use parentheses to change the order.

```java
println(1 + 2 * 3);
println((1 + 2) * 3);
println(10 - 2 - 3);
```

```text
7
9
5
```

Assignment (`=`, `+=`, ...) and `++`/`--` are statements, not operators inside expressions. See [Variables](variables.md).

## Arithmetic

| Operator | Meaning | Operand types |
|---|---|---|
| `+` | add | `int`, `float` |
| `-` | subtract | `int`, `float` |
| `*` | multiply | `int`, `float` |
| `/` | divide | `int`, `float` |
| `%` | remainder | `int`, `float` |
| `-x` | negate | `int`, `float` |

If both sides are `int`, the result is `int`. If either side is `float`, the result is `float`.

```java
println(7 + 2);
println(7 / 2);
println(7 / 2.0);
println(2 * 3.0);
println(7 % 3);
```

```text
9
3
3.5
6.0
1
```

Integer division and remainder truncate toward zero. The remainder has the sign of the left side.

```java
println(-7 / 2);
println(7 / -2);
println(-7 % 3);
println(7 % -3);
```

```text
-3
-3
-1
1
```

Dividing by zero, with `/` or `%`, stops the program with a runtime error. This is true for floats too.

```java
println(1 / 0);
```

```text
error: division by zero
 --> prog.gx:1:13
  |
1 | println(1 / 0);
  |             ^ this is 0
  |
help: check that this is not 0 before dividing
```

Unary minus:

```java
int x = 4;
println(-x);
println(- -x);
println(5 - -2);
```

```text
-4
4
7
```

## String join

`+` joins two strings, or a string and a [`char`](types-and-values.md#char) (on either side). A number is not converted automatically.

```java
println("Ge" + "xo");
```

```text
Gexo
```

```java
println("n = " + 5);
```

```text
error: mismatched types: cannot add a string and an int
 --> prog.gx:1:9
  |
1 | println("n = " + 5);
  |         ^^^^^^^^^^ string + int
  |
help: Gexo does not turn other values into strings automatically; print the parts one after another: `print("n = "); println(5);`
```

## Comparison

`<`, `>`, `<=`, `>=` compare numbers, or two chars (by their code), and give a `bool`. `==` and `!=` work on two values of the same kind: numbers, strings, bools or chars.

```java
println(3 < 5);
println(2.5 >= 2);
println(1 == 1.0);
println("abc" == "abc");
println(true != false);
```

```text
true
true
true
true
true
```

Ordering strings with `<` is not supported in the alpha:

```java
println("a" < "b");
```

```text
error: cannot compare a string and a string with `<`
 --> prog.gx:1:9
  |
1 | println("a" < "b");
  |         ^^^^^^^^^ string < string
  |
help: `<` compares numbers and chars only; to check if two values are equal, use `==`
```

## Logical

| Operator | Meaning |
|---|---|
| `&&` | true if both sides are true |
| `\|\|` | true if at least one side is true |
| `!` | flips true and false |

Both sides must be `bool`. The words `and`, `or` and `not` are not operators.

```java
println(true && false);
println(true || false);
println(!true);
println(1 < 2 && 2 < 3);
```

```text
false
true
false
true
```

`&&` and `||` are **short-circuit**: the right side is only evaluated when it is needed. This lets you guard a risky expression.

```java
println(false && 1 / 0 == 0);
println(true || 1 / 0 == 0);
```

```text
false
true
```

```java
bool check() {
    println("check ran");
    return true;
}
println(false && check());
println(true && check());
```

```text
false
check ran
true
```

## Type rules

Operators check their operand types before the program runs. Mixing the wrong types is a semantic error.

```java
println(1 + true);
```

```text
error: mismatched types: cannot add an int and a bool
 --> prog.gx:1:9
  |
1 | println(1 + true);
  |         ^^^^^^^^ int + bool
  |
help: math works on int and float values (and `+` joins two strings)
```

```java
println(true && "x");
```

```text
error: `&&` needs a bool on both sides, but the right side is a string
 --> prog.gx:1:17
  |
1 | println(true && "x");
  |                 ^^^ this is a string
  |
help: compare it to get a bool, for example `"x" != ""`
```

Next: [Control flow](control-flow.md)
