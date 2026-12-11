# Printing

`print` and `println` write values to the terminal.

| Statement | Behaviour |
|---|---|
| `print(x);` | writes `x`, no line break |
| `println(x);` | writes `x`, then a line break |
| `println();` | writes an empty line |

They take exactly one expression of any type. They are statements built into the language, not functions, so `print` and `println` are reserved words.

```java
print("Hello");
print(", ");
println("world");
println();
println("after an empty line");
```

```text
Hello, world

after an empty line
```

## Printing each type

```java
println(42);
println(1.5);
println("text");
println(true);
println(10 > 3);
```

```text
42
1.5
text
true
true
```

- A `float` always shows a decimal point, such as `1.0` or `10.0`.
- A `bool` prints `true` or `false`.
- There are no format codes. To combine text and numbers, print them separately:

```java
int apples = 3;
print("apples: ");
println(apples);
```

```text
apples: 3
```

Joining a string and a number with `+` is an error:

```java
println("apples: " + 3);
```

```text
Semantic error: Operator 'PLUS' cannot be applied to STRING_TYPE and INT_TYPE at line 1, column 20
```

Several arguments in one call are not supported:

```java
println("a", "b");
```

```text
Syntax error: Expected RPAREN, but got COMMA at line 1, column 12
```

Next: [Comments](comments.md)
