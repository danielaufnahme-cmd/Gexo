total = 0
count = 0
def bump():
    global count
    count += 1
for i in range(20000000):
    total = total + i % 13
    if i % 1000 == 0:
        bump()
print(total)
print(count)
