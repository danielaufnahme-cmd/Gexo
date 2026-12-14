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

# Programs for break/continue, const and char (added with those features).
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
    ("constants", """
const int MAX = 4;
const float RATE = 1.5;
const string NAME = "gexo";
const bool LOUD = false;
global const char MARK = '#';
int scale(int x) { return x * MAX; }
float fee(int n) { return n * RATE; }
string tag(string s) { return NAME + ":" + s; }
int triangle(int n) { const int start = 1; int total = 0; for (int k = start; k <= n; k++) { total += k; } return total; }
println(scale(3)); println(fee(MAX)); println(tag("x"));
for (int k = 0; k < MAX; k++) { print(k); }
println();
if (LOUD) { println("loud"); } else { println("quiet"); }
println(triangle(MAX));
const int BIG = scale(MAX) + triangle(10);
println(BIG);
println(MARK);
const int NEG = -9223372036854775807;
println(NEG - 1);
"""),
    ("chars", """
char a = 'a';
char quote = '\\'';
char back = '\\\\';
char nl = '\\n';
char tab = '\\t';
char none;
println(a); print(quote); print(back); print(tab); print(nl);
println(int(none)); println(int(a)); println(int('é')); println(int('😀'));
println(a < 'b'); println('b' <= a); println(a > 'Z'); println(a >= a); println(a == 'a'); println(a != quote);
string s = "<" + a + ">";
s = a + s;
s += a;
s += '!';
println(s);
char shift(char c, int by) { return char(int(c) + by); }
global char last = 'a';
void remember(char c) { last = c; }
string word = "";
for (int k = 0; k < 5; k++) { word += shift('A', k * 2); remember(shift(last, 1)); }
println(word); println(last);
println(char(955)); println("" + char(128512) + '!');
int count = 0;
for (int code = int('a'); code <= int('z'); code++) { char c = char(code); if (c == 'e' || c == 'i' || c == 'o') { continue; } if (c > 'q') { break; } count++; }
println(count);
"""),
    ("invalid char error", """
char ok = char(65);
println(ok);
int code = 1114111 + 1;
println(char(code));
"""),
]

