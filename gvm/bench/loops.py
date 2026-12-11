def loops():
    total = 0
    for i in range(5000):
        for j in range(10000):
            total = total + (i + j) % 7
    return total
print(loops())
