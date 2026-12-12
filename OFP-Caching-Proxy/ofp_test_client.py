# Sends raw OFP request lines and prints each response, with timings.  Works on Windows and Linux.
# Usage:  py ofp_test_client.py HOST PORT "request line 1" "request line 2" ...
# Several lines are sent on ONE connection, so use conn=keep to test persistent mode.
import socket, sys, time

TIMEOUT = 20   # seconds to wait for the server before giving up (a hang prints a message)

def read_line(sock, buf):
    while b"\n" not in buf:
        data = sock.recv(1024)
        if not data:
            return None, buf
        buf += data
    line, buf = buf.split(b"\n", 1)
    return line.decode(), buf

host, port, requests = sys.argv[1], int(sys.argv[2]), sys.argv[3:]

print("Connecting to", host, "port", port, "...", requests)
t0 = time.perf_counter()
try:
    s = socket.create_connection((host, port), timeout=TIMEOUT)   # three way handshake
except OSError as e:
    print("could not connect after %.0f ms: %s: %s" % ((time.perf_counter() - t0) * 1000, type(e).__name__, e))
    sys.exit(1)
print("CONNECT : %.1f ms" % ((time.perf_counter() - t0) * 1000))
s.settimeout(TIMEOUT)
buf = b""
for req in requests:
    t1 = time.perf_counter()
    try:
        s.sendall((req + "\n").encode())
        head, buf = read_line(s, buf)
        if head is None:
            print("server closed the connection")
            break
        fields = {}
        for p in head.split(" ")[1:]:        # skip "OFP1"
            if "=" in p:
                key, value = p.split("=", 1)
                fields[key] = value
        n = int(fields.get("len", 0))        # read exactly len bytes of body
        closed_early = False
        while len(buf) < n:
            data = s.recv(4096)
            if not data:                     # server closed in the middle of the body
                closed_early = True
                break
            buf += data
    except socket.timeout:
        print("REQUEST :", req)
        print("no complete reply after %d s (timed out waiting for the server)" % TIMEOUT)
        break
    except OSError as e:
        print("REQUEST :", req)
        print("connection error after %.0f ms: %s: %s" % ((time.perf_counter() - t1) * 1000, type(e).__name__, e))
        break
    elapsed = (time.perf_counter() - t1) * 1000
    body, buf = buf[:n], buf[n:]
    print("REQUEST :", req)
    print("RESPONSE:", head)
    if body:
        print("BODY    :", body[:80])
    print("TIME    : %.1f ms" % elapsed)
    print()
    if closed_early:
        print("server closed the connection before the full body arrived")
        break
s.close()