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
error: mismatched types: cannot add a string and an int
 --> prog.gx:1:9
  |
1 | println("apples: " + 3);
  |         ^^^^^^^^^^^^^^ string + int
  |
help: Gexo does not turn other values into strings automatically; print the parts one after another: `print("apples: "); println(3);`
```

Several arguments in one call are not supported:

```java
println("a", "b");
```

```text
error: expected `)`, found `,`
 --> prog.gx:1:12
  |
1 | println("a", "b");
  |            ^ expected `)` here
  |
note: to close this `(`
 --> prog.gx:1:8
  |
1 | println("a", "b");
  |        - opened here
```

Next: [Comments](comments.md)
