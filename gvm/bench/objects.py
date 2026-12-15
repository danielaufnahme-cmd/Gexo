class Vec:
    __slots__ = ("x", "y")

    def __init__(self, x, y):
        self.x = x
        self.y = y

    def add(self, o):
        self.x += o.x
        self.y += o.y

    def dot(self, o):
        return self.x * o.x + self.y * o.y


class Tree:
    __slots__ = ("left", "right", "key")

    def __init__(self, key):
        self.left = None
        self.right = None
        self.key = key

    def insert(self, k):
        if k < self.key:
            if self.left is None:
                self.left = Tree(k)
            else:
                self.left.insert(k)
        else:
            if self.right is None:
                self.right = Tree(k)
            else:
                self.right.insert(k)

    def sum(self):
        s = self.key
        if self.left is not None:
            s += self.left.sum()
        if self.right is not None:
            s += self.right.sum()
        return s


class Pair:
    __slots__ = ("other", "value")

    def __init__(self):
        self.other = None
        self.value = 0


def vectors(rounds):
    a = Vec(0.0, 0.0)
    step = Vec(0.5, 0.25)
    total = 0.0
    for i in range(rounds):
        a.add(step)
        total += a.dot(step)
        if a.x > 1000.0:
            a.x = 0.0
            a.y = 0.0
    return total


def trees(rounds, size):
    total = 0
    for r in range(rounds):
        t = Tree(size // 2)
        k = r
        for i in range(size):
            k = (k * 1103515245 + 12345) % 2147483648
            t.insert(k % size)
        total += t.sum() % 1000
    return total


def pairs(rounds):
    total = 0
    for r in range(rounds):
        a = Pair()
        b = Pair()
        a.other = b
        b.other = a
        a.value = r % 13
        total += b.other.value
    return total


print(vectors(20000000))
print(trees(20, 20000))
print(pairs(3000000))
