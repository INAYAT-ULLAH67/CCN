#
# Creates the test objects in ./www  (re-run with --fresh to get new names so the proxy cache is cold)
import os, sys
os.makedirs("www", exist_ok=True)
tag = sys.argv[1] if len(sys.argv) > 1 else ""
for i in range(1, 11):                                   # 10 small objects, ~2 KB each
    open(f"www/s{tag}{i}.html", "wb").write(b"<html>" + (b"x" * 2000) + b"</html>\n")
for name, size in (("big1m", 1 << 20), ("big5m", 5 << 20)):   # large objects for throughput
    open(f"www/{name}{tag}.bin", "wb").write(os.urandom(size))
print("created in ./www with tag", repr(tag))