# Array programs: (name, source, expected output). Every way of running
# (see test_differential.py WAYS) must print exactly the expected text.
ARRAY_PROGRAMS = [
    ("array basics", """
int[] xs = [1, 2, 3];
println(xs); println(len(xs)); println(xs[0] + xs[2]);
xs[1] = 20; xs[0] += 5; xs[2]++; xs[2]--; xs[2]--;
println(xs);
xs.push(7); println(len(xs)); println(xs.pop()); println(xs);
int[] e = [];
println(e); println(len(e));
int[] z = new int[3];
println(z);
""", "[1, 2, 3]\n3\n4\n[6, 20, 2]\n4\n7\n[6, 20, 2]\n[]\n0\n[0, 0, 0]\n"),
    ("array element types", """
float[] fs = [1.5, -0.25];
fs[0] *= 2.0; fs.push(100000000000000000000.0);
println(fs);
bool[] bs = new bool[2];
bs[1] = !bs[0];
println(bs);
string[] ss = new string[2];
ss[0] += "ab"; ss[1] = ss[0] + "c";
ss.push("d");
println(ss); println(ss[1]); println(ss.pop() + ss.pop());
println(ss);
""", '[3.0, -0.25, 1e+20]\n[false, true]\n["ab", "abc", "d"]\nabc\ndabc\n["ab"]\n'),
    ("arrays are references", """
int[] a = [1, 2];
int[] b = a;
b[0] = 9;
println(a);
println(a == b); println(a != b); println(a == [9, 2]);
void fill(int[] t, int v) { for (int i = 0; i < len(t); i++) { t[i] = v; } }
fill(a, 4);
println(b);
int[] grow(int[] t) { t.push(len(t)); return t; }
println(grow(grow(a)) == a); println(a);
""", "[9, 2]\ntrue\nfalse\nfalse\n[4, 4]\ntrue\n[4, 4, 2, 3]\n"),
    ("global arrays", """
global int[] log;
void note(int v) { log.push(v); }
int[] counts = new int[3];
void count(int i) { counts[i]++; }
for (int i = 0; i < 10; i++) { note(i * i); count(i % 3); }
println(log); println(counts);
int[] other = [];
void swap() { int[] t = log; log = other; other = t; }
swap();
println(log); println(len(other));
""", "[0, 1, 4, 9, 16, 25, 36, 49, 64, 81]\n[4, 3, 3]\n[]\n10\n"),
    ("nested arrays", """
int[][] grid = new int[3][];
for (int i = 0; i < 3; i++) { grid[i] = new int[i + 1]; grid[i][i] = i + 1; }
println(grid);
grid[2][0] += 7;
grid[0].push(5);
println(grid[2]); println(grid[0]);
string[][] words = [["a"], [], ["b", "c"]];
words[1].push("x");
println(words);
int[][] same = [grid[1], grid[1]];
same[0][0] = 42;
println(same); println(grid[1]);
""", '[[1], [0, 2], [0, 0, 3]]\n[7, 0, 3]\n[1, 5]\n[["a"], ["x"], ["b", "c"]]\n[[42, 2], [42, 2]]\n[42, 2]\n'),
    ("for-each loops", """
int[] xs = [3, 1, 4];
int sum = 0;
for (int x : xs) { sum += x; }
println(sum);
for (string s : ["a", "b"]) { print(s); }
println();
int[] grow = [1];
for (int g : grow) { if (g < 4) { grow.push(g + 1); } }
println(grow);
for (int[] row : [[1], [2, 3]]) { println(len(row)); }
""", "8\nab\n[1, 2, 3, 4]\n1\n2\n"),
    ("evaluation order with calls", """
global int[] g = [1, 2, 3];
global int k = 0;
int bump() { k++; g = [10, 20, 30]; return k; }
println(g[bump()]);
g = [1, 2, 3];
k = 0;
g[k] = bump();
println(g);
int[] h = [5, 6];
int t = h[0] + bump();
println(t);
""", "2\n[10, 20, 30]\n7\n"),
    ("optimizer keeps aliasing", """
int[] first(int[] a) { return a; }
int[] a = [1];
int[] b = first(a);
int[] c = b;
c[0] = 2;
int x = a[0];
b[0] = 3;
println(x); println(a[0]); println(c[0]);
int read(int[] t) { return t[0]; }
void put(int[] t, int v) { t[0] = v; }
put(a, 8);
println(read(c));
int y = read(a);
put(b, 9);
println(y + read(a));
""", "2\n3\n3\n8\n17\n"),
    ("index out of bounds", """
int[] xs = [1, 2, 3];
println(xs[2]);
int i = 3;
println(xs[i]);
""", "3\nRuntime error: index 3 is out of bounds for length 3 at line 5, column 9\n"),
    ("negative index", """
int[] xs = [1];
xs[-1] = 4;
""", "Runtime error: index -1 is out of bounds for length 1 at line 3, column 1\n"),
    ("pop on an empty array", """
string[] xs = ["a"];
println(xs.pop());
println(xs.pop());
""", "a\nRuntime error: pop() on an empty array at line 4, column 9\n"),
    ("negative array size", """
int n = 0 - 2;
float[] xs = new float[n];
""", "Runtime error: negative array size -2 at line 3, column 14\n"),
    ("error inside a function", """
int at(int[] t, int i) { return t[i]; }
int[] xs = [1];
println(at(xs, 0));
println(at(xs, 1));
""", "1\nRuntime error: index 1 is out of bounds for length 1 at line 2, column 33\n"),
    ("many arrays", """
int total = 0;
int[][] keep = new int[4][];
for (int i = 0; i < 20000; i++) {
    int[] xs = new int[50];
    xs[i % 50] = i;
    string[] s = ["a", "b"];
    s.push("c");
    keep[i % 4] = [i];
    total += xs[i % 50] + len(s);
}
println(total); println(keep);
""", "200050000\n[[19996], [19997], [19998], [19999]]\n"),
]


