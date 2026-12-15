import math


def sqrts(n):
    total = 0.0
    for i in range(n):
        total += math.sqrt(1.0 * i)
    return total


def floors(n):
    total = 0
    for i in range(n):
        total += int(math.floor(i * 0.5))
    return total


def attributes(n):
    total = 0.0
    for i in range(n):
        total += math.pi
    return total


print(sqrts(1000000))
print(floors(1000000))
print(attributes(1000000))
