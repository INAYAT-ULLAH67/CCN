import time
start = time.perf_counter()
print("start", start)
# ... do something ...
end = time.perf_counter()
print("end", end)
elapsed = end - start      # seconds the "something" took
print("elapsed", elapsed)