# Programs that mix the newer features: arrays with char, break/continue,
# const, the standard library and modules. (name, source, expected output,
# extra module files {file name: source} or None). Outputs checked by hand.
MIXED_PROGRAMS = [
    ("char arrays", """
char[] cs = ['g', 'e', 'x', 'o'];
println(cs);
cs[0] = 'G';
cs.push('!');
print(cs);
println();
char last = cs.pop();
println(last);
char[] blank = new char[2];
println(int(blank[0]) + len(blank));
char[][] grid = [['a', 'b'], [], ['\\n']];
println(len(grid[2]));
grid[1].push(char(int('a') + 25));
println(grid[1]);
string word = "";
for (char c : cs) { word += c; }
string[] words = [word];
words[0] += '?';
println(words);
char[] letters = [];
for (int i = 0; i < 5; i++) { letters.push(char(int('a') + i)); }
println(letters);
println(letters[4] > letters[0]);
"""
     , "['g', 'e', 'x', 'o']\n['G', 'e', 'x', 'o', '!']\n!\n2\n1\n['z']\n[\"Gexo?\"]\n['a', 'b', 'c', 'd', 'e']\ntrue\n", None),
    ("break and continue in for-each", """
int[] xs = [5, -1, 7, 0, 9, 3];
int total = 0;
for (int x : xs) { if (x < 0) { continue; } if (x == 0) { break; } total += x; }
println(total);
int[][] rows = [[1, 2, 3], [4, -5, 6], [7, 8, 9]];
for (int[] row : rows) {
    if (row[0] == 7) { continue; }
    for (int v : row) { if (v < 0) { break; } print(v); print(" "); }
    println();
}
int find(string[] names, string wanted) {
    int i = 0;
    for (string n : names) { if (n == wanted) { break; } i++; }
    return i;
}
println(find(["a", "b", "c"], "b"));
println(find(["a", "b", "c"], "z"));
int rounds = 0;
while (true) {
    rounds++;
    for (int x : xs) { if (x == 7) { break; } }
    if (rounds == 3) { break; }
}
println(rounds);
int[] grow = [1];
for (int g : grow) { if (g < 4) { grow.push(g + 1); continue; } println(g); }
println(len(grow));
"""
     , "12\n1 2 3 \n4 \n1\n3\n3\n4\n4\n", None),
    ("arrays with math and strings", """
import math;
import strings;
float[] roots = new float[4];
for (int i = 0; i < len(roots); i++) { roots[i] = math.sqrt(math.to_float(i * i)); }
println(roots);
string[] parts = ["  ab ", "Cd", " e"];
for (int i = 0; i < len(parts); i++) { parts[i] = strings.upper(strings.trim(parts[i])); }
println(parts);
int[] lengths = [];
for (string p : parts) { lengths.push(strings.len(p)); }
println(lengths);
println(len(parts) + strings.len("héllo"));
string csv = "10,20,x,40";
int[] numbers = [];
int start = 0;
for (int i = 0; i <= strings.len(csv); i++) {
    if (i < strings.len(csv) && strings.substring(csv, i, i + 1) != ",") { continue; }
    string piece = strings.substring(csv, start, i);
    start = i + 1;
    if (piece == "x") { continue; }
    numbers.push(strings.to_int(piece));
}
println(numbers);
println(math.pow(2, len(numbers)));
"""
     , "[0.0, 1.0, 2.0, 3.0]\n[\"AB\", \"CD\", \"E\"]\n[2, 2, 1]\n8\n[10, 20, 40]\n8\n", None),
    ("const arrays", """
const int N = 3;
const int[] SQUARES = [0, 1, 4];
const string[] NAMES = ["a", "b"];
void grow() { SQUARES.push(len(SQUARES) * len(SQUARES)); }
grow();
grow();
SQUARES[0] = -1;
println(SQUARES);
int[] alias = SQUARES;
alias.pop();
println(len(SQUARES));
int[] zeros = new int[N];
println(zeros);
void f() {
    const char[] VOWELS = ['a', 'e'];
    VOWELS.push('i');
    println(VOWELS);
}
f();
f();
for (string n : NAMES) { print(n); }
println();
"""
     , "[-1, 1, 4, 9, 16]\n4\n[0, 0, 0]\n['a', 'e', 'i']\n['a', 'e', 'i']\nab\n", None),
    ("arrays in an imported module", """
import stack;
import strings;
stack.push(3);
stack.push(4);
println(stack.items);
println(len(stack.items));
println(stack.doubled(stack.items));
println(stack.sum([1, 2, 3]));
println(stack.pop());
stack.items[0] = 9;
stack.items.push(5);
println(stack.items);
string[] ns = stack.NAMES;
ns.push(strings.upper("two"));
println(stack.NAMES);
for (int x : stack.items) { if (x == 9) { continue; } println(x); }
println(stack.first_char(["xy", "z"]));
"""
     , "[3, 4]\n2\n[6, 8]\n6\n4\n[9, 5]\n[\"zero\", \"one\", \"TWO\"]\n5\n['x', 'z']\n", {"stack.gx": """
import strings;
global int[] items = [];
const string[] NAMES = ["zero", "one"];
void push(int x) { items.push(x); }
int pop() { return items.pop(); }
int[] doubled(int[] xs) { int[] out = []; for (int x : xs) { out.push(x * 2); } return out; }
int sum(int[] xs) { int s = 0; for (int x : xs) { s += x; } return s; }
char[] first_char(string[] words) {
    char[] out = [];
    for (string w : words) { if (strings.len(w) == 0) { continue; } out.push('x'); }
    out[len(out) - 1] = 'z';
    return out;
}
"""}),
]


