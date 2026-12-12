"""
FLOW OF THIS FILE (Python runs it top to bottom, in this order):
  STEP A  read the command line (proxy ip, port, tag)
  STEP B  define the Conn class      (only defines it, nothing runs yet)
  STEP C  define ms() and stats()    (only defines them, nothing runs yet)
  STEP D  build the list of 10 file names
  TEST 1  RTT            -> open a connection 20 times
  TEST 2  MISS vs HIT    -> 10 files fetched twice on one connection
  TEST 3  persistent vs non-persistent -> 10 files, repeated 5 times
  TEST 4  throughput     -> 1 MB and 5 MB files
Usage: python3 ofp_bench_simple.py PROXY_IP 9000 TAG
"""
import socket
import sys
import time
import statistics as st


"""
STEP A: runs first. Reads what was typed after the file name, e.g.
python3 ofp_bench_simple.py 10.57.16.166 9000 r1
"""
host = sys.argv[1]              # "10.57.16.166"
port = int(sys.argv[2])         # 9000
if len(sys.argv) > 3:
    tag = sys.argv[3]           # "r1" (must match make_files.py)
else:
    tag = ""

request_id = 0                  # counts requests: id=1, id=2, id=3 ...


"""
STEP B: the Conn class = one TCP connection to the proxy.
Nothing runs here yet. The methods run later, when a test calls
Conn() (open), c.fetch(...) (one request) or c.close() (close).
"""
class Conn:

    def __init__(self):
        # runs when you write Conn(): opens the TCP connection (3-way handshake)
        self.s = socket.create_connection((host, port), timeout=20)
        self.buf = b""          # bytes received but not used yet

    def fetch(self, path, mode):
        # runs when you write c.fetch(path, mode)
        # sends ONE request and reads ONE response
        # returns (fields of the header line, size of the body)
        global request_id
        request_id = request_id + 1

        # 1) send the request line, e.g. OFP1 id=3 op=FETCH path=/sr11.html conn=keep
        line = "OFP1 id=" + str(request_id) + " op=FETCH path=" + path + " conn=" + mode + "\n"
        self.s.sendall(line.encode())

        # 2) read bytes until a newline arrives; that first line is the response header
        while b"\n" not in self.buf:
            data = self.s.recv(4096)
            if not data:
                raise ConnectionError("closed")
            self.buf = self.buf + data

        # 3) cut the header line off; whatever is after it is the start of the body
        head, self.buf = self.buf.split(b"\n", 1)

        # 4) turn the header into a dictionary, e.g. {"status": "200", "len": "69", "cache": "MISS"}
        fields = {}
        for piece in head.decode().split(" ")[1:]:
            if "=" in piece:
                key, value = piece.split("=", 1)
                fields[key] = value

        # 5) len = number of body bytes; keep reading until all of them have arrived
        n = int(fields.get("len", 0))
        while len(self.buf) < n:
            data = self.s.recv(65536)
            if not data:
                raise ConnectionError("closed early")
            self.buf = self.buf + data

        # 6) drop the body (only its size and the timing matter);
        #    extra bytes after it belong to the next response, so keep them
        self.buf = self.buf[n:]
        return fields, n

    def close(self):
        # runs when you write c.close(): closes the socket (TCP sends FIN)
        self.s.close()


"""
STEP C: two small helper functions. They only run when a test calls them.
"""
def ms(seconds):
    # seconds -> milliseconds
    return seconds * 1000


def stats(label, values, unit="ms"):
    # takes a LIST of timings and prints ONE summary line
    print(label.ljust(34),
          "n=" + str(len(values)),
          "mean=%.1f" % st.mean(values),
          "min=%.1f" % min(values),
          "max=%.1f" % max(values),
          "sd=%.1f" % st.pstdev(values),
          unit)


"""
STEP D: build the 10 file names the tests will request.
With tag r1 the list becomes ["/sr11.html", "/sr12.html", ... "/sr110.html"].
These must exist in the origin's www folder (make_files.py r1 creates them).
"""
small = []
for i in range(1, 11):          # i = 1, 2, ... 10
    small.append("/s" + tag + str(i) + ".html")


