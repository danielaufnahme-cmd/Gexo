# Small Gexo programs for tests/test_differential.py.
# Each is (name, source). The expected outputs live in test_differential.py.
# They were made by the old stack-machine GVM (bytecode version 3), so the
# test checks that the new register GVM gives exactly the same output.

PROGRAMS = [
    ("int maths", """
int a = 17;
int b = -5;
println(a + b); println(a - b); println(a * b); println(a / b); println(a % b);
println(-a / 5); println(-a % 5); println(a / 5); println(a % 5);
println(a + 3); println(3 + a); println(a - 3); println(3 - a); println(a * 4); println(4 * a);
println(a / 4); println(a % 4); println(-a); println(-(-a));
println(9223372036854775807); println(-9223372036854775807 - 1 + 0);
"""),
    ("float maths", """
float x = 2.5;
float y = -0.75;
println(x + y); println(x - y); println(x * y); println(x / y); println(x % y);
println(-x % 2.0); println(x % -2.0); println(7.5 % 2.5); println(-7.5 % 2.5);
println(1.0 / 3.0); println(2.0 / 3.0 * 3.0); println(0.1 + 0.2);
println(1.0 - x); println(10.0 / x); println(x * 2.0); println(-x);
println(100000000000000000.0); println(0.0001); println(0.00001); println(123456789.125);
float big = 1.0;
for (int i = 0; i < 400; i++) { big *= 10.0; }
println(big); println(-big); println(big - big);
"""),
    ("mixed int and float", """
int i = 7;
float f = 0.5;
println(i + f); println(f + i); println(i - f); println(i * f); println(i / f);
println(i % 2.5); println(1 + 0.5); println(3 / 2.0); println(i * 1.0);
println(i < f); println(f < i); println(i == 7.0); println(i != 7.0); println(i >= 7.0);
float g = 3.0;
g++;
println(g);
g--;
g--;
println(g);
"""),
    ("comparisons", """
int a = 3;
int b = 4;
println(a < b); println(a > b); println(a <= b); println(a >= b); println(a == b); println(a != b);
println(a < 3); println(a <= 3); println(a > 3); println(a >= 3); println(a == 3); println(a != 3);
println(3 < a); println(3 <= a); println(5 > a); println(2 >= a);
float x = 1.5;
println(x < 2.0); println(x > 2.0); println(x <= 1.5); println(x >= 1.5); println(x == 1.5); println(x != 1.5);
string s = "abc";
println(s == "abc"); println(s != "abc"); println(s == "abd");
bool t = true;
println(t == true); println(t != false); println(t == false);
"""),
    ("nan comparisons", """
float big = 1.0;
for (int i = 0; i < 400; i++) { big *= 10.0; }
float n = big - big;
println(n);
println(n < 1.0); println(n > 1.0); println(n <= 1.0); println(n >= 1.0); println(n == n); println(n != n);
if (n < 1.0) { println("lt"); } else { println("not lt"); }
if (!(n < 1.0)) { println("not lt 2"); }
if (n >= 1.0) { println("ge"); } else { println("not ge"); }
int count = 0;
while (n < 1.0) { count++; }
println(count);
"""),
    ("logic", """
int calls = 0;
bool yes() { calls++; return true; }
bool no() { calls++; return false; }
println(yes() && no()); println(no() && yes()); println(yes() || no()); println(no() || yes());
println(calls);
bool v = !yes() || (no() && yes());
println(v);
println(calls);
if (yes() && !no()) { println("both"); }
if (no() || no()) { println("never"); } else { println("neither"); }
while (no() && yes()) { println("never"); }
println(calls);
bool a = true;
bool b = false;
println(!a); println(!b); println(a && b || !b); println(!(a && b));
"""),
    ("strings", """
string s = "";
for (int i = 0; i < 5; i++) {
    s += "ab";
}
println(s);
string t = s;
s += "!";
println(t);
println(s);
s = s + s;
println(s);
string u = "x" + s + "y";
println(u);
string empty;
println(empty == "");
print("no newline");
println();
println("tab\\there");
"""),
    ("string aliasing in functions", """
string twice(string v) { v += v; return v; }
string base = "ho";
string r = twice(base);
println(base);
println(r);
global string log = "";
void note(string m) { log += m; log += ";"; }
note("a");
note("b");
println(log);
"""),
    ("globals", """
int counter = 0;
global int bonus;
void bump() { counter++; bonus = bonus + 2; }
int peek() { return counter * 10 + bonus; }
for (int i = 0; i < 3; i++) { bump(); }
println(counter);
println(bonus);
println(peek());
int g = 1;
int add_ten() { g = g + 10; return 1; }
println(g + add_ten());
println(g);
g = 5;
g += add_ten();
println(g);
float avg = 0.0;
void set_avg(float v) { avg = v; }
set_avg(2.5);
println(avg);
"""),
    ("locals shadow globals", """
int x = 1;
int f() {
    int y = x;
    int x = 5;
    return x + y;
}
println(f());
if (true) {
    int x = 9;
    println(x);
}
println(x);
"""),
    ("recursion and nested calls", """
int fib(int n) { if (n < 2) { return n; } return fib(n - 1) + fib(n - 2); }
int fact(int n) { if (n <= 1) { return 1; } else { return n * fact(n - 1); } }
int add(int a, int b) { return a + b; }
int mul3(int a, int b, int c) { return a * b * c; }
println(fib(20));
println(fact(20));
println(add(add(1, 2), add(3, add(4, 5))));
println(mul3(add(1, 1), fib(5), fact(3)));
int depth(int n) { if (n == 0) { return 0; } return 1 + depth(n - 1); }
println(depth(900));
int gcd(int a, int b) { while (b != 0) { int t = b; b = a % b; a = t; } return a; }
println(gcd(1071, 462));
"""),
    ("void functions", """
void hello(string name) { print("hi "); println(name); }
void early(int n) {
    if (n > 2) { println("big"); return; }
    println("small");
}
hello("gexo");
early(1);
early(5);
int unused(int a) { return a * 2; }
unused(4);
println("done");
"""),
    ("loops", """
int total = 0;
for (int i = 0; i < 10; i++) { total += i; }
println(total);
for (int i = 10; i > 0; i--) { total -= 1; }
println(total);
for (int i = 0; i <= 10; i++) { total += 1; }
println(total);
for (int i = 5; i >= 0; i--) { total += 100; }
println(total);
int n = 4;
for (int i = 0; i < n; i++) { n = n - 1; total += 1000; }
println(total);
println(n);
for (int i = 0; i < 0; i++) { println("never"); }
int j;
for (j = 3; j > 0; j--) { print(j); print(" "); }
println();
int k = 0;
while (k < 5) { k += 2; }
println(k);
while (false) { println("never"); }
for (int i = 0; 10 > i; i++) { total++; }
println(total);
for (int i = 0; i < 6; i = i + 2) { print(i); }
println();
float x = 0.0;
for (int i = 1; i <= 4; i++) { x += 0.5; }
println(x);
"""),
    ("nested loops in a function", """
int grid(int w, int h) {
    int sum = 0;
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < w; x++) {
            if ((x + y) % 3 == 0) { sum += x * y; } else { sum -= 1; }
        }
    }
    return sum;
}
println(grid(7, 9));
"""),
    ("if chains", """
string classify(int n) {
    if (n < 0) { return "negative"; }
    else if (n == 0) { return "zero"; }
    else if (n > 0 && n <= 10) { return "small"; }
    else { return "large"; }
}
println(classify(-3)); println(classify(0)); println(classify(7)); println(classify(70));
bool in_range(int v, int lo, int hi) { return !(v < lo) && (v <= hi || v == 100); }
println(in_range(5, 1, 10)); println(in_range(100, 1, 10)); println(in_range(0, 1, 10));
"""),
    ("defaults and compound assignment", """
int a; float b; string c; bool d;
println(a); println(b); println(c); println(d);
a += 5; a -= 2; a *= 7; a /= 2;
println(a);
b += 1.5; b -= 0.25; b *= 4.0; b /= 0.5;
println(b);
c += "z";
println(c);
"""),
    ("int overflow error", """
int x = 9223372036854775807;
println(x - 1);
println(x + 1);
"""),
    ("int overflow multiply", """
int x = 4611686018427387904;
println(x * 2);
"""),
    ("int overflow negate", """
int x = -9223372036854775807 - 1;
println(-x);
"""),
    ("int overflow divide", """
int x = -9223372036854775807 - 1;
int m = -1;
println(x % m);
println(x / m);
"""),
    ("division by zero int", """
int z = 0;
println(5 % 3);
println(5 / z);
"""),
    ("modulo by zero int", """
int z = 0;
println(5 % z);
"""),
    ("division by constant zero", """
int a = 4;
println("before");
println(a / 0);
"""),
    ("division by zero float", """
float z = 0.0;
println(1.5 / z);
"""),
    ("division of a constant by zero float", """
float z = 0.0;
println(1.0 / z);
"""),
    ("modulo by zero float", """
float z = 0.0;
println(1.5 % z);
"""),
    ("too deep recursion", """
int f(int n) { return f(n + 1); }
println("start");
println(f(0));
"""),
    ("counting loop overflow", """
int n = 0;
for (int i = 9223372036854775805; i <= 9223372036854775807; i++) { n++; }
println(n);
"""),
]