# Classes: (name, source, expected output, other files or None). Each runs
# all eight ways.
CLASS_PROGRAMS = [
    ("class basics", """
class Point {
    int x;
    int y = 3;
    Point next;
    int[] tags;
    Point(int x, int y) { this.x = x; this.y = y; }
    int sum() { return x + y; }
    void move(int dx) { this.x += dx; x++; }
    int twice() { return sum() * 2; }
}
Point p = new Point(1, 2);
println(p.sum());
p.x = 5;
p.move(2);
Point[] ps = [p, new Point(3, 4), null];
ps[0].next = p;
ps[0].next.x++;
ps[1].tags.push(7);
Point q = null;
println(q == null);
for (Point r : ps) { println(r); }
new Point(1, 2).move(3);
Point[] e = new Point[2];
println(e);
println(p.twice());
println(p == ps[0]);
println(new Point(0, 0) == new Point(0, 0));
""", "3\ntrue\nPoint{x: 9, y: 2, next: Point{...}, tags: []}\nPoint{x: 3, y: 4, next: null, tags: [7]}\nnull\n"
     "[null, null]\n22\ntrue\nfalse\n", None),
    ("lists, trees and fields of every type", """
import strings;
class Node {
    int value;
    Node next;
    Node(int value, Node next) { this.value = value; this.next = next; }
    int sum() { if (next == null) { return value; } return value + next.sum(); }
}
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
    void walk() {
        if (left != null) { left.walk(); }
        print(key);
        print(" ");
        if (right != null) { right.walk(); }
    }
}
class Person {
    string name = "anon";
    float height;
    bool active = true;
    char initial = 'a';
    char[] letters;
    string[] tags;
    Person() {}
    string greet() { return "Hi " + name + "!"; }
}
Node head = null;
for (int i = 1; i <= 50; i++) { head = new Node(i, head); }
println(head.sum());
int total = 0;
Node n = head;
while (n != null) { total += n.value; n = n.next; }
println(total);
Tree t = new Tree(50);
for (int k : [30, 70, 20, 40, 60, 80, 35]) { t.insert(k); }
println(t.size());
t.walk();
println();
Person p = new Person();
println(p);
p.name = "Ann";
p.height = 1.75;
p.letters = ['x', 'y'];
p.tags.push("a");
p.name += "!";
p.initial = 'Z';
p.active = !p.active;
println(p.greet());
println(p);
println(strings.len(p.name) + len(p.tags));
Node cyc = new Node(1, null);
cyc.next = cyc;
println(cyc);
""", "1275\n1275\n8\n20 30 35 40 50 60 70 80 \n"
     "Person{name: \"anon\", height: 0.0, active: true, initial: 'a', letters: [], tags: []}\nHi Ann!!\n"
     "Person{name: \"Ann!\", height: 1.75, active: false, initial: 'Z', letters: ['x', 'y'], tags: [\"a\"]}\n"
     "5\nNode{value: 1, next: Node{...}}\n", None),
    ("objects in globals, parameters and returns", """
class Counter {
    int n;
    string log;
    void add(int k) { n += k; log += "+"; }
}
global Counter shared = new Counter();
Counter make(int start) { Counter c = new Counter(); c.n = start; return c; }
void bump(Counter c) { c.add(1); shared.add(10); }
Counter c = make(5);
bump(c);
bump(c);
println(c);
println(shared);
Counter[] all = [c, shared, make(0)];
int sum = 0;
for (Counter each : all) { sum += each.n; }
println(sum);
Counter swap = all[0];
all[0] = all[1];
all[1] = swap;
println(all[0].n);
""", "Counter{n: 7, log: \"++\"}\nCounter{n: 20, log: \"++\"}\n27\n20\n", None),
    ("null object errors", """
class Box { int v; Box inner; int get() { return inner.v; } }
Box b = new Box();
b.inner = new Box();
b.inner.v = 4;
println(b.get());
b.inner = null;
println(b.inner == null);
println(b.get());
println("not reached");
""", "4\ntrue\nRuntime error: null object at line 2, column 50\n", None),
    ("method on a null array element", """
class A { void hi() { println("hi"); } }
A[] xs = new A[2];
xs[0] = new A();
xs[0].hi();
xs[1].hi();
""", "hi\nRuntime error: null object at line 6, column 1\n", None),
    ("classes in an imported module", """
import shapes;
shapes.Circle c = new shapes.Circle(2.0);
println(c.area());
println(c);
shapes.Circle[] cs = [c, shapes.unit()];
cs[1].r = 3.5;
println(shapes.total(cs));
shapes.Box b = new shapes.Box();
b.inner = c;
println(b);
println(shapes.count);
""", "12.0\nCircle{r: 2.0}\n48.75\nBox{inner: Circle{r: 2.0}, self: null}\n2\n", {"shapes.gx": """
global int count = 0;
class Circle {
    float r;
    Circle(float r) { this.r = r; count++; }
    float area() { return 3.0 * r * r; }
}
class Box { Circle inner; Box self; }
Circle unit() { return new Circle(1.0); }
float total(Circle[] cs) { float t = 0.0; for (Circle c : cs) { t += c.area(); } return t; }
"""}),
]


