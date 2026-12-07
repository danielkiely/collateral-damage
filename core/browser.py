import asyncio
import atexit
import logging
import os
import signal

import nodriver as uc
from nodriver.core import util as _nd_util

atexit.unregister(_nd_util.deconstruct_browser)

STOP_TIMEOUT = 5  # max seconds to wait for browser.stop() before SIGKILL


def _collect_descendants(pid: int) -> list[int]:
    out, stack = [], [pid]
    while stack:
        cur = stack.pop()
        try:
            with open(f"/proc/{cur}/task/{cur}/children") as f:
                kids = [int(x) for x in f.read().split()]
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            kids = []
        out.extend(kids)
        stack.extend(kids)
    return out


def _hard_kill(pid: int) -> None:
    if not pid:
        return
    for p in _collect_descendants(pid) + [pid]:
        try:
            os.kill(p, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


async def start_browser():
    return await uc.start(headless=False, sandbox=False)


async def stop_browser(browser) -> None:
    """Stop one browser, SIGKILL the process tree if stop() hangs."""
    pid = None
    try:
        pid = browser._process.pid
    except Exception:
        pass
    try:
        await asyncio.wait_for(asyncio.to_thread(browser.stop), timeout=STOP_TIMEOUT)
    except Exception:
        pass
    _hard_kill(pid)


async def restart_slot(browsers: list, i: int) -> None:
    await stop_browser(browsers[i])
    browsers[i] = await start_browser()


async def stop_pool(browsers: list) -> None:
    for b in browsers:
        await stop_browser(b)


async def start_pool(size: int, attempts_per_slot: int = 3, retry_delay: float = 2.0) -> list:
    browsers: list = []
    try:
        for slot in range(size):
            for attempt in range(1, attempts_per_slot + 1):
                try:
                    browsers.append(await start_browser())
                    break
                except Exception as e:
                    logging.error(f"[POOL INIT] slot {slot} attempt {attempt} failed: {e}")
                    await asyncio.sleep(retry_delay)
            else:
                raise RuntimeError(f"could not start browser pool slot {slot} "
                                   f"after {attempts_per_slot} attempts")
        return browsers
    except BaseException:
        await stop_pool(browsers)
        raise


async def async_resolve(host: str) -> str:
    try:
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, None, family=0, type=0, proto=0, flags=0)
        for _, _, _, _, sockaddr in infos:
            ip = sockaddr[0]
            if ip:
                return ip
    except Exception:
        pass
    return ""
