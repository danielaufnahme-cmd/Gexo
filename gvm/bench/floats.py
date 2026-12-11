def series():
    total = 0.0
    x = 1.0
    for i in range(1, 10000001):
        total += 1.0 / (i * 2.0 - 1.0)
        x = x * 0.999999 + 0.000001
        if i % 2 == 0:
            total -= 0.5 / i
    return total + x
print(series())