# Programs for the optimizer (compiler/codegen.py optimize_program). There is
# no recorded output: test_differential.py checks that the optimized
# bytecode prints exactly what the plain translation prints.
OPTIMIZER_PROGRAMS = [
    ("recursion past the limit calls a small helper", """
void show(int n) { if (n % 100 == 0) { println(n); } }
void rec(int n) { show(n); rec(n + 1); }
rec(0);
"""),
    ("helper inlined below a recursive function", """
int inc(int x) { return x + 1; }
int down(int n) { if (n == 0) { return 0; } return inc(down(n - 1)); }
println(down(500));
println(down(998));
println(down(999));
"""),
    ("functions that change globals", """
int g = 1;
int bump(int by) { g = g + by; return g * 10; }
int r = g + bump(5);
println(r);
println(g);
string s = "a";
void add(string t) { s += t; }
for (int i = 0; i < 3; i++) { add("b"); s += "c"; }
println(s);
float f = 0.5;
float half() { f = f / 2.0; return f; }
println(f * half() + f);
"""),
    ("constant folding and overflow", """
println(2 * 3 + 4 - 10 / 3 % 2);
println(-7 / 2); println(-7 % 2); println(7 % -2);
println(0.1 + 0.2); println(1.0 / 3.0 * 3.0); println(-0.0); println(0.0 * -1.0);
println("ab" + "cd" + "e");
println(3 < 4 && 4.5 >= 4.5 || false);
println(!(1 == 1));
println(9223372036854775807 - 1 + 1);
int big = 9223372036854775807;
println(big - 1);
println(4611686018427387904 * 2);
"""),
    ("constant division by zero", """
println("before");
int z = 0;
println(10 / 2);
println(10 % 0);
"""),
    ("branches, early returns and dead code", """
int classify(int x) {
    if (x < 0) { return -1; } else if (x == 0) { return 0; } else if (x < 10) { return 1; }
    return 2;
    println("never");
}
void loop(int n) {
    int i = 0;
    while (i < n) {
        if (i % 2 == 0) { if (i % 3 == 0) { print("a"); } else { print("b"); } } else { print("c"); }
        i++;
    }
    println();
}
for (int k = -2; k < 12; k += 3) { println(classify(k)); }
loop(10);
bool t = true;
if (t) { println("yes"); }
if (!t) { println("no"); }
while (false) { println("never"); }
for (int j = 10; j > 0; j--) { if (j == 3) { println(j); } }
void early(int x) { if (x > 0) { return; } println("not positive"); }
early(1); early(-1);
"""),
    ("strings through small functions", """
string pad(string s, int n) { string out = s; for (int i = 0; i < n; i++) { out += "."; } return out; }
string twice(string s) { return s + s; }
string t = "x";
string u = t;
u += "y";
println(t); println(u);
println(pad(twice(u), 3));
println(twice(twice("ab")) == "abababab");
string e;
println(e == "");
"""),
]

