def sieve(n):
    composite = [False] * (n + 1)
    count = 0
    for i in range(2, n + 1):
        if not composite[i]:
            count += 1
            for j in range(i * i, n + 1, i):
                composite[j] = True
    return count

def stack(rounds):
    s = []
    total = 0
    for r in range(rounds):
        for i in range(1000):
            s.append(i * r % 97)
        while len(s) > 0:
            total += s.pop()
    return total

def small(rounds):
    total = 0
    for r in range(rounds):
        xs = [r, r + 1, r + 2, r % 7]
        fs = [0.0] * 8
        fs[r % 8] = 1.5
        total += xs[3] + len(fs)
    return total

print(sieve(5000000))
print(stack(5000))
print(small(2000000))
