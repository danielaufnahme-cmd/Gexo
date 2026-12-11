def strings():
    target = ""
    for k in range(100):
        target += "ab"
    same = 0
    for r in range(100000):
        s = ""
        for k in range(100):
            s += "ab"
        if s == target:
            same += 1
    return same
print(strings())
