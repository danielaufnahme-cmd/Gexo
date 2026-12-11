# Gexo compared to Python, Java and C++

How Gexo is like the languages it learns from, and where it is different.

Gexo takes **Python's readability** and **Java's and C++'s structure**: fixed types, braces and semicolons. If you know one of those languages, this page shows what will feel familiar and what will surprise you.

## At a glance

| | Gexo | Python | Java | C++ |
|---|---|---|---|---|
| Types | static, declared | dynamic | static, declared | static, declared |
| Runs as | bytecode on the GVM | bytecode on the Python VM | bytecode on the JVM | native machine code |
| Compile step | `gexo.py build` (optional) | automatic, hidden | `javac` | `g++` / `clang++` |
| Blocks | `{ }` | indentation | `{ }` | `{ }` |
| Ends a statement | `;` | new line | `;` | `;` |
| Where code starts | top of the file | top of the file | `main` method in a class | `main` function |
| Memory | automatic | automatic (garbage collector) | automatic (garbage collector) | manual / RAII |
| Truthiness (`if (5)`) | no, must be `bool` | yes | no, must be `boolean` | yes |
| Classes | not yet | yes | yes, everything is in a class | yes |
| File ending | `.gx` | `.py` | `.java` | `.cpp` |

## How they run

All four turn your text into something a machine can run, but in different ways.

- **C++** is compiled straight to machine code for one kind of processor. That is the fastest, but you need to compile again for every platform.
- **Java** is compiled by `javac` to bytecode (`.class` files). The Java Virtual Machine (JVM) runs that bytecode on any platform.
- **Python** also compiles to bytecode, but does it automatically and hides it from you. The Python virtual machine then runs it.
- **Gexo** works like Java: the compiler turns a `.gx` file into bytecode, and the **Gexo Virtual Machine (GVM)** runs it. You can save the bytecode as a `.gxb` file with `build`, like a Java `.class` file, or compile and run in one step with `run`, like Python.

```text
C++      source  ->  compiler  ->  machine code
Java     source  ->  javac     ->  bytecode (.class)  ->  JVM
Python   source  ->  (hidden)  ->  bytecode           ->  Python VM
Gexo   source  ->  gexo.py    ->  bytecode (.gxb)   ->  GVM
```

Today the Gexo compiler is written in Python and the GVM in Rust. See [How it works](how-it-works.md).

## Hello world

Gexo:

```java
println("Hello, world");
```

```text
Hello, world
```

Python:

```python
print("Hello, world")
```

Java:

```java
public class Hello {
    public static void main(String[] args) {
        System.out.println("Hello, world");
    }
}
```

C++:

```cpp
#include <iostream>

int main() {
    std::cout << "Hello, world" << std::endl;
    return 0;
}
```

Like Python, a Gexo program starts at the top of the file. There is no `main` and no class around your code.

## Variables and types

Gexo:

```java
int age = 14;
float height = 1.80;
string name = "Daniel";
bool member = true;
```

Python:

```python
age = 14
height = 1.80
name = "Daniel"
member = True
```

Java:

```java
int age = 14;
double height = 1.80;
String name = "Daniel";
boolean member = true;
```

C++:

```cpp
int age = 14;
double height = 1.80;
std::string name = "Daniel";
bool member = true;
```

Gexo writes types like Java and C++, but with short, lowercase names: `int`, `float`, `string`, `bool`.

A variable keeps its type. This is an error in Gexo, Java and C++, but allowed in Python:

```java
int x = 5;
x = "hello";
```

```text
Semantic error: Cannot assign STRING_TYPE to variable 'x' of type INT_TYPE at line 2, column 1
```

### A variable without a value

```java
int score;
println(score);
```

```text
0
```

In Gexo a variable without a value starts at its default: `0`, `0.0`, `""` or `false`. Java refuses to compile code that reads such a local variable. C++ compiles it, but the value is whatever was in memory. Python has no declarations without a value.

## Functions

Gexo:

```java
int add(int a, int b) {
    return a + b;
}

println(add(2, 3));
```

```text
5
```

Python:

```python
def add(a, b):
    return a + b

print(add(2, 3))
```

Java (inside a class):

```java
static int add(int a, int b) {
    return a + b;
}
```

C++:

```cpp
int add(int a, int b) {
    return a + b;
}
```

A Gexo function looks exactly like a C++ function. Unlike Java, it does not need to be inside a class. Unlike C++, you can call a function before it is defined in the file, without declaring it first.

## if, loops and conditions

Gexo:

```java
for (int i = 0; i < 3; i++) {
    if (i % 2 == 0) {
        println("even");
    } else {
        println("odd");
    }
}
```

```text
even
odd
even
```

Python:

```python
for i in range(3):
    if i % 2 == 0:
        print("even")
    else:
        print("odd")
```

Java and C++ use the same `for`, `if` and `else` as Gexo.

Gexo has no truthiness: a condition must be a `bool`. Python and C++ accept a number, Gexo and Java do not:

```java
int n = 3;
if (n) { println("yes"); }
```

```text
Semantic error: 'if' condition must be BOOL_TYPE, but got INT_TYPE at line 2, column 1
```

Write `if (n != 0)` instead.

Gexo uses `&&`, `||` and `!` like Java and C++. Python's `and`, `or` and `not` are not Gexo operators.

## Dividing numbers

```java
println(7 / 2);
println(-7 / 2);
println(-7 % 2);
println(7.0 / 2.0);
```

```text
3
-3
-1
3.5
```

| | `7 / 2` | `-7 / 2` | `-7 % 2` |
|---|---|---|---|
| Gexo | `3` | `-3` | `-1` |
| Java | `3` | `-3` | `-1` |
| C++ | `3` | `-3` | `-1` |
| Python | `3.5` | `-3.5` | `1` |

Gexo divides whole numbers like Java and C++: the result is rounded toward zero. In Python, `/` always gives a decimal number, and `//` rounds down instead (`-7 // 2` is `-4`).

## Joining strings

Gexo only joins a string with another string:

```java
println("age: " + 14);
```

```text
Semantic error: Operator 'PLUS' cannot be applied to STRING_TYPE and INT_TYPE at line 1, column 17
```

Python gives an error too. Java turns the number into text and prints `age: 14`. In C++ this does not do what you expect, because `"age: "` is not a `std::string`.

In Gexo, print the two parts separately:

```java
print("age: ");
println(14);
```

## Global variables

Gexo:

```java
global int counter = 0;

void tick() {
    counter++;
}

tick();
tick();
println(counter);
```

```text
2
```

`global` in Gexo marks the **declaration**. Python's `global` works the other way round: you write it inside a function to say that you want to change an outside variable. Java has no globals (it uses `static` fields in a class). C++ globals are just variables outside any function.

Like Java, a block in a Gexo function cannot declare a name that an outer block already uses. See [Globals and scope](reference/globals-and-scope.md).

## Big numbers

```java
println(9223372036854775807 + 1);
```

```text
Runtime error: Integer overflow (the number is too big for an int)
```

A Gexo `int` is 64 bits, like a Java `long`, so it goes up to `9223372036854775807`. Going past that stops the program with an error. Java wraps around to a large negative number without telling you, C++ leaves the result undefined, and Python has no limit at all.

## What Gexo does not have yet

Compared to the other three, Gexo 0.1.0-alpha has no classes, arrays, imports, standard library, `const`, `char`, `break` or `continue`. See [Roadmap and limits](roadmap-and-limits.md).

Next: [Command line](cli.md)
