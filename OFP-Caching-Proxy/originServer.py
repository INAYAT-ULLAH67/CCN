# OFP1 origin server  (runs on the VM)
import os, socket, threading

HOST, PORT = "0.0.0.0", 8000      # 0.0.0.0 so other hosts can connect
WWW_DIR = "www"                   # folder holding the objects to serve
MAX_LINE = 512                    # max request line, bytes
IDLE_TIMEOUT = 10                 # seconds a keep connection may sit idle
MAX_OBJECT = 10 * 1024 * 1024     # 10 MB


class Reader:
    """Reads one line at a time from a TCP byte stream."""
    def __init__(self, sock):
        # sock is the TCP socket connected to this one client
        # buf holds bytes that have arrived but are not processed yet, it starts empty
        self.sock, self.buf = sock, b""
        print("Reader created for", sock.getpeername())      # client's (ip, port)

    def read_line(self):
        while b"\n" not in self.buf:       # buf = b""  -> no \n yet -> loop runs
            if len(self.buf) > MAX_LINE:   # more than 512 bytes and still no \n -> too long
                raise ValueError("line too long")
            data = self.sock.recv(1024)    # waits here, e.g. data = b"OFP1 id=1 op=FETCH path=/index.html conn=keep\n"
            if not data:                   # empty bytes means the client closed the connection
                return None
            self.buf += data               # add the new bytes to the buffer
                                           # go back to the while check: if \n is in buf the loop ends
                                           # (if the line came in pieces, the loop runs again)
        # cut at the first \n only: line = request, anything after the \n stays in self.buf
        line, self.buf = self.buf.split(b"\n", 1)
        # line     = b"OFP1 id=1 op=FETCH path=/index.html conn=keep"
        # self.buf = b""   (normally empty, because the client waits for our reply)
        if len(line) > MAX_LINE:
            raise ValueError("line too long")
        # bytes -> text, and remove a \r if the client sent \r\n
        return line.decode("ascii", errors="replace").rstrip("\r")


def send_response(sock, req_id, status, body=b"", conn="close"):
    # header line = protocol, id of the request, status code, body size, connection mode
    head = f"OFP1 id={req_id} status={status} len={len(body)} conn={conn}\n"
    # header and body go out together, the client uses len to know where the body ends
    sock.sendall(head.encode() + body)


def handle_request(line):
    """Action on receipt. Returns (id, status, body, conn_wanted)."""
    # cut the line at every space
    parts = line.split(" ")  # ["OFP1", "id=1", "op=FETCH", "path=/index.html", "conn=keep"]
    # first word is not OFP1 -> this is not our protocol -> 505
    # the server closes the connection after sending it (see serve_client)
    if parts[0] != "OFP1":
        return "0", 505, b"", "close"

    fields = {}  # {"id": "1", "op": "FETCH", "path": "/index.html", "conn": "keep"}   start empty
    for p in parts[1:]:                          # skip parts[0], it is "OFP1"
        if "=" in p:                             # only key=value pieces
            k, v = p.split("=", 1)
            fields[k] = v                        # unknown keys are stored but never used
    req_id = fields.get("id", "0")               # "0" if the client sent no id
    conn = fields.get("conn", "close")           # default is close
    if conn not in ("keep", "close"):            # anything else is treated as close
        conn = "close"
    # id, op and path must all be there, otherwise bad request (and we close)
    if "id" not in fields or "op" not in fields or "path" not in fields:
        return req_id, 400, b"", "close"
    # FETCH is the only operation we have
    if fields["op"] != "FETCH":
        return req_id, 405, b"", conn
    path = fields["path"]
    # path must start with /, be at most 255 characters and have no ".."
    # (".." could be used to get out of the www folder)
    # FIX: a 400 is always followed by a close (spec 2.6), so the header says conn=close
    if not path.startswith("/") or len(path) > 255 or ".." in path:
        return req_id, 400, b"", "close"
    full = os.path.join(WWW_DIR, path.lstrip("/"))   # "/index.html" -> www/index.html
    # no such file -> 404
    if not os.path.isfile(full):
        return req_id, 404, b"", conn
    # file bigger than 10 MB -> we refuse it (FIX: conn=close here too)
    if os.path.getsize(full) > MAX_OBJECT:
        return req_id, 400, b"", "close"
    # everything is fine: read the file as bytes and return it with 200
    with open(full, "rb") as f:
        return req_id, 200, f.read(), conn


def serve_client(sock, addr):
    # runs in its own thread, one thread for each client
    # sock is the TCP socket connected to this client, addr is the client's (ip, port)

    # every client gets its own Reader, so its own empty buffer
    reader = Reader(sock)
    # recv() will give up after IDLE_TIMEOUT seconds with no data
    sock.settimeout(IDLE_TIMEOUT)
    try:
        while True:                              # one pass = one request and one response
            try:
                # wait here for the next request line from this client
                line = reader.read_line()
            except socket.timeout:
                send_response(sock, "0", 408, conn="close")   # idle too long
                print(addr, "idle timeout -> 408")
                break
            except ValueError:
                send_response(sock, "0", 400, conn="close")   # line over 512 bytes
                break
            if line is None:                     # client closed the connection
                break
            req_id, status, body, conn = handle_request(line)
            print(addr, repr(line), "->", status, len(body), "bytes")
            send_response(sock, req_id, status, body, conn)
            # stop if the client wanted close, or if the request was broken (400, 505)
            # only conn=keep with a good request goes back to wait for the next request
            if conn != "keep" or status in (400, 505):
                break
    except (ConnectionError, OSError) as e:
        # the connection broke while we were reading or sending
        print(addr, "connection error:", e)
    finally:
        # runs on every exit, so the socket always gets closed
        sock.close()


def main():
    # first run: make the www folder and a small index.html so there is something to serve
    if not os.path.isdir(WWW_DIR):
        os.makedirs(WWW_DIR)
        with open(os.path.join(WWW_DIR, "index.html"), "w") as f:
            f.write("<html><body><h1>Hello from the OFP origin server</h1></body></html>\n")
    # Create the listening ("server") socket. It is a TCP socket (IPv4, stream).
    s = socket.socket()

    # Allow the port to be reused straight after the server stops, so a restart
    # does not fail with "Address already in use".
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    # Give the socket its address: an IP address and a port, passed as one tuple.
    # HOST = "0.0.0.0" means accept connections on any network interface of this machine,
    # so other hosts (the proxy) can reach it. PORT = 8000 is the port clients connect to.
    s.bind((HOST, PORT))

    # Start listening: the OS now completes TCP handshakes for clients that connect and
    # queues them. Data is sent and received on the separate socket that accept() returns.
    s.listen()
    print(f"origin server listening on {PORT}, serving ./{WWW_DIR}", flush=True)
    while True:
        # accept() waits until a client has connected, then returns the first one in the queue.
        # c is a new socket for that client, addr is its (ip, port).
        c, addr = s.accept()
        # target=serve_client has no (), we pass the function itself, args are its inputs
        # daemon=True: threads die on exit, so Ctrl+C stops the server immediately
        threading.Thread(target=serve_client, args=(c, addr), daemon=True).start()


if __name__ == "__main__":
    main()