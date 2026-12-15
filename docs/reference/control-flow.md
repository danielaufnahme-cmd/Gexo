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
error: the `if` condition must be a bool, but this is an int
 --> prog.gx:2:5
  |
2 | if (x) {
  |     ^ this is an int
  |
help: compare it to get a bool, for example `if (x != 0)`
```

Write the comparison explicitly: `if (x != 0)`.

Braces are required:

```java
if (true) println("x");
```

```text
error: expected `{` to start the body of this `if`, found `println`
 --> prog.gx:1:11
  |
1 | if (true) println("x");
  |           ^^^^^^^ expected `{` before this
  |
help: Gexo always puts a body in braces: `if (x > 0) { ... }`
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
error: cannot find variable `i` in this scope
 --> prog.gx:4:9
  |
4 | println(i);
  |         ^ not found
  |
note: `i` was declared here, inside a block that has already ended
 --> prog.gx:1:10
  |
1 | for (int i = 0; i < 2; i++) {
  |          -
  |
help: declare `i` before that block (outside its `{ }`) to use it here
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

## break and continue

`break;` leaves a loop at once. `continue;` skips the rest of the body and goes on with the next round. Both work in `while` and `for` loops, and in for-each loops over arrays (`for (int x : xs)`), where `continue` goes on with the next element.

```java
int n = 0;
while (true) {
    n++;
    if (n % 2 == 0) {
        continue;   // skip even numbers
    }
    if (n > 7) {
        break;      // stop the loop
    }
    print(n);
}
println();
```

```text
1357
```

In a `for` loop, `continue` still runs the update, so the counter moves on:

```java
for (int i = 0; i < 6; i++) {
    if (i == 2) {
        continue;
    }
    print(i);
}
println();
```

```text
01345
```

In nested loops, `break` and `continue` affect only the innermost loop they are in:

```java
for (int a = 1; a <= 3; a++) {
    for (int b = 1; b <= 3; b++) {
        if (b > a) {
            break;   // leaves the inner loop only
        }
        print(b);
    }
    println();
}
```

```text
1
12
123
```

`break` and `continue` need a loop around them in the same function. Anywhere else they are an error:

```java
int x = 5;
if (x > 3) {
    break;
}
```

```text
error: `break` outside of a loop
 --> prog.gx:3:5
  |
3 |     break;
  |     ^^^^^ not inside a loop
  |
help: `break` only works inside a `while` or `for` loop
```

To leave a whole function from inside a loop, use `return`.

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

Next: [Functions](functions.md)