# Programs for break/continue (added with that feature).
# Their expected outputs in test_differential.py were checked by hand.
FEATURE_PROGRAMS = [
    ("break and continue", """
int i = 0;
while (true) { i++; if (i % 3 == 0) { continue; } if (i > 10) { break; } print(i); print(" "); }
println();
for (int j = 0; j < 20; j++) { if (j % 2 == 1) { continue; } if (j >= 12) { break; } print(j); }
println();
for (int j = 20; j > 0; j -= 4) { if (j == 12) { continue; } print(j); print(","); }
println();
int n = 5;
for (int j = 0; j < n; j++) { for (int k = 0; k < n; k++) { if (k == j) { break; } if (k == 1) { continue; } print(k); } print("/"); }
println();
int firstSquareOver(int limit) { int x = 1; while (true) { if (x * x > limit) { break; } x++; } return x; }
println(firstSquareOver(50));
void countdown(int from) { while (from > 0) { from--; if (from == 2) { continue; } if (from == 0) { break; } print(from); } println(); }
countdown(5);
int sumOdd(int to) { int s = 0; for (int j = 0; j <= to; j++) { if (j % 2 == 0) { continue; } s += j; } return s; }
println(sumOdd(9) + sumOdd(100));
int loops = 0;
while (loops < 3) { loops++; for (int j = 0; j < 10; j++) { if (j == loops) { break; } } continue; }
println(loops);
"""),
]