# Python imports (compiler/py_imports.py): (name, source, expected output,
# other files or None). Only standard modules and a local .py file, so they
# run anywhere Python runs.
PY_HELPER = '''def greet(name):
    return "Hello, " + name + "!"


def pair(a, b):
    return [a, b]


def nothing():
    return None


def say(*parts):
    print(*parts)


class Box:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value
'''

PY_PROGRAMS = [
    ("python modules and conversions", """
import py.math;
import py.json as js;

float r = math.sqrt(2.0);
println(r);
println(math.pi);
int f = math.floor(2.5);
println(f + 1);
println(js.dumps([1, 2, 3]));
string text = js.dumps(["a", "b"]);
println(text + "!");
println(js.dumps([true, false]));
println(js.dumps([[1.5], [2.5, 3.5]]));
println(js.dumps(['g', 'x']));
println(float(math.e) > 2.7);
println(string(math.tau));
println(bool(js.loads("[]")));
println(int(js.loads("41")) + 1);
py five = py(5);
println(five == 5);
println(five != 6);
println(five == five);
""", "1.4142135623730951\n3.141592653589793\n3\n[1, 2, 3]\n[\"a\", \"b\"]!\n[true, false]\n[[1.5], [2.5, 3.5]]\n[\"g\", \"x\"]\ntrue\n6.283185307179586\nfalse\n42\ntrue\ntrue\ntrue\n", None),
    ("python objects, None and iteration", """
import py.helper;
import py.builtins as b;

class Holder {
    py value;
    py[] many;
}

py twice(py x) {
    return x.__mul__(2);
}

string name(py p) {
    return p;
}

println(helper.greet("Gexo"));
py box = helper.Box(42);
int v = box.get();
println(v + 1);
println(box.value);
py items = helper.pair(1, "x");
println(items);
println(items[0]);
println(len(items));
for (py item : items) {
    println(item);
}
int total = 0;
for (int n : b.range(5)) {
    total += n;
}
println(total);
py none = helper.nothing();
println(none == null);
println(none);
println(box != null);
Holder h = new Holder();
println(h.value);
h.value = box;
h.many = [box, null, b.len("abc")];
println(h.value.get());
println(h.many[2]);
py root = b.abs;
println(root(-3));
helper.say("from python", 1, 2.5, true, 'c', null);
println("after python");
println(name(b.str(123)));
py d = b.dict();
d.__setitem__("k", [1, 2]);
println(d["k"]);
println(twice(py(21)));
""", "Hello, Gexo!\n43\n42\n[1, 'x']\n1\n2\n1\nx\n10\ntrue\nnull\ntrue\nnull\n42\n3\n3\nfrom python 1 2.5 True c None\nafter python\n123\n[1, 2]\n42\n", {"helper.py": PY_HELPER}),
    ("python exception", """
import py.builtins as b;

int code(string text) {
    return b.ord(text);
}
println(code("A") + 1);
println(code("AB"));
println("not reached");
""", "66\nRuntime error: Python error: TypeError: ord() expected a character, but string of length 2 found at line 5, column 12\n", None),
    ("python conversion error", """
import py.json;
py value = json.loads("[1]");
println("before");
int n = value;
""", "before\nRuntime error: Python error: TypeError: int() argument must be a string, a bytes-like object or a real number, not 'list' at line 5, column 9\n", None),
    ("python values and the collector", """
import py.builtins as b;
int total = 0;
py last = null;
for (int i = 0; i < 20000; i++) {
    py chunk = b.bytearray(100);
    py pair = b.list([i, i]);
    total += len(chunk) + len(pair);
    last = pair;
}
println(total);
println(last);
""", "2040000\n[19999, 19999]\n", None),
]
