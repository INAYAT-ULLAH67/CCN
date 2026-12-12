# CCN: Computer Communication Networks

Coursework, labs and projects for **CS-327 Computer Communication Networks**, part of my BE in Computer Systems Engineering at NED University of Engineering & Technology.

The repo is a working log of what I've built and studied in networking: socket programming, application-layer protocol design, packet analysis with Wireshark, and performance measurement across real hosts.

## Contents

| Folder | What it is | Status |
|---|---|---|
| [`OFP-Caching-Proxy/`](./OFP-Caching-Proxy) | Term project: a custom protocol (OFP) with an origin server, caching proxy and client | Complete |
| `labs/` | Weekly lab work | Coming soon |
| `assignments/` | Course assignments | Coming soon |

## Term Project: OFP Caching Proxy

**Option C: Mini Web Server with a Caching Proxy.**

We designed an application-layer protocol from scratch, **OFP (Object Fetch Protocol), version 1**, implemented every component directly on the socket interface (no HTTP library), and evaluated it on a real network.

### System

Three components run on three physically separate devices:

```
Client  ───►  Caching Proxy  ───►  Origin Server
(laptop)        (phone)              (laptop)
```

- **Origin server** holds the web objects.
- **Caching proxy** answers from its cache when it holds a fresh copy (a *hit*), and otherwise fetches from the origin, stores a copy and forwards it (a *miss*). If the origin is unreachable, it returns an error instead of waiting indefinitely.
- **Client** requests objects through the proxy.

### The protocol

OFP/1 is a text-based request/response protocol that runs over TCP.

- Single-line headers made of `key=value` fields, which keeps parsing simple
- One operation, `FETCH`, with HTTP-style status codes
- Length-prefixed framing (`len=<bytes>`), so several exchanges can share one connection
- Supports both **persistent** and **non-persistent** connections
- The proxy adds `cache=HIT|MISS` and `age=<seconds>` to responses

Example exchange:

```
→ OFP1 id=7 op=FETCH path=/index.html conn=keep
← OFP1 id=7 status=200 len=1523 age=12 cache=HIT conn=keep
  <1523 bytes of body>
```

### What was evaluated

- Round-trip time, throughput and fetch time
- Persistent vs non-persistent connections
- Cache hits vs cache misses
- Behaviour under failure, such as an unreachable origin server
- OFP traffic captured with Wireshark and related to the encapsulation model

### Files

| File | Purpose |
|---|---|
| `originServer.py` | Origin server |
| `proxy.py` | Caching proxy |
| `ofp_test_client.py` | Test client |
| `ofp_bench.py` | Benchmark script for the measurements |
| `make_files.py` | Generates the test objects |
| `config.json` | Host and port configuration |

### Running it

1. Edit `config.json` with the IP addresses and ports of your hosts.
2. Generate the test objects: `python make_files.py`
3. Start the origin server: `python originServer.py`
4. Start the proxy: `python proxy.py`
5. Run the client: `python ofp_test_client.py`

Requires Python 3 and uses only the standard library.

## Tools

Python · Socket programming · TCP · Wireshark · Linux

## Author

**Inayat Ullah**
3rd-year BE Computer Systems Engineering, NED University of Engineering & Technology
Interested in backend development and cybersecurity

[GitHub](https://github.com/INAYAT-ULLAH67)
