# Classes

A class describes a kind of object: the values it holds (its **fields**), how a new one is set up (its **constructor**) and what it can do (its **methods**). Classes are written like Java's.

```java
class Point {
    int x;
    int y;

    Point(int x, int y) {
        this.x = x;
        this.y = y;
    }

    int sum() {
        return x + y;
    }

    void move(int dx) {
        this.x += dx;
    }
}

Point p = new Point(1, 2);
println(p.sum());   // 3
p.x = 5;
p.move(2);
println(p);         // Point{x: 7, y: 2}
```

## Declaring a class

`class Name { ... }` at the top level of a file (not inside a function or another class). Inside the braces, in any order:

| Member | Looks like |
|---|---|
| a field | `int x;` or, with a starting value, `int y = 3;` |
| the constructor | `Point(int x, int y) { ... }`: the class's name, parameters, no return type |
| a method | `int sum() { ... }`: like a function, with a return type (`void` for none) |

A class can be used before the place where it is declared, like a function. Two classes cannot have the same name, and a class cannot have two fields, two methods, or a field and a method with the same name. A class can have at most one constructor (no overloading).

A class name is a type. It works everywhere other types do: variables, `global` variables, parameters, return types, array elements (`Point[]`) and fields of other classes, including fields of the class itself:

```java
class Node {
    int value;
    Node next;          // a field of the class's own type: a linked list
}
```

## Making objects

`new Point(1, 2)` makes a new object and runs the constructor with the arguments. The arguments must match the constructor's parameters, like a function call.

Before the constructor runs, every field has its starting value:

| Field type | Starting value |
|---|---|
| `int`, `float`, `bool`, `char` | `0`, `0.0`, `false`, `'\0'` |
| `string` | `""` |
| an array (`int[]`) | a new empty array (one per object) |
| a class (`Node`) | `null` |
| any field with `= value` | that value (worked out in order, so it may use the fields above it) |

A class without a constructor is made with `new Name()` and no arguments; set the fields afterwards. A constructor ends at its last line or at `return;`. It cannot return a value: `new` always gives the new object.

## Fields

| Code | Meaning |
|---|---|
| `p.x` | the field `x` of the object `p` |
| `p.x = v;` | change it |
| `p.x += v;` (also `-=`, `*=`, `/=`, `%=`) | change it; `+=` also joins strings |
| `p.x++;`, `p.x--;` | add or subtract 1 |
| `p.next.x`, `ps[0].x`, `make().x` | any expression that gives an object can be followed by `.field` |

Fields cannot be `const` or `global`, and there are no `static` fields: every object has its own.

## Methods and `this`

A method is called on an object: `p.sum()`, `p.move(2)`, `ps[0].sum()`, `new Point(1, 2).sum()`. Inside a method (and the constructor), `this` is that object.

Inside a class, the fields and methods of `this` can be used by their bare names: `x` means `this.x`, and `move(1)` means `this.move(1)`. A local variable or parameter with the same name hides the field, which is why the constructor above writes `this.x = x;`. Top-level functions and `global` variables can be used as usual; a field or method of the class wins over a function or global of the same name.

Methods can call other methods and themselves (recursion):

```java
class Tree {
    Tree left;
    Tree right;
    int key;

    Tree(int key) { this.key = key; }

    void insert(int k) {
        if (k < key) {
            if (left == null) { left = new Tree(k); } else { left.insert(k); }
        } else {
            if (right == null) { right = new Tree(k); } else { right.insert(k); }
        }
    }

    int size() {
        int n = 1;
        if (left != null) { n += left.size(); }
        if (right != null) { n += right.size(); }
        return n;
    }
}
```

`this` cannot be assigned. A method with a return type must return a value on every path, like a function.

## Objects are references

A variable of a class type refers to an object; it does not hold a copy. Assignment, parameters, results, globals, array elements and fields share the same object, as in Java:

```java
Point a = new Point(1, 2);
Point b = a;
b.x = 9;
println(a.x);   // 9
```

`==` and `!=` on two objects of the same class compare *which* object it is, not the fields: `a == b` is true above, but `new Point(0, 0) == new Point(0, 0)` is false. Comparing objects of two different classes is a compile error. Objects cannot be added, compared with `<`, or used as a condition.

## `null`

`null` means "no object". It can be stored in any class-typed variable, parameter, field, array element or result, and compared with `==` and `!=`:

```java
Node head = null;
for (int i = 1; i <= 3; i++) {
    Node n = new Node();
    n.value = i;
    n.next = head;
    head = n;
}
Node n = head;
while (n != null) {
    print(n.value);   // 321
    n = n.next;
}
```

`null` cannot be stored in an `int`, `string` or array variable. Reading or writing a field of `null`, or calling a method on it, stops the program with a runtime error, in every engine (the interpreters, the JIT and native executables):

```text
error: null object
 --> prog.gx:4:27
  |
4 |     int second() { return next.value; }
  |                           ^^^^ this object is null
  |
help: set it to an object first (`new ...`), or check `!= null` before using it
note: called from `main` at prog.gx:7:9
```

`new Point[3]` makes an array of three `null`s; fill it with objects before calling their methods.

## Printing

`println(p)` prints the class name and every field in order:

| Object | Prints |
|---|---|
| `new Point(1, 2)` | `Point{x: 1, y: 2}` |
| fields of every type | `Person{name: "Ann", height: 1.75, active: true, initial: 'a', tags: ["x"]}` |
| an object inside an object | `Box{inner: Point{x: 1, y: 2}, next: null}` |
| `null` | `null` |
| an array of objects | `[Point{x: 1, y: 2}, null]` |

Strings are in double quotes and chars in single quotes, as in arrays. An object that is inside itself (a cycle, such as a node whose `next` is the node) prints as `Node{...}` the second time, and so does nesting deeper than 1000 levels. A class of a module prints with its own name: `Circle{r: 1.0}`, not `shapes.Circle{...}`.

## Classes in modules

A module's classes are used with the module's name, like its functions:

```java
// shapes.gx
class Circle {
    float r;
    Circle(float r) { this.r = r; }
    float area() { return 3.0 * r * r; }
}
```

```java
// main.gx
import shapes;
shapes.Circle c = new shapes.Circle(2.0);
println(c.area());   // 12.0
shapes.Circle[] all = [c, new shapes.Circle(1.0)];
```

Inside `shapes.gx` the class is just `Circle`. A class of one module and a class of another (or of the main file) with the same name are different types.

## Memory

Objects live on the GVM's heap with the arrays and are freed by the same garbage collector when nothing refers to them any more. It is a tracing collector, so objects that refer to each other in a circle (a doubly linked list, a node pointing at itself) are freed too. See [How it works](../how-it-works.md#arrays-and-the-garbage-collector).

## Not yet

These are not part of Gexo yet; the compiler says so when it sees them:

- inheritance (`extends`) and interfaces (`implements`, `interface`)
- `static` fields and methods (the compiler says to make an object with `new`)
- access modifiers (`public`, `private`, `protected`)
- generics (`Box<T>`)
- operator overloading and method overloading (one method per name, one constructor)
- nested classes, and classes declared inside functions

Next: [Globals and scope](globals-and-scope.md)
