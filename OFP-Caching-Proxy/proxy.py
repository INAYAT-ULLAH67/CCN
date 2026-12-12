# OFP1 caching proxy  (runs on Laptop B; on Laptop A while developing)
# Settings come from config.json in the same folder.
import json, os, socket, threading, time

cfg = {"origin_host": "127.0.0.1", "origin_port": 8000, "proxy_port": 9000,
       "cache_ttl": 60, "idle_timeout": 10, "origin_timeout": 5}
if os.path.exists("config.json"):
    cfg.update(json.load(open("config.json")))

MAX_LINE = 512
MAX_OBJECT = 10 * 1024 * 1024
cache = {}                       # path -> (body, time fetched)
cache_lock = threading.Lock() # it is accessed by multiple threads, so we need a lock to protect it

class Reader:
    def __init__(self, sock):
        self.sock, self.buf = sock, b""
    def read_line(self):
        while b"\n" not in self.buf:
            if len(self.buf) > MAX_LINE:
                raise ValueError("line too long")
            # when we have no data in cache to send to the client, we wait for more data from the origin server

            data = self.sock.recv(4096)
            if not data:
                return None
            # adding response header + body to the buffer, so we can read it in the next iteration of the loop
            self.buf += data
        # we remove header line from the buffer, so we can read the body in the next iteration of the loop
        line, self.buf = self.buf.split(b"\n", 1)
        if len(line) > MAX_LINE:
            raise ValueError("line too long")
        return line.decode("ascii", errors="replace").rstrip("\r")
    def read_exact(self, n):
        while len(self.buf) < n:
            data = self.sock.recv(65536)
            if not data:
                raise ConnectionError("origin closed early")
            self.buf += data
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

def send_response(sock, req_id, status, body=b"", conn="close", age=None, cache_state=None):
    head = f"OFP1 id={req_id} status={status} len={len(body)}"
    if age is not None:
        head += f" age={age}"
    if cache_state:
        head += f" cache={cache_state}"
    head += f" conn={conn}\n"
    sock.sendall(head.encode() + body)

def fetch_from_origin(req_id, path):
    """Proxy acts as a client: sends one OFP request to the origin. Returns (status, body)."""
    s = socket.create_connection((cfg["origin_host"], cfg["origin_port"]), # three way handshake  occurs here and returns a socket connected to the origin server
                                 timeout=cfg["origin_timeout"])
    try:
        # the socket has established its connection to the origin server, so we can send the request line and wait for the response
        s.sendall(f"OFP1 id={req_id} op=FETCH path={path} conn=close\n".encode()) # send the request line to the origin server, with a newline at the end
        r = Reader(s) # make an unique Reader object for this socket, so we can read lines and exact bytes from it
        head = r.read_line() # read the response header line from the origin server, e.g. "OFP1 id=1 status=200 len=68 conn=close"
        if head is None or not head.startswith("OFP1 "):
            raise ConnectionError("bad reply from origin")
        # make a dictionary of the key=value fields in the header line, e.g. {"id": "1", "status": "200", "len": "68", "conn": "close"}
        f = dict(p.split("=", 1) for p in head.split(" ")[1:] if "=" in p)
        # n is the number of bytes in the body, as reported by the origin server in the header line
        n = int(f.get("len", 0))
        # refuse objects bigger than 10 MB
        if n > MAX_OBJECT:
            raise ConnectionError("object too large")
        # read the exact number of bytes for the body
        return int(f.get("status", 502)), r.read_exact(n)
    finally:
        s.close()

def handle_request(line):
    """Returns (id, status, body, conn, age, cache_state)."""
    parts = line.split(" ") # ["OFP1", "id=1", "op=FETCH", "path=/index.html", "conn=keep"]
    if parts[0] != "OFP1":
        return "0", 505, b"", "close", None, None
    fields = {} # {"id": "1", "op": "FETCH", "path": "/index.html", "conn": "keep"}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            fields[k] = v
    req_id = fields.get("id", "0")
    conn = fields.get("conn", "close")
    if conn not in ("keep", "close"):
        conn = "close"
    if "id" not in fields or "op" not in fields or "path" not in fields:
        return req_id, 400, b"", "close", None, None
    if fields["op"] != "FETCH":
        return req_id, 405, b"", conn, None, None
    path = fields["path"]
    # FIX: a 400 is always followed by a close (spec 2.6), so the header must say conn=close
    if not path.startswith("/") or len(path) > 255 or ".." in path:
        return req_id, 400, b"", "close", None, None

    with cache_lock:
        entry = cache.get(path) # path would be "/index.html" or "/about.html" etc.  entry = (body, time fetched) or None
    if entry: # if we have a cached copy, check if it is still valid
        body, fetched = entry
        age = time.time() - fetched
        if age < cfg["cache_ttl"]:
            return req_id, 200, body, conn, int(age), "HIT"
    # if we get here, either we have no cached copy or it is stale
    try:
        status, body = fetch_from_origin(req_id, path)
    except (OSError, ConnectionError, ValueError) as e:
        print("origin error:", type(e).__name__, e, flush=True)
        return req_id, 502, b"", conn, None, None       # origin down or unreachable
    if status == 200:
        with cache_lock:
            cache[path] = (body, time.time())
        return req_id, 200, body, conn, 0, "MISS"
    if status == 404:
        with cache_lock:
            cache.pop(path, None)                       # do not keep stale copies
        return req_id, 404, b"", conn, None, None
    return req_id, 502, b"", conn, None, None

def serve_client(sock, addr):
    # make an object that can read lines and exact bytes from the socket
    reader = Reader(sock)
    sock.settimeout(cfg["idle_timeout"])
    try:
        while True:
            try:
                line = reader.read_line()
            except socket.timeout:
                send_response(sock, "0", 408)
                print(addr, "idle timeout -> 408", flush=True)
                break
            except ValueError:
                send_response(sock, "0", 400)
                break
            if line is None:
                break
            req_id, status, body, conn, age, cs = handle_request(line)
            print(addr, repr(line), "->", status, cs or "-", len(body), "bytes", flush=True)
            send_response(sock, req_id, status, body, conn, age, cs)
            if conn != "keep" or status in (400, 505):
                break
    except (ConnectionError, OSError) as e:
        print(addr, "connection error:", e, flush=True)
    finally:
        sock.close()

def main():
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", cfg["proxy_port"]))
    s.listen()
    print(f"proxy listening on {cfg['proxy_port']}, origin {cfg['origin_host']}:{cfg['origin_port']}, "
          f"cache_ttl={cfg['cache_ttl']}s", flush=True)
    while True:
        c, addr = s.accept()
        threading.Thread(target=serve_client, args=(c, addr), daemon=True).start()

if __name__ == "__main__":
    main()