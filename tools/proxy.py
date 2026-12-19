#!/usr/bin/env python3
"""Logging forward proxy. Records (t_ns, direction, bytes) for every chunk relayed."""
import asyncio, json, os, sys, time, socket

LOG_DIR = os.environ.get("PROXY_LOG_DIR", "/workspace/ta/rawlogs")
os.makedirs(LOG_DIR, exist_ok=True)
_t0 = time.monotonic_ns()


class Session:
    def __init__(self, tag):
        self.tag = tag
        self.start = time.monotonic_ns()
        self.path = os.path.join(LOG_DIR, f"{tag}-{time.time_ns()}.jsonl")
        self.fh = open(self.path, "w", buffering=1)

    def add(self, direction, n):
        self.fh.write(f"{time.monotonic_ns() - self.start},{direction},{n}\n")

    def flush(self):
        try:
            self.fh.close()
        except Exception:
            pass


class Proxy:
    def __init__(self, keyfile):
        self.keyfile = keyfile

    def tag(self):
        try:
            with open(self.keyfile) as f:
                return f.read().strip() or "untagged"
        except FileNotFoundError:
            return "untagged"


async def pipe(reader, writer, sess, direction):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            sess.add(direction, len(data))
            writer.write(data)
            await writer.drain()
    except (ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def handle(creader, cwriter, proxy):
    head = await creader.readuntil(b"\r\n\r\n")
    first = head.split(b"\r\n", 1)[0].decode(errors="replace")
    method, target, _ = first.split(" ") if first.count(" ") >= 2 else ("", "", "")
    if method.upper() != "CONNECT":
        cwriter.write(b"HTTP/1.1 405 Only CONNECT\r\n\r\n")
        await cwriter.drain()
        cwriter.close()
        return
    host, _, port = target.partition(":")
    port = int(port or 443)
    try:
        sreader, swriter = await asyncio.open_connection(host, port)
    except Exception:
        cwriter.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
        await cwriter.drain()
        cwriter.close()
        return
    cwriter.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    await cwriter.drain()
    sess = Session(proxy.tag() or f"conn-{int(time.time())}")
    await asyncio.gather(
        pipe(creader, swriter, sess, "s"),
        pipe(sreader, cwriter, sess, "r"),
    )
    sess.flush()


async def main():
    port = int(os.environ.get("PROXY_PORT", "8081"))
    keyfile = os.environ.get("PROXY_KEYFILE", "/tmp/proxy_tag")
    proxy = Proxy(keyfile)
    server = await asyncio.start_server(lambda r, w: handle(r, w, proxy), "127.0.0.1", port)
    print(f"proxy on 127.0.0.1:{port} logging to {LOG_DIR}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
