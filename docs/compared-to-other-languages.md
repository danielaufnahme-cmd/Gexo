# Gexo compared to Python, Java and C++

How Gexo is like the languages it learns from, and where it is different.

Gexo aims for **readability** with **Java's and C++'s structure**: fixed types, braces and semicolons. If you know one of those languages, this page shows what will feel familiar and what will surprise you.

## At a glance

| | Gexo | Python | Java | C++ |
|---|---|---|---|---|
| Types | static, declared | dynamic | static, declared | static, declared |
| Runs as | machine code (JIT) made from bytecode on the GVM; or a native executable | bytecode on the Python VM | bytecode on the JVM (JIT) | native machine code |
| Compile step | `gexo build` (optional) | automatic, hidden | `javac` | `g++` / `clang++` |
| Blocks | `{ }` | indentation | `{ }` | `{ }` |
| Ends a statement | `;` | new line | `;` | `;` |
| Where code starts | top of the file | top of the file | `main` method in a class | `main` function |
| Memory | automatic | automatic (garbage collector) | automatic (garbage collector) | manual / RAII |
| Truthiness (`if (5)`) | no, must be `bool` | yes | no, must be `boolean` | yes |
| Classes | yes, without inheritance yet | yes | yes, everything is in a class | yes |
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
Gexo   source  ->  gexo       ->  bytecode (.gxb)   ->  GVM (machine code)
```

Today the Gexo compiler is written in Python and the GVM in Rust. By default the GVM turns the bytecode into machine code (a JIT, like the JVM does) and runs that. `gexo build --native` goes one step further and makes a standalone executable, like a C++ compiler. See [How it works](how-it-works.md) and [Speed](#speed) below.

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
error: mismatched types: cannot assign a string to `x`, which is an int
 --> prog.gx:2:5
  |
2 | x = "hello";
  |     ^^^^^^^ this is a string
  |
note: `x` is declared as int here
 --> prog.gx:1:5
  |
1 | int x = 5;
  |     -
  |
help: use an int value, for example `x = 5;`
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
error: the `if` condition must be a bool, but this is an int
 --> prog.gx:2:5
  |
2 | if (n) { println("yes"); }
  |     ^ this is an int
  |
help: compare it to get a bool, for example `if (n != 0)`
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
error: mismatched types: cannot add a string and an int
 --> prog.gx:1:9
  |
1 | println("age: " + 14);
  |         ^^^^^^^^^^^^ string + int
  |
help: Gexo does not turn other values into strings automatically; print the parts one after another: `print("age: "); println(14);`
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

## Classes

Gexo:

```java
class Point {
    int x;
    int y;
    Point(int x, int y) { this.x = x; this.y = y; }
    int sum() { return x + y; }
}
Point p = new Point(1, 2);
println(p.sum());
println(p);
```

```text
3
Point{x: 1, y: 2}
```

Python:

```python
class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y
    def sum(self):
        return self.x + self.y
```

A Gexo class reads like a Java class: the fields are declared with their types, the constructor has the class's name, and inside a method a field can be used by its bare name (`x`) or through `this` (`this.x`), where Python always needs `self.`. There is no `public`, `private` or `static`, and no inheritance yet. Objects are references, as in Java and Python: `==` asks whether two variables refer to the same object, and a class-typed variable can be `null` (Python's `None`). Unlike Java, `println(p)` shows the fields (`Point{x: 1, y: 2}`) without writing a `toString` method. C++ objects are values by default; a Gexo object is always shared, like a C++ pointer, but the garbage collector frees it. See [Classes](reference/classes.md).

## Big numbers

```java
println(9223372036854775807 + 1);
```

```text
error: integer overflow
 --> prog.gx:1:9
  |
1 | println(9223372036854775807 + 1);
  |         ^^^^^^^^^^^^^^^^^^^^^^^ the result does not fit in an int
  |
help: an int holds up to 9223372036854775807; use a float for bigger numbers
```

A Gexo `int` is 64 bits, like a Java `long`, so it goes up to `9223372036854775807`. Going past that stops the program with an error. Java wraps around to a large negative number without telling you, C++ leaves the result undefined, and Python has no limit at all.

## Speed

Gexo runs as machine code by default, so number-heavy programs are about as fast as Java and C. Whole process, start-up included, best of 7 runs on one pinned core of an AMD Ryzen 9 7900X (Python 3.14, Java 17, `gcc -O2`; C and Java run the same algorithm, written by hand):

| Benchmark | Gexo (JIT, default) | Gexo native exe | Gexo interpreter | Python 3.14 | C | Java 17 |
|---|---|---|---|---|---|---|
| `fib(32)`, 7 million calls | 0.013 s | 0.012 s | 0.052 s | 0.168 s | 0.003 s | 0.033 s |
| 50 million loop rounds with `%` and `+` | 0.037 s | 0.030 s | 0.194 s | 2.121 s | 0.035 s | 0.064 s |
| 10 million rounds of float maths | 0.015 s | 0.014 s | 0.083 s | 1.016 s | 0.013 s | 0.055 s |

What this means:

- **Machine code (the default)** is about as fast as C on loops and float maths (within about 15%) and faster than Java 17 on all three benchmarks, start-up included. The small gap to C is the overflow check after each `int` operation, which C does not do.
- **Recursion** (`fib`) is 4 times slower than C, because C's compiler turns part of the recursion into a loop. It is still faster than Java here.
- **The interpreter** is the fallback for a program the JIT cannot compile (this only happens with hand-written `.gxb` files whose types cannot be proven). It is 3 to 12 times faster than Python on these programs, and you can force it with `GVM_MODE=interp`.
- **Python** is 13 to 68 times slower than Gexo's machine code on these benchmarks.
- A **native executable** (`gexo build --native`) is as fast as the JIT. It saves the compile step at start-up and runs without Gexo installed.

These are three small number-crunching programs. Real programs also spend time on strings, memory and input and output, and Gexo has only a small standard library, so do not read this as "Gexo is as fast as C" in general. To measure yourself:

```sh
taskset -c 22 python gvm/bench/run.py --mode jit       # machine code
taskset -c 22 python gvm/bench/run.py --mode interp --python   # interpreter and Python
```

(`taskset` pins the run to one core and exists on Linux only; leave it out elsewhere.) More benchmarks and how the speed is reached: [How it works](how-it-works.md).

## What Gexo does not have yet

Compared to the other three, Gexo 0.0.15 (alpha) has no Python imports yet, and its classes have no inheritance, interfaces, static members, access modifiers or generics. It does have classes and objects, arrays, modules, a small standard library, `const`, `char`, `break` and `continue`. See [Roadmap and limits](roadmap-and-limits.md).

Next: [Command line](cli.md)
