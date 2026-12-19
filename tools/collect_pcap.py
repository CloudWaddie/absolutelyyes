#!/usr/bin/env python3
"""Collect WF traces with root packet capture.

Chromium (headless, QUIC disabled) -> wire. tcpdump captures TCP/443 during each
visit window; packets with payload are written as "ts_ns,s|r,payload_bytes".
"""
import argparse, asyncio, json, os, random, struct, subprocess, sys, time
import yaml
from playwright.async_api import async_playwright

CAPDIR = "/tmp"


def start_cap():
    cap = os.path.join(CAPDIR, f"wfcap-{os.getpid()}-{time.time_ns()}.pcap")
    p = subprocess.Popen(["sudo", "-n", "tcpdump", "-i", "any", "-n", "-s", "0",
                          "-w", cap, "-U", "tcp", "port", "443"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.7)
    return p, cap


def stop_cap(p):
    p.terminate()
    try:
        p.wait(timeout=5)
    except Exception:
        p.kill()
    subprocess.run(["sudo", "-n", "pkill", "-x", "tcpdump"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.2)


def parse_pcap(path):
    """Return [(ts_float, 's'|'r', payload_len)] for payload-bearing TCP/443 packets."""
    ev = []
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return ev
    if len(data) < 24:
        return ev
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4"):
        endian, nano = "<", magic == b"\xa1\xb2\xc3\xd4"
    elif magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"):
        endian, nano = "<", False
    else:
        return ev
    linktype = struct.unpack(endian + "I", data[20:24])[0]
    l3off = {1: 14, 113: 16, 276: 20, 0: 4, 101: 0, 228: 0}.get(linktype, 14)
    off = 24
    while off + 16 <= len(data):
        ts_s, ts_us, incl, orig = struct.unpack(endian + "IIII", data[off:off + 16])
        off += 16
        pkt = data[off:off + incl]
        off += incl
        if len(pkt) < l3off + 20:
            continue
        ts = ts_s + (ts_us / 1e9 if nano else ts_us / 1e6)
        ip = pkt[l3off:]
        ver = ip[0] >> 4
        if ver == 4:
            ihl = (ip[0] & 0x0F) * 4
            if len(ip) < ihl + 20 or ip[9] != 6:
                continue
            total = struct.unpack(">H", ip[2:4])[0]
            tcp = ip[ihl:]
            l4total = total - ihl
        elif ver == 6:
            if len(ip) < 40 + 20 or ip[6] != 6:
                continue
            l4total = struct.unpack(">H", ip[4:6])[0]
            tcp = ip[40:]
        else:
            continue
        doff = (tcp[12] >> 4) * 4
        sport, dport = struct.unpack(">HH", tcp[0:4])
        payload = l4total - doff
        if payload <= 0:
            continue
        ev.append((ts, "r" if sport == 443 else "s", payload))
    ev.sort(key=lambda e: e[0])
    return ev


async def visit(page, url, wait_ms, cap_ms):
    try:
        await page.goto(url, wait_until="load", timeout=cap_ms)
    except Exception:
        pass
    try:
        await page.wait_for_load_state("networkidle", timeout=wait_ms)
    except Exception:
        pass
    await page.wait_for_timeout(1000)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sites", default="/workspace/ta/sites.yaml")
    ap.add_argument("--out", default="/workspace/ta/data/own")
    ap.add_argument("--visits", type=int, default=10)
    ap.add_argument("--subpages", type=int, default=4)
    ap.add_argument("--unmonitored-visits", type=int, default=2)
    ap.add_argument("--only", default="")
    ap.add_argument("--only-unmonitored", action="store_true")
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--wait-ms", type=int, default=8000)
    ap.add_argument("--cap-ms", type=int, default=30000)
    a = ap.parse_args()

    cfg = yaml.safe_load(open(a.sites))
    os.makedirs(a.out, exist_ok=True)
    meta_path = os.path.join(a.out, "sites.json")
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {"monitored": {}, "unmonitored": []}

    jobs = []
    if not a.only_unmonitored:
        only = {int(x) for x in a.only.split(",") if x.strip()} if a.only else None
        for s in cfg["monitored"]:
            if only is not None and s["id"] not in only:
                continue
            meta["monitored"][str(s["id"])] = {k: s[k] for k in ("domain", "category", "paths")}
            for sub in range(min(a.subpages, len(s["paths"]))):
                url = f"https://{s['domain']}{s['paths'][sub]}"
                for v in range(a.visits):
                    jobs.append((str(s["id"]), sub, v, url))
    else:
        for i, dom in enumerate(cfg["unmonitored"]):
            cid = f"u{i:03d}"
            if cid not in meta["unmonitored"]:
                meta["unmonitored"].append(cid)
            for v in range(a.unmonitored_visits):
                jobs.append((cid, 0, v, f"https://{dom}/"))
    meta.setdefault("unmonitored_domains", {})
    for i, dom in enumerate(cfg["unmonitored"]):
        meta["unmonitored_domains"][f"u{i:03d}"] = dom
    json.dump(meta, open(meta_path, "w"), indent=1)

    random.seed(0)
    random.shuffle(jobs)
    jobs = [j for i, j in enumerate(jobs) if i % a.shards == a.shard]
    print(f"{len(jobs)} visits queued (shard {a.shard}/{a.shards})", flush=True)

    ok = fail = 0
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=["--disable-quic", "--no-first-run", "--disable-features=Quic",
                  "--disable-background-networking", "--disable-component-update",
                  "--disable-sync", "--no-default-browser-check"],
        )
        for (cid, sub, v, url) in jobs:
            ctx = await browser.new_context(ignore_https_errors=True,
                                            viewport={"width": 1280, "height": 800},
                                            service_workers="block", bypass_csp=True)
            page = await ctx.new_page()
            d = os.path.join(a.out, cid)
            os.makedirs(d, exist_ok=True)
            fn = os.path.join(d, f"{cid}-{sub:04d}-{v:04d}.log" if cid.startswith("u")
                              else f"{int(cid):04d}-{sub:04d}-{v:04d}.log")
            if os.path.exists(fn):
                continue
            cap, cappath = start_cap()
            t0 = time.time()
            await visit(page, url, a.wait_ms, a.cap_ms)
            stop_cap(cap)
            ev = parse_pcap(cappath)
            subprocess.run(["sudo", "-n", "rm", "-f", cappath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            good = len(ev) >= 10
            if good:
                tbase = ev[0][0]
                with open(fn, "w") as f:
                    for ts, d_, n in ev:
                        f.write(f"{int((ts - tbase) * 1e9)},{d_},{n}\n")
                ok += 1
            else:
                fail += 1
            print(f"{'OK ' if good else 'MISS'} {url} n={len(ev)} {len(ev) and round(ev[-1][0]-ev[0][0],2)}s -> {fn}", flush=True)
            await ctx.close()
        await browser.close()
    print(f"done ok={ok} missed={fail}", flush=True)


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()) or 0)
    except KeyboardInterrupt:
        pass
