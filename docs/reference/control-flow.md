# Control flow

`if`, `while` and `for` decide which statements run and how often.

> [!IMPORTANT]
> Conditions must be `bool`, and the body must always be written in braces `{ }`. There is no truthiness and no one-line form without braces.

## if, else if, else

```java
int score = 72;
if (score >= 90) {
    println("A");
} else if (score >= 70) {
    println("B");
} else {
    println("C");
}
```

```text
B
```

`else if` and `else` are optional. Only the first branch whose condition is true runs.

A condition that is not a `bool` is an error:

```java
int x = 1;
if (x) {
    println("yes");
}
```

```text
Semantic error: 'if' condition must be BOOL_TYPE, but got INT_TYPE at line 2, column 1
```

Write the comparison explicitly: `if (x != 0)`.

Braces are required:

```java
if (true) println("x");
```

```text
Syntax error: Expected LBRACE, but got PRINTLN at line 1, column 11
```

## while

`while` repeats its body as long as the condition is true. The condition is checked before every round.

```java
int n = 3;
while (n > 0) {
    println(n);
    n--;
}
println("liftoff");
```

```text
3
2
1
liftoff
```

## for

```text
for (initialiser; condition; update) { body }
```

- The **initialiser** is a variable declaration (`int i = 0`) or an assignment (`i = 0`). It runs once.
- The **condition** is checked before each round.
- The **update** runs after each round. It is an assignment, a compound assignment, `++` or `--`.

All three parts are required.

```java
for (int i = 0; i < 3; i++) {
    println(i);
}
```

```text
0
1
2
```

A variable declared in the initialiser only exists inside the loop:

```java
for (int i = 0; i < 2; i++) {
    print(i);
}
println(i);
```

```text
Semantic error: Variable 'i' does not exist at line 4, column 9
```

You can step by other amounts, or count down:

```java
for (int i = 10; i > 0; i -= 4) {
    print(i);
    print(" ");
}
println();
```

```text
10 6 2 
```

If the initialiser assigns an existing variable, it keeps its value after the loop:

```java
int i = 0;
for (i = 0; i < 3; i++) {
    print(i);
}
println();
println(i);
```

```text
012
3
```

## Nesting

Loops and conditions can be nested inside each other and inside functions.

```java
for (int row = 1; row <= 3; row++) {
    for (int col = 1; col <= 3; col++) {
        print(row * col);
        print(" ");
    }
    println();
}
```

```text
1 2 3 
2 4 6 
3 6 9 
```

> [!NOTE]
> `break` and `continue` do not exist in the alpha. See [Roadmap and limits](../roadmap-and-limits.md).

Next: [Functions](functions.md)