"""
TEST 1: round-trip time.
Open a connection 20 times and time only the opening (no request is sent).
Opening = SYN, SYN-ACK, ACK, so the time is about one round trip to the proxy.
"""
rtt_list = []                   # will hold 20 numbers, in milliseconds
for _ in range(20):
    start = time.perf_counter()     # time before connecting
    c = Conn()                      # handshake happens here
    end = time.perf_counter()       # time after connecting
    rtt_list.append(ms(end - start))
    c.close()
stats("TCP connect (RTT to proxy)", rtt_list)


"""
TEST 2: cache MISS vs HIT.
ONE connection (conn=keep) is used for 20 requests.
First loop : each of the 10 files for the first time -> proxy says MISS.
Second loop: the same 10 files again                  -> proxy says HIT.
"""
c = Conn()
miss_list = []                  # times of the first fetches
hit_list = []                   # times of the second fetches

# first loop: p = "/sr11.html", then "/sr12.html", ... 10 times
for p in small:
    start = time.perf_counter()
    f, n = c.fetch(p, "keep")       # f = response fields, n = body size
    end = time.perf_counter()
    if f.get("cache") == "MISS":    # the proxy had to ask the origin
        miss_list.append(ms(end - start))
    else:
        # not a MISS: this tag was already used, so start again with a new tag
        print("warning: first fetch of", p, "was", f.get("cache"), "- use a new TAG")

# second loop: same 10 files, now they are in the proxy's cache
for p in small:
    start = time.perf_counter()
    f, n = c.fetch(p, "keep")
    end = time.perf_counter()
    if f.get("cache") == "HIT":     # answered from the proxy's cache
        hit_list.append(ms(end - start))

c.close()
if miss_list:
    stats("fetch time, cache MISS (2 KB)", miss_list)
if hit_list:
    stats("fetch time, cache HIT  (2 KB)", hit_list)


"""
TEST 3: persistent vs non-persistent.
The 10 files are cached now, so the origin is not involved.
Repeat 5 times. Each repeat times the group of 10 requests two ways:
  non-persistent: a NEW connection for every file (conn=close) -> 10 handshakes
  persistent    : ONE connection for all files (conn=keep)      -> 1 handshake
"""
nonp_list = []                  # 5 totals, non-persistent
pers_list = []                  # 5 totals, persistent

for _ in range(5):
    # non-persistent: open, fetch, close, once per file
    start = time.perf_counter()
    for p in small:
        c = Conn()
        c.fetch(p, "close")
        c.close()
    end = time.perf_counter()
    nonp_list.append(ms(end - start))

    # persistent: open once, fetch all 10, close once
    start = time.perf_counter()
    c = Conn()
    for p in small:
        c.fetch(p, "keep")
    c.close()
    end = time.perf_counter()
    pers_list.append(ms(end - start))

stats("10 objects, non-persistent (total)", nonp_list)
stats("10 objects, persistent     (total)", pers_list)


"""
TEST 4: throughput for the 1 MB file, then the 5 MB file.
For each file: open one connection, fetch once (MISS, includes the origin hop),
then fetch 3 more times (HITs).
Throughput (Mbit/s) = bytes * 8 / seconds / 1,000,000.
"""
for name in ["big1m", "big5m"]:
    path = "/" + name + tag + ".bin"
    c = Conn()

    # first fetch = MISS
    start = time.perf_counter()
    f, n = c.fetch(path, "keep")
    seconds = time.perf_counter() - start
    print(name, f.get("cache"), "status=" + f.get("status"), n, "B",
          "%.0f ms" % (seconds * 1000), "%.2f Mbit/s" % (n * 8 / seconds / 1e6))

    # three more fetches = HITs
    for _ in range(3):
        start = time.perf_counter()
        f, n = c.fetch(path, "keep")
        seconds = time.perf_counter() - start
        print(name, f.get("cache"), "status=" + f.get("status"), n, "B",
              "%.0f ms" % (seconds * 1000), "%.2f Mbit/s" % (n * 8 / seconds / 1e6))

    c.close()