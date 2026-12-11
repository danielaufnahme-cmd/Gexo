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
Runtime error: Division by zero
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

`+` joins two strings. Both sides must be strings. A number is not converted automatically.

```java
println("Geo" + "nex");
```

```text
Geonex
```

```java
println("n = " + 5);
```

```text
Semantic error: Operator 'PLUS' cannot be applied to STRING_TYPE and INT_TYPE at line 1, column 16
```

## Comparison

`<`, `>`, `<=`, `>=` compare numbers and give a `bool`. `==` and `!=` work on two values of the same kind: numbers, strings or bools.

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
Semantic error: Operator 'LESS' requires numeric types, but got STRING_TYPE and STRING_TYPE at line 1, column 13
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
Semantic error: Operator 'PLUS' cannot be applied to INT_TYPE and BOOL_TYPE at line 1, column 11
```

```java
println(true && "x");
```

```text
Semantic error: Operator 'AND' requires BOOL_TYPE on both sides, but got BOOL_TYPE and STRING_TYPE at line 1, column 14
```

Next: [Control flow](control-flow.md)
