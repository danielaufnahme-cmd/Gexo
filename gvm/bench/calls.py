def mix(a, b, c):
    t = a + b
    u = t * c
    return u - a

def clamp(v):
    if v > 1000:
        return v % 1000
    return v

def calls():
    acc = 0
    for i in range(5000000):
        acc = clamp(acc + mix(i % 10, 3, 2))
    return acc
print(calls())
