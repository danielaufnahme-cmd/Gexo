# Tutorial

A guided tour of Gexo. You build small programs and learn one idea at a time.

Save each example in a `.gx` file and run it with `gexo run file.gx`. The output shown under every example is what the program really prints. If you have not installed Gexo yet, start with [Getting started](getting-started.md).

## 1. Printing

`println` prints a value and then starts a new line. `print` does not start a new line.

```java
println("Hello!");
print("one ");
print("two ");
println("three");
```

```text
Hello!
one two three
```

Every statement ends with a semicolon.

## 2. Values and variables

Gexo has five types: `int`, `float`, `string`, `bool` and `char` (one character, like `'a'`; see [Types and values](reference/types-and-values.md#char)). A variable has a type, a name and a value.

```java
int age = 14;
float height = 1.80;
string name = "Daniel";
bool member = true;

println(name);
println(age);
println(height);
println(member);
```

```text
Daniel
14
1.8
true
```

The type of a variable never changes. This is what "statically typed" means: Gexo checks types **before** the program runs.

```java
int age = 14;
age = "fourteen";
println("this is never reached");
```

```text
error: mismatched types: cannot assign a string to `age`, which is an int
 --> prog.gx:2:7
  |
2 | age = "fourteen";
  |       ^^^^^^^^^^ this is a string
  |
note: `age` is declared as int here
 --> prog.gx:1:5
  |
1 | int age = 14;
  |     ---
  |
help: use an int value, for example `age = 5;`
```

## 3. Calculating

```java
int a = 7;
int b = 2;
println(a + b);
println(a - b);
println(a * b);
println(a / b);
println(a % b);
println(a / 2.0);
```

```text
9
5
14
3
1
3.5
```

Two `int`s give an `int`, so `7 / 2` is `3`. Make one side a `float` to get `3.5`.

Update a variable from its own value with `+=`, `-=`, `*=`, `/=`, `++` and `--`:

```java
int score = 10;
score += 5;
score *= 2;
score++;
println(score);
```

```text
31
```

Join strings with `+`:

```java
string first = "Ada";
string last = "Lovelace";
println(first + " " + last);
```

```text
Ada Lovelace
```

## 4. Making decisions

An `if` needs a `bool` in parentheses and a body in braces. Compare values with `==`, `!=`, `<`, `>`, `<=` and `>=`. Combine tests with `&&` (and), `||` (or) and `!` (not).

```java
int age = 15;
bool member = true;

if (age >= 18) {
    println("adult");
} else if (age >= 13 && member) {
    println("teen member");
} else {
    println("other");
}
```

```text
teen member
```

## 5. Repeating

`while` repeats as long as its condition is true:

```java
int n = 1;
while (n <= 4) {
    println(n * n);
    n++;
}
```

```text
1
4
9
16
```

`for` puts the start, the test and the step in one line:

```java
int sum = 0;
for (int i = 1; i <= 10; i++) {
    sum += i;
}
println("sum of 1 to 10: ");
println(sum);
```

```text
sum of 1 to 10: 
55
```

## 6. Functions

A function has a return type, a name, typed parameters and a body. `return` hands a value back.

```java
int max(int a, int b) {
    if (a > b) {
        return a;
    }
    return b;
}

println(max(3, 9));
println(max(12, 4));
```

```text
9
12
```

A function that gives nothing back is `void`:

```java
void banner(string text) {
    println("=====");
    println(text);
    println("=====");
}

banner("Gexo");
```

```text
=====
Gexo
=====
```

A function can call itself. This is called recursion:

```java
int factorial(int n) {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}

println(factorial(5));
println(factorial(10));
```

```text
120
3628800
```

## 7. Scope

A variable lives inside the braces where it was declared.

```java
void f() {
    int secret = 42;
    println(secret);
}

f();
println(secret);
```

```text
error: cannot find variable `secret` in this scope
 --> prog.gx:7:9
  |
7 | println(secret);
  |         ^^^^^^ not found
  |
help: declare it first, for example `int secret = 0;`
```

Variables declared outside every function can be used by functions defined after them. A `global` variable can be declared anywhere and lives for the whole program.

```java
int calls = 0;

void hit() {
    calls++;
    global string last = "hit was called";
}

hit();
hit();
println(calls);
println(last);
```

```text
2
hit was called
```

## 8. Putting it together

A program that prints a multiplication table and checks for primes. It uses functions, loops, conditions and booleans.

```java
bool isPrime(int n) {
    if (n < 2) {
        return false;
    }
    for (int d = 2; d * d <= n; d++) {
        if (n % d == 0) {
            return false;
        }
    }
    return true;
}

void table(int size) {
    for (int row = 1; row <= size; row++) {
        for (int col = 1; col <= size; col++) {
            print(row * col);
            print(" ");
        }
        println();
    }
}

table(4);
println("primes below 30:");
for (int n = 2; n < 30; n++) {
    if (isPrime(n)) {
        print(n);
        print(" ");
    }
}
println();
```

```text
1 2 3 4 
2 4 6 8 
3 6 9 12 
4 8 12 16 
primes below 30:
2 3 5 7 11 13 17 19 23 29 
```

## 9. Reading errors

Gexo reports the kind of error, the problem, and the line and column.

```java
int total = 0;
for (int i = 0; i < 3; i++) {
    total += 1.5;
}
```

```text
error: mismatched types: cannot add a float to `total` with `+=`, because `total` is an int
 --> prog.gx:3:14
  |
3 |     total += 1.5;
  |              ^^^ this is a float
  |
note: `total` is declared as int here
 --> prog.gx:1:5
  |
1 | int total = 0;
  |     -----
  |
help: write `1`; Gexo does not turn floats into ints automatically
```

Fix it by using a matching type:

```java
float total = 0.0;
for (int i = 0; i < 3; i++) {
    total += 1.5;
}
println(total);
```

```text
4.5
```

See [Errors](reference/errors.md) for all three kinds of error.

## What next

The [reference pages](README.md#language-reference) describe each feature in detail. [How it works](how-it-works.md) shows what happens between your source file and the output.

Next: [Types and values](reference/types-and-values.md)
