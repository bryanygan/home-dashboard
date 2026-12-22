"""Network health checks: router ping, internet ping, DNS resolve."""
from __future__ import annotations

import asyncio
import logging
import re
import socket
import sys
import time

from app.config import settings

log = logging.getLogger(__name__)


def ping_command(host: str, timeout: int, platform: str) -> list[str]:
    if platform == "win32":
        return ["ping", "-n", "1", "-w", str(timeout * 1000), host]
    return ["ping", "-c", "1", "-W", str(timeout), host]


def parse_ping(returncode: int, output: str, platform: str) -> dict:
    # Windows exits 0 for "Destination host unreachable"; only a real reply has a TTL.
    up = returncode == 0 and (platform != "win32" or "TTL=" in output)
    if not up:
        return {"up": False, "latency_ms": None}
    match = re.search(r"time[=<]([\d.]+)", output)
    return {"up": True, "latency_ms": float(match.group(1)) if match else None}


async def _ping(host: str, timeout: int = 2) -> dict:
    """Ping a host once and return up/down + latency."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *ping_command(host, timeout, sys.platform),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(
            proc.communicate(), timeout=timeout + 2
        )
        return parse_ping(proc.returncode, stdout.decode(errors="replace"), sys.platform)
    except Exception as e:
        log.warning("Ping %s failed: %s", host, e)
        return {"up": False, "latency_ms": None}


async def _dns_check(host: str) -> dict:
    """Resolve a hostname via the system resolver and measure latency."""
    loop = asyncio.get_running_loop()
    start = time.monotonic()
    try:
        results = await asyncio.wait_for(
            loop.getaddrinfo(host, None, family=socket.AF_INET),
            timeout=3.0,
        )
        latency = (time.monotonic() - start) * 1000
        resolved_ip = results[0][4][0] if results else None
        return {"ok": True, "resolved_ip": resolved_ip, "latency_ms": round(latency, 1)}
    except Exception as e:
        log.warning("DNS check %s failed: %s", host, e)
        return {"ok": False, "resolved_ip": None, "latency_ms": None}


async def check_all() -> dict:
    """Run all network checks concurrently."""
    # Use first configured ping target
    ping_target = settings.PING_TARGETS[0] if settings.PING_TARGETS else "1.1.1.1"

    router, internet, dns = await asyncio.gather(
        _ping(settings.ROUTER_IP),
        _ping(ping_target),
        _dns_check(settings.DNS_TEST_DOMAIN),
    )
    return {
        "router": router,
        "internet_ping": {**internet, "target": ping_target},
        "dns": dns,
    }
