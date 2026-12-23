#!/usr/bin/env python3
"""Write the sample logs in this directory.

Each log follows one invented incident in the line format its software really
uses. Hosts, people and addresses are invented, and addresses come from the
documentation and private ranges.

Usage:
    python data/samples/generate.py              # rewrite every sample
    python data/samples/generate.py --out /tmp/x # write them somewhere else
"""

import argparse
import math
import random
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAY = datetime(2025, 10, 14, tzinfo=UTC)
HOUR = 3600.0


class Log:
    """Lines with the time they happened, rendered in the order they were written."""

    def __init__(self, seed: str) -> None:
        self.rng = random.Random(seed)
        self._lines: list[tuple[float, int, str]] = []

    def add(self, at: float, text: str, *, lag: float = 0.0) -> None:
        """Record `text` (one line or a whole traceback), written `lag` seconds late."""
        self._lines.append((at + lag, len(self._lines), text))

    def arrivals(self, start: float, end: float, per_hour: float) -> Iterator[float]:
        """Yield random times from `start` to `end`, bunched the way real traffic is."""
        at = start
        while True:
            swell = 1.0 + 0.6 * math.sin(at / 1700.0) + 0.3 * math.sin(at / 211.0)
            at += self.rng.expovariate(per_hour * max(swell, 0.15) / HOUR)
            if at >= end:
                return
            yield at

    def hexa(self, length: int) -> str:
        """Return `length` random hex digits."""
        return "".join(self.rng.choices("0123456789abcdef", k=length))

    def uuid(self) -> str:
        """Return a random UUID."""
        return "-".join(self.hexa(n) for n in (8, 4, 4, 4, 12))

    def render(self) -> str:
        """Return the whole log."""
        return "\n".join(text for _, _, text in sorted(self._lines)) + "\n"


def when(at: float) -> datetime:
    """Return the time `at` seconds into the day."""
    return DAY + timedelta(seconds=at)


def millis(at: float, sep: str = ".") -> str:
    """Return the milliseconds of `at`, with `sep` in front."""
    return f"{sep}{when(at).microsecond // 1000:03d}"


def apache_access() -> Log:
    """A shop's web server: a sale, a bad deploy, a scanner and a scraper."""
    log = Log("apache")
    rng = log.rng
    browsers = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Mobile/15E148 Safari/604.1",
        "Mozilla/5.0 (X11; Linux x86_64; rv:143.0) Gecko/20100101 Firefox/143.0",
        "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36",
    ]
    shoppers = [f"198.51.100.{n}" for n in rng.sample(range(2, 250), 60)]
    shoppers += [f"2001:db8:{log.hexa(4)}:{log.hexa(3)}::{log.hexa(2)}" for _ in range(12)]
    searches = ["rain+jacket", "caf%C3%A9+press", "tent+2+person", "size+12%2F14", "%E9%9D%B4", "boots%20", "o%27neill"]

    def hit(at: float, ip: str, req: str, code: int, size: int, ref: str, agent: str, user: str = "-") -> None:
        stamp = when(at).strftime("%d/%b/%Y:%H:%M:%S +1100")
        # Apache writes a request when it ends, so a slow one lands late with an early stamp.
        slow = rng.paretovariate(1.6) - 1 if code < 500 else rng.uniform(20, 60)
        body = "-" if code == 304 else str(size)
        log.add(at, f'{ip} - {user} [{stamp}] "{req}" {code} {body} "{ref}" "{agent}"', lag=min(slow, 60))

    start, deploy, rollback, end = 9 * HOUR, 9.62 * HOUR, 9.81 * HOUR, 10.4 * HOUR
    for at in log.arrivals(start, end, 560):
        ip, agent = rng.choice(shoppers), rng.choice(browsers)
        sku = rng.randint(10040, 10980)
        page = rng.choices(
            ["/", f"/p/{sku}", f"/search?q={rng.choice(searches)}&page={rng.randint(1, 9)}", "/basket", "/checkout"],
            weights=[2, 6, 3, 2, 1],
        )[0]
        broken = deploy < at < rollback and page in ("/basket", "/checkout")
        method = "POST" if page == "/checkout" else "GET"
        code = rng.choice([500, 500, 502]) if broken else rng.choices([200, 304, 404], weights=[30, 5, 1])[0]
        hit(
            at,
            ip,
            f"{method} {page} HTTP/2.0",
            code,
            612 if broken else rng.randint(900, 48000),
            "https://shop.example.com/",
            agent,
        )
        if broken:
            for retry in range(rng.randint(1, 4)):
                hit(
                    at + 2 + retry * 3.1,
                    ip,
                    f"{method} {page} HTTP/2.0",
                    500,
                    612,
                    f"https://shop.example.com{page}",
                    agent,
                )
        elif page == "/" or rng.random() < 0.2:
            build = "b71f3c0" if deploy < at < rollback else "a90e221"
            missing = build == "b71f3c0" and rng.random() < 0.4
            for asset in (f"/static/app.{build}.js", f"/static/site.{build}.css", f"/img/{sku}.webp"):
                asset_code = 404 if missing and "app" in asset else 200
                hit(
                    at + rng.random(),
                    ip,
                    f"GET {asset} HTTP/2.0",
                    asset_code,
                    rng.randint(300, 220000),
                    "https://shop.example.com/",
                    agent,
                )

    for beat in range(int((end - start) / 15)):
        for probe in ("10.4.0.11", "10.4.0.12"):
            hit(
                start + beat * 15 + rng.random() / 5,
                probe,
                "GET /healthz HTTP/1.1",
                200,
                2,
                "-",
                "ELB-HealthChecker/2.0",
            )

    probes = [
        "GET /wp-login.php HTTP/1.1", "GET /.env HTTP/1.1", "GET /.git/config HTTP/1.1", "GET /admin/config.php HTTP/1.0",
        "GET /cgi-bin/.%2e/.%2e/.%2e/etc/passwd HTTP/1.1", "GET /search?q=1%27%20OR%20%271%27=%271 HTTP/1.1",
        "GET /vendor/phpunit/phpunit/src/Util/PHP/eval-stdin.php HTTP/1.1", "HEAD /backup.zip HTTP/1.1", "PROPFIND / HTTP/1.1",
        "GET /index.php?s=/index/\\\\think\\\\app/invokefunction HTTP/1.1",
    ]  # fmt: skip
    for n, at in enumerate(log.arrivals(9.3 * HOUR, 9.38 * HOUR, 2600)):
        hit(
            at,
            "203.0.113.77",
            probes[n % len(probes)],
            rng.choice([404, 404, 403, 400]),
            196,
            "-",
            "Mozilla/5.0 zgrab/0.x",
        )
    hit(9.302 * HOUR, "203.0.113.77", "\\x16\\x03\\x01\\x01\\xfc\\x01", 400, 226, "-", "-")
    hit(9.303 * HOUR, "203.0.113.77", "-", 408, 0, "-", "-")
    for n, at in enumerate(log.arrivals(10.05 * HOUR, 10.2 * HOUR, 2100)):
        code = 429 if n > 90 else 200
        hit(
            at,
            f"203.0.113.{140 + n % 5}",
            f"GET /p/{10040 + n} HTTP/1.1",
            code,
            31000 if code == 200 else 88,
            "-",
            "python-httpx/0.28.1",
        )
    for at in log.arrivals(start, end, 25):
        hit(at, "10.4.2.9", "GET /admin/orders HTTP/1.1", rng.choice([200, 200, 401]), 5120, "-", browsers[2], "mira")
    return log


def linux_system() -> Log:
    """One server's syslog: a filling disk, the OOM killer, a crash, a reboot and a clock step."""
    log = Log("linux")
    rng = log.rng

    def put(at: float, tag: str, text: str, *, lag: float = 0.0) -> None:
        log.add(at, f"{when(at).strftime('%b %e %H:%M:%S')} web-03 {tag}: {text}", lag=lag)

    def kern(at: float, up: float, text: str, *, slow: float = 0.0) -> None:
        put(at - slow, "kernel", f"[{up:12.6f}] {text}", lag=slow)

    start, crash, end = 1.0 * HOUR, 3.42 * HOUR, 5.6 * HOUR
    pid = 22010
    for at in log.arrivals(start, end, 60):
        if crash < at < crash + 90:
            continue
        pid = rng.randint(900, 1100) if pid > 20000 and at > crash else pid + rng.randint(3, 60)
        job = rng.choice(
            ["root /usr/local/bin/disk-report", "www-data php /srv/app/cron.php", "root test -x /usr/sbin/anacron"]
        )
        user, _, command = job.partition(" ")
        uid = 0 if user == "root" else 33
        put(at, f"CRON[{pid}]", f"pam_unix(cron:session): session opened for user {user}(uid={uid}) by {user}(uid=0)")
        put(at, f"CRON[{pid}]", f"({user}) CMD ({command})")
        put(at + 0.4, f"CRON[{pid}]", f"pam_unix(cron:session): session closed for user {user}")
    names = ["admin", "oracle", "test", "ubuntu", "git", "postgres", "deploy", "jos\\303\\251"]
    for at in log.arrivals(1.4 * HOUR, 2.6 * HOUR, 190):
        pid, ip, port = rng.randint(20000, 60000), f"203.0.113.{rng.choice([9, 9, 9, 51])}", rng.randint(32000, 61000)
        name = rng.choice(names)
        put(at, f"sshd[{pid}]", f"Invalid user {name} from {ip} port {port}")
        put(
            at + 1,
            f"sshd[{pid}]",
            "pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=" + ip,
        )
        put(at + 3, f"sshd[{pid}]", f"Failed password for invalid user {name} from {ip} port {port} ssh2")
        if rng.random() < 0.3:
            put(
                at + 4,
                f"sshd[{pid}]",
                f"message repeated {rng.randint(2, 5)} times: [ Failed password for invalid user {name} from {ip} port {port} ssh2]",
            )
        put(at + 5, f"sshd[{pid}]", f"Connection closed by invalid user {name} {ip} port {port} [preauth]")
    for n in range(26):
        used = 81 + n * 0.75
        put(start + n * 330, "disk-report[771]", f"/var/log {used:.1f}% used, {max(0.0, 100 - used) * 0.4:.1f}G free")
    for at in log.arrivals(2.9 * HOUR, crash, 260):
        put(
            at,
            "nginx[1502]",
            f'{rng.randint(1, 9)}#{rng.randint(100, 999)}: *{rng.randint(10**5, 10**6)} write() to "/var/log/nginx/access.log" failed (28: No space left on device)',
        )
    put(3.02 * HOUR, "systemd[1]", "logrotate.service: Main process exited, code=exited, status=1/FAILURE")
    put(3.02 * HOUR, "systemd[1]", "logrotate.service: Failed with result 'exit-code'.")
    put(3.02 * HOUR, "systemd[1]", "Failed to start logrotate.service - Rotate log files.")

    up = 5_183_044.0
    for victim, rss in (("php-fpm8.3", 1_482_004), ("php-fpm8.3", 1_611_920), ("mysqld", 6_204_388)):
        up += rng.uniform(60, 400)
        at = 3.1 * HOUR + up % 900
        pid = rng.randint(4000, 9000)
        kern(
            at,
            up,
            f"{victim} invoked oom-killer: gfp_mask=0x140cca(GFP_HIGHUSER_MOVABLE|__GFP_COMP), order=0, oom_score_adj=0",
        )
        kern(at, up, f"CPU: {rng.randint(0, 7)} PID: {pid} Comm: {victim} Not tainted 6.8.0-85-generic #85-Ubuntu")
        kern(at, up, "Call Trace:")
        kern(at, up, " <TASK>")
        for frame in (
            "dump_stack_lvl+0x76/0xa0",
            "dump_header+0x47/0x1f0",
            "oom_kill_process+0x118/0x280",
            "out_of_memory+0x103/0x350",
            "__alloc_pages_slowpath.constprop.0+0x9a5/0xc70",
            "do_user_addr_fault+0x169/0x660",
            "asm_exc_page_fault+0x27/0x30",
        ):
            kern(at, up, f" {frame}")
        kern(at, up, " </TASK>")
        kern(at, up, "[  pid  ]   uid  tgid total_vm      rss pgtables_bytes swapents oom_score_adj name")
        for _ in range(rng.randint(8, 14)):
            other = rng.randint(400, 9900)
            kern(
                at,
                up,
                f"[{other:7d}] {rng.choice([0, 33, 112]):5d} {other:5d} {rng.randint(2000, 900000):8d} {rng.randint(100, 90000):8d} {rng.randint(40000, 900000):14d} {0:8d} {0:13d} {rng.choice(['php-fpm8.3', 'nginx', 'systemd-udevd', 'rsyslogd', 'fwupd'])}",
            )
        kern(
            at,
            up,
            f"Out of memory: Killed process {pid} ({victim}) total-vm:{rss * 2}kB, anon-rss:{rss}kB, file-rss:0kB, shmem-rss:0kB, UID:33 pgtables:{rss // 500}kB oom_score_adj:0",
        )
    for sector in (71_203_328, 71_203_336, 71_203_344, 71_203_344, 71_203_344):
        up += 2.2
        kern(
            crash - 40 + up % 30,
            up,
            f"blk_update_request: I/O error, dev nvme0n1, sector {sector} op 0x1:(WRITE) flags 0x4000 phys_seg 1 prio class 2",
        )
        kern(
            crash - 40 + up % 30,
            up,
            "EXT4-fs error (device nvme0n1p2): ext4_journal_check_start:84: comm rs:main Q:Reg: Detected aborted journal",
        )
    # The power went mid-write: a cut line, then the zeroed tail of the last block.
    log.add(crash, when(crash).strftime("%b %e %H:%M:%S") + " web-03 kernel: [5184102.118" + "\0" * 48)

    boot = crash + 47
    boot_lines = [
        "Linux version 6.8.0-85-generic (buildd@builder-07) (x86_64-linux-gnu-gcc-13) #85-Ubuntu SMP PREEMPT_DYNAMIC",
        "Command line: BOOT_IMAGE=/vmlinuz-6.8.0-85-generic root=/dev/mapper/vg0-root ro console=ttyS0",
        "x86/fpu: Supporting XSAVE feature 0x001: 'x87 floating point registers'", "NX (Execute Disable) protection: active",
        "tsc: Detected 2899.998 MHz processor", "Memory: 32661540K/33554008K available", "ACPI: bus type PCI registered",
        "pci 0000:00:1f.2: BAR 5: assigned [mem 0xfebf1000-0xfebf1fff]", "nvme nvme0: pci function 0000:01:00.0",
        "EXT4-fs (nvme0n1p2): recovery complete", "EXT4-fs (nvme0n1p2): mounted filesystem with ordered data mode. Quota mode: none.",
    ]  # fmt: skip
    for n in range(180):
        text = boot_lines[n] if n < len(boot_lines) else rng.choice([
            f"pci 0000:{rng.randint(0, 9):02x}:{rng.randint(0, 31):02x}.0: [8086:{log.hexa(4)}] type 00 class 0x{log.hexa(6)}",
            f"audit: type=1400 audit(1760409{rng.randint(100, 999)}.{rng.randint(100, 999)}:{n}): apparmor=\"STATUS\" operation=\"profile_load\" profile=\"unconfined\"",
            f"usb 1-{rng.randint(1, 6)}: New USB device found, idVendor={log.hexa(4)}, idProduct={log.hexa(4)}",
            f"clocksource: jiffies: mask: 0xffffffff max_cycles: 0xffffffff, max_idle_ns: {rng.randint(10**9, 10**10)} ns",
        ])  # fmt: skip
        kern(boot, n * 0.031 + rng.random() / 100, text, slow=660)
    # The hardware clock came up 11 minutes slow, so stamps run backwards until chrony steps it.
    for n, unit in enumerate(
        [
            "nginx.service - A high performance web server",
            "mysql.service - MySQL Community Server",
            "ssh.service - OpenBSD Secure Shell server",
            "chrony.service - chrony, an NTP client/server",
        ]
    ):
        put(boot + 5 + n - 660, "systemd[1]", f"Starting {unit}...", lag=660)
        put(boot + 6 + n * 2 - 660, "systemd[1]", f"Started {unit}.", lag=660)
    put(boot + 16 - 660, "chronyd[812]", "Selected source 192.0.2.123 (ntp1.example.com)", lag=660)
    put(boot + 17, "chronyd[812]", "System clock wrong by 660.004118 seconds")
    put(boot + 17, "chronyd[812]", "System clock was stepped by 660.004118 seconds")
    put(
        boot + 60,
        "sshd[1204]",
        "Accepted publickey for mira from 10.4.2.9 port 50122 ssh2: ED25519 SHA256:EXAMPLEfingerprint",
    )
    put(
        boot + 75,
        "sudo",
        "    mira : TTY=pts/0 ; PWD=/home/mira ; USER=root ; COMMAND=/usr/bin/journalctl --vacuum-size=2G",
    )
    return log


JAVA_CAUSE = {
    "timeout": "java.net.SocketTimeoutException: 60000 millis timeout while waiting for channel to be ready for read. ch : "
    "java.nio.channels.SocketChannel[connected local=/{a}:{p} remote=/{b}:9866]",
    "reset": "java.io.IOException: Connection reset by peer",
}


def java_trace(rng: random.Random, head: str, frames: list[str], cause: str = "") -> str:
    """Return a Java stack trace, sometimes with a cause under it."""
    lines = [head]
    for frame in frames[: rng.randint(4, len(frames))]:
        name = frame.rsplit(".", 2)[1].split("$")[0]
        lines.append(f"\tat {frame}({name}.java:{rng.randint(40, 2900)})")
    if cause:
        lines += [f"Caused by: {cause}", f"\t... {rng.randint(4, 31)} more"]
    return "\n".join(lines)


def hdfs_system() -> Log:
    """A Hadoop storage cluster losing a rack switch, then copying blocks back."""
    log = Log("hdfs")
    rng = log.rng
    nodes = [f"10.20.{rack}.{host}" for rack in (1, 2, 3) for host in range(11, 19)]
    frames = [
        "org.apache.hadoop.net.SocketIOWithTimeout.doIO", "org.apache.hadoop.net.SocketInputStream.read",
        "java.io.BufferedInputStream.fill", "java.io.DataInputStream.read",
        "org.apache.hadoop.hdfs.protocol.datatransfer.PacketReceiver.doReadFully",
        "org.apache.hadoop.hdfs.server.datanode.BlockReceiver.receivePacket",
        "org.apache.hadoop.hdfs.server.datanode.DataXceiver.writeBlock", "java.lang.Thread.run",
    ]  # fmt: skip

    def put(at: float, level: str, logger: str, text: str, *, lag: float = 0.0) -> None:
        log.add(at, f"{when(at).strftime('%Y-%m-%d %H:%M:%S')}{millis(at, ',')} {level} {logger}: {text}", lag=lag)

    def block() -> str:
        return f"blk_{rng.randint(1_073_741_825, 1_075_900_000)}_{rng.randint(1001, 990000)}"

    pool = "BP-1193046-10.20.1.10-1731024000000"
    start, cut, back, end = 13 * HOUR, 13.31 * HOUR, 13.52 * HOUR, 14.1 * HOUR
    dead = [n for n in nodes if n.startswith("10.20.2.")]
    for at in log.arrivals(start, end, 420):
        src, dst = rng.sample(nodes, 2)
        blk, size, port = (
            block(),
            rng.choice([134217728, 134217728, rng.randint(900, 90000000)]),
            rng.randint(33000, 60000),
        )
        lost = cut < at < back and (src in dead or dst in dead)
        put(at, "INFO", "datanode.DataNode", f"Receiving {pool}:{blk} src: /{src}:{port} dest: /{dst}:9866")
        if lost:
            cause = JAVA_CAUSE[rng.choice(["timeout", "timeout", "reset"])].format(a=dst, p=9866, b=src)
            put(
                at,
                "ERROR",
                "datanode.DataNode",
                java_trace(
                    rng,
                    f"{dst}:9866:DataXceiver error processing WRITE_BLOCK operation  src: /{src}:{port} dst: /{dst}:9866\n{cause}",
                    frames,
                ),
                lag=rng.uniform(30, 60),
            )
            continue
        put(
            at + 0.3,
            "INFO",
            "DataNode.clienttrace",
            f"src: /{src}:{port}, dest: /{dst}:9866, bytes: {size}, op: HDFS_WRITE, cliID: DFSClient_NONMAPREDUCE_{rng.randint(-(2**31), 2**31)}_1, offset: 0, srvID: {log.uuid()}, blockid: {pool}:{blk}, duration(ns): {rng.randint(10**6, 10**10)}",
        )
        put(
            at + 0.31,
            "INFO",
            "datanode.DataNode",
            f"PacketResponder: {pool}:{blk}, type=HAS_DOWNSTREAM_IN_PIPELINE, downstreams=1:[{rng.choice(nodes)}:9866] terminating",
        )
    for n, node in enumerate(dead):
        at = cut + 630 + n * 0.4
        put(
            at,
            "INFO",
            "hdfs.StateChange",
            f"BLOCK* removeDeadDatanode: lost heartbeat from {node}:9866, removeBlocksFromBlockMap true",
        )
        put(at + 0.1, "INFO", "net.NetworkTopology", f"Removing a node: /rack2/{node}:9866")
        put(
            back + 40 + n * 7.3,
            "INFO",
            "hdfs.StateChange",
            f"BLOCK* registerDatanode: from DatanodeRegistration({node}:9866, datanodeUuid={log.uuid()}, infoPort=9864) storage {log.uuid()}",
        )
        put(
            back + 52 + n * 7.3,
            "INFO",
            "BlockStateChange",
            f"BLOCK* processReport 0x{log.hexa(16)}: from storage DS-{log.uuid()} node DatanodeRegistration({node}:9866), blocks: {rng.randint(40000, 91000)}, hasStaleStorage: false, processing time: {rng.randint(30, 900)} msecs",
        )
    for at in log.arrivals(cut + 640, back + 500, 1900):
        src, dst = rng.sample([n for n in nodes if n not in dead], 2)
        put(at, "INFO", "BlockStateChange", f"BLOCK* ask {src}:9866 to replicate {block()} to datanode(s) {dst}:9866")
    for n in range(int((end - start) / 45)):
        at = start + n * 45 + rng.random()
        missing = max(0, int(41200 * (1 - abs(at - back) / 900))) if at > cut + 640 else 0
        put(
            at,
            "WARN" if missing else "INFO",
            "blockmanagement.BlockManager",
            f"Under-replicated blocks = {missing}, corrupt = {1 if missing > 30000 else 0}, pending = {missing // 9}",
        )
    for at in log.arrivals(start, end, 14):
        put(
            at,
            "WARN",
            "util.JvmPauseMonitor",
            f"Detected pause in JVM or host machine (eg GC): pause of approximately {rng.randint(1100, 14000)}ms\nGC pool 'G1 Old Generation' had collection(s): count=1 time={rng.randint(1000, 13900)}ms",
        )
    return log


def openstack_nova() -> Log:
    """A private cloud: normal launches, a full hypervisor, and a message queue that drops."""
    log = Log("nova")
    rng = log.rng
    users = [(log.hexa(32), log.hexa(32)) for _ in range(6)]
    hosts = [f"cmp-{n:02d}" for n in range(1, 9)]

    def put(at: float, svc: str, level: str, logger: str, ctx: str, text: str, *, lag: float = 0.0) -> None:
        pid = {"nova-api": 25746, "nova-compute": 2931, "nova-scheduler": 25998, "nova-conductor": 26011}[svc]
        head = f"{when(at).strftime('%Y-%m-%d %H:%M:%S')}{millis(at)} {pid} {level} {logger} {ctx} "
        log.add(at, "\n".join(head + line for line in text.split("\n")), lag=lag)

    start, drop, heal, end = 7 * HOUR, 7.72 * HOUR, 7.8 * HOUR, 8.5 * HOUR
    for at in log.arrivals(start, end, 330):
        user, project = rng.choice(users)
        ctx = f"[None req-{log.uuid()} {user} {project} - - default default]"
        path = rng.choices(
            [
                f"/v2.1/servers/detail?limit={rng.choice([20, 100, 1000])}",
                f"/v2.1/servers/{log.uuid()}",
                f"/v2.1/os-server-external-events?x={log.hexa(4)}",
            ],
            weights=[6, 3, 1],
        )[0]
        status = 200 if rng.random() > 0.04 else 404
        put(
            at,
            "nova-api",
            "INFO",
            "nova.api.openstack.requestlog",
            ctx,
            f'10.30.0.{rng.randint(2, 9)} "GET {path}" status: {status} len: {rng.randint(180, 41000)} microversion: 2.96 time: {rng.paretovariate(2) / 9:.6f}',
        )
    for at in log.arrivals(start, end, 72):
        user, project = rng.choice(users)
        ctx, vm, host = f"[None req-{log.uuid()} {user} {project} - - default default]", log.uuid(), rng.choice(hosts)
        tag = f"[instance: {vm}]"
        put(
            at,
            "nova-api",
            "INFO",
            "nova.api.openstack.requestlog",
            ctx,
            f'10.30.0.4 "POST /v2.1/servers" status: 202 len: 392 microversion: 2.96 time: {rng.uniform(0.4, 2.2):.6f}',
        )
        if at > 8.05 * HOUR and rng.random() < 0.6:
            put(
                at + 0.6,
                "nova-scheduler",
                "INFO",
                "nova.filters",
                ctx,
                f"Filtering removed all hosts for the request with instance ID '{vm}'. Filter results: ['ComputeFilter: (start: 8, end: 7)', 'NUMATopologyFilter: (start: 7, end: 0)']",
            )
            put(
                at + 0.7,
                "nova-conductor",
                "ERROR",
                "nova.scheduler.utils",
                ctx,
                f"{tag} Setting instance to ERROR state.: nova.exception_Remote.NoValidHost_Remote: No valid host was found. ",
            )
            continue
        steps = [
            (1.1, "nova.compute.claims", f"{tag} Claim successful on node {host}.internal"),
            (2.0, "nova.virt.libvirt.driver", f"{tag} Creating image(s)"),
            (6.5, "nova.compute.manager", f"{tag} VM Started (Lifecycle Event)"),
            (6.6, "nova.compute.manager", f"{tag} VM Paused (Lifecycle Event)"),
            (
                9.8,
                "nova.compute.manager",
                f"{tag} Took {rng.uniform(4, 31):.2f} seconds to spawn the instance on the hypervisor.",
            ),
            (9.9, "nova.compute.manager", f"{tag} Took {rng.uniform(6, 40):.2f} seconds to build instance."),
        ]
        for wait, logger, text in steps:
            put(at + wait, "nova-compute", "INFO", logger, ctx, text, lag=rng.random())
        if rng.random() < 0.12:
            put(at + 8, "nova-compute", "ERROR", "nova.compute.manager", ctx, (
                f"{tag} Failed to allocate network(s): nova.exception.VirtualInterfaceCreateException: Virtual Interface creation failed\n"
                f"{tag} Traceback (most recent call last):\n"
                f'{tag}   File "/usr/lib/python3/dist-packages/nova/virt/libvirt/driver.py", line 7951, in _create_guest_with_network\n'
                f"{tag}     guest = self._create_guest(\n"
                f'{tag}   File "/usr/lib/python3.12/contextlib.py", line 144, in __exit__\n{tag}     next(self.gen)\n'
                f"{tag} eventlet.timeout.Timeout: 300 seconds"))  # fmt: skip
    for n in range(int((end - start) / 60)):
        at = start + n * 60 + rng.random()
        host = hosts[n % len(hosts)]
        ctx = f"[None req-{log.uuid()} - - - - - -]"
        put(
            at,
            "nova-compute",
            "INFO",
            "nova.compute.resource_tracker",
            ctx,
            f"Final resource view: name={host}.internal phys_ram=386527MB used_ram={rng.randint(200000, 386000)}MB phys_disk=5587GB used_disk={rng.randint(900, 5500)}GB total_vcpus=96 used_vcpus={rng.randint(40, 96)} pci_stats=[]",
        )
    for at in log.arrivals(drop, heal, 1500):
        host, wait = rng.choice(hosts), rng.choice([1, 2, 4, 8, 16, 30])
        put(
            at,
            "nova-compute",
            "ERROR",
            "oslo.messaging._drivers.impl_rabbit",
            f"[-] [{log.uuid()}] AMQP server on 10.30.0.2{rng.randint(1, 3)}:5672 is unreachable:",
            f"[Errno 104] Connection reset by peer. Trying again in {wait} seconds.: ConnectionResetError: [Errno 104] Connection reset by peer {host}",
        )
        if rng.random() < 0.15:
            put(
                at + 60,
                "nova-compute",
                "ERROR",
                "oslo_service.periodic_task",
                "[-]",
                f"Error during ComputeManager._heal_instance_info_cache: oslo_messaging.exceptions.MessagingTimeout: Timed out waiting for a reply to message ID {log.hexa(32)}",
            )
    for host in hosts:
        put(
            heal + rng.uniform(1, 25),
            "nova-compute",
            "INFO",
            "oslo.messaging._drivers.impl_rabbit",
            "[-]",
            f"[{log.uuid()}] Reconnected to AMQP server on 10.30.0.22:5672 via [amqp] client with port {rng.randint(33000, 60000)}. {host}",
        )
    return log


def spark_application() -> Log:
    """A nightly Spark job: skewed partitions, an executor lost to memory, a stage run again."""
    log = Log("spark")
    rng = log.rng
    frames = [
        "org.apache.spark.memory.MemoryConsumer.throwOom", "org.apache.spark.memory.MemoryConsumer.allocatePage",
        "org.apache.spark.util.collection.unsafe.sort.UnsafeExternalSorter.acquireNewPageIfNecessary",
        "org.apache.spark.sql.execution.UnsafeExternalRowSorter.insertRow", "org.apache.spark.sql.execution.SortExec$$anonfun$1.apply",
        "org.apache.spark.rdd.RDD.iterator", "org.apache.spark.scheduler.Task.run", "java.lang.Thread.run",
    ]  # fmt: skip

    def put(at: float, level: str, logger: str, text: str, *, lag: float = 0.0) -> None:
        log.add(at, f"{when(at).strftime('%y/%m/%d %H:%M:%S')} {level} {logger}: {text}", lag=lag)

    at, task_id, broadcast = 2.0 * HOUR, 0, 0
    for text in (
        "Running Spark version 3.5.7",
        "Submitted application: nightly-orders-rollup",
        "Resource profile created: default",
    ):
        put(at, "INFO", "SparkContext", text)
    put(
        at + 1,
        "WARN",
        "NativeCodeLoader",
        "Unable to load native-hadoop library for your platform... using builtin-java classes where applicable",
    )
    execs = {n: f"10.40.1.{20 + n}" for n in range(1, 9)}
    stages = [(0, 48, 1.1), (1, 200, 0.7), (2, 200, 2.4), (3, 200, 2.0), (4, 64, 0.8), (5, 12, 5.5)]
    for stage, tasks, base in stages:
        at += rng.uniform(1, 6)
        put(
            at,
            "INFO",
            "DAGScheduler",
            f"Submitting {tasks} missing tasks from ResultStage {stage} (MapPartitionsRDD[{stage * 7 + 3}] at save at OrdersRollup.scala:{88 + stage}) (first 15 tasks are for partitions Vector(0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14))",
        )
        broadcast += 1
        put(
            at,
            "INFO",
            "MemoryStore",
            f"Block broadcast_{broadcast} stored as values in memory (estimated size {rng.uniform(4, 60):.1f} KiB, free {rng.uniform(2, 9):.1f} GiB)",
        )
        finish = at
        lanes = dict.fromkeys(execs, at)
        ends: list[tuple[float, int, int, int, float]] = []
        for part in range(tasks):
            ex = min(lanes, key=lambda key: lanes[key])
            begun = lanes[ex] + rng.random() / 4
            # Two partitions hold most of one big customer's orders.
            took = base * rng.lognormvariate(0, 0.35) * (19 if stage == 2 and part in (77, 143) else 1)
            tid, task_id = task_id, task_id + 1
            where = f"({execs[ex]}, executor {ex}, partition {part}, {'NODE_LOCAL' if rng.random() < 0.8 else 'ANY'}, {rng.randint(4400, 9900)} bytes)"
            put(begun, "INFO", "TaskSetManager", f"Starting task {part}.0 in stage {stage}.0 (TID {tid}) {where}")
            lanes[ex] = begun + took
            ends.append((begun + took, part, tid, ex, took))
            if stage == 2 and part == 143:
                head = f"Lost task {part}.0 in stage {stage}.0 (TID {tid}) ({execs[ex]} executor {ex}): org.apache.spark.memory.SparkOutOfMemoryError: [UNABLE_TO_ACQUIRE_MEMORY] Unable to acquire 65536 bytes of memory, got 0."
                put(begun + took, "WARN", "TaskSetManager", java_trace(rng, head, frames))
        for done, (ended, part, tid, ex, took) in enumerate(sorted(ends), 1):
            finish = max(finish, ended)
            if not (stage == 2 and part == 143):
                put(
                    ended,
                    "INFO",
                    "TaskSetManager",
                    f"Finished task {part}.0 in stage {stage}.0 (TID {tid}) in {int(took * 1000)} ms on {execs[ex]} (executor {ex}) ({done}/{tasks})",
                )
        if stage == 3:
            lost = 5
            put(
                finish,
                "ERROR",
                "YarnScheduler",
                f"Lost executor {lost} on {execs[lost]}: Container from a bad node: container_1760400000000_0417_01_000006 on host: {execs[lost]}. Exit status: 137. Diagnostics: [2025-10-14 02:0{rng.randint(1, 9)}:11.442]Container killed on request. Exit code is 137\n[2025-10-14 02:09:11.460]Container exited with a non-zero exit code 137. \n[2025-10-14 02:09:11.461]Killed by external signal\n.",
            )
            put(finish + 0.1, "INFO", "DAGScheduler", f"Executor lost: {lost} (epoch 3)")
            for part in rng.sample(range(200), 41):
                task_id += 1
                put(
                    finish + 0.2,
                    "WARN",
                    "TaskSetManager",
                    f"Lost task {part}.0 in stage 4.0 (TID {task_id}) ({execs[lost]} executor {lost}): FetchFailed(BlockManagerId({lost}, {execs[lost]}, 7337, None), shuffleId=2, mapIndex={part}, mapId={task_id - 300}, reduceId={part % 64}, message=\norg.apache.spark.shuffle.FetchFailedException: Connection refused: /{execs[lost]}:7337\n)",
                )
            put(
                finish + 0.4,
                "INFO",
                "DAGScheduler",
                "Marking ResultStage 4 (save at OrdersRollup.scala:92) as failed due to a fetch failure from ShuffleMapStage 3",
            )
            put(
                finish + 0.6,
                "INFO",
                "DAGScheduler",
                "Resubmitting ShuffleMapStage 3 (sort at OrdersRollup.scala:71) and ResultStage 4 due to fetch failure",
            )
            execs[9] = "10.40.1.31"
            del execs[lost]
        at = finish + 0.5
        put(at, "INFO", "YarnScheduler", f"Removed TaskSet {stage}.0, whose tasks have all completed, from pool ")
        put(
            at,
            "INFO",
            "DAGScheduler",
            f"ResultStage {stage} (save at OrdersRollup.scala:{88 + stage}) finished in {rng.uniform(4, 90):.3f} s",
        )
    for clean in log.arrivals(2.0 * HOUR, at, 900):
        ex = rng.choice(list(execs))
        put(
            clean,
            "INFO",
            "BlockManagerInfo",
            f"{rng.choice(['Added', 'Removed'])} broadcast_{rng.randint(1, broadcast)}_piece0 in memory on {execs[ex]}:{rng.randint(33000, 60000)} (size: {rng.uniform(3, 40):.1f} KiB, free: {rng.uniform(2, 9):.1f} GiB)",
        )
    put(at + 1, "INFO", "SparkContext", "Successfully stopped SparkContext")
    return log


def zookeeper_cluster() -> Log:
    """A five-node ZooKeeper cluster that loses its leader twice."""
    log = Log("zookeeper")
    rng = log.rng
    peers = {n: f"10.50.0.{10 + n}" for n in range(1, 6)}

    def put(at: float, me: int, level: str, thread: str, logger: str, text: str, *, lag: float = 0.0) -> None:
        log.add(
            at,
            f"{when(at).strftime('%Y-%m-%d %H:%M:%S')}{millis(at, ',')} [myid:{me}] - {level}  [{thread}:{logger}] - {text}",
            lag=lag,
        )

    start, end = 18 * HOUR, 19.4 * HOUR
    outages = [(18.44 * HOUR, 5, 4), (19.02 * HOUR, 4, 3)]
    for at in log.arrivals(start, end, 330):
        me, client = (
            rng.choice(list(peers)),
            f"10.50.{rng.randint(1, 3)}.{rng.randint(2, 60)}:{rng.randint(33000, 60000)}",
        )
        session = f"0x{me}0{log.hexa(14)}"
        io = f"NIOWorkerThread-{rng.randint(1, 32)}"
        kind = rng.random()
        if kind < 0.55:
            put(at, me, "INFO", io, "ZooKeeperServer@1158", f"Client attempting to establish new session at /{client}")
            put(
                at + 0.02,
                me,
                "INFO",
                f"CommitProcessor:{me}",
                "ZooKeeperServer@1035",
                f"Established session {session} with negotiated timeout {rng.choice([6000, 18000, 40000])} for client /{client}",
            )
        elif kind < 0.8:
            put(
                at,
                me,
                "WARN",
                io,
                "NIOServerCnxn@371",
                f"Unexpected exception\nEndOfStreamException: Unable to read additional data from client, it probably closed the socket: address = /{client}, session = {session}\n\tat org.apache.zookeeper.server.NIOServerCnxn.handleFailedRead(NIOServerCnxn.java:170)\n\tat org.apache.zookeeper.server.NIOServerCnxn.doIO(NIOServerCnxn.java:333)\n\tat java.base/java.lang.Thread.run(Thread.java:840)",
            )
        else:
            put(
                at,
                me,
                "INFO",
                "SessionTracker",
                "ZooKeeperServer@628",
                f"Expiring session {session}, timeout of 18000ms exceeded",
            )
    zxid = 0x2B0000A114
    for down, old, new in outages:
        for me in peers:
            if me == old:
                put(
                    down,
                    me,
                    "WARN",
                    "SyncThread:" + str(me),
                    "FileTxnLog@400",
                    f"fsync-ing the write ahead log in SyncThread:{me} took {rng.randint(9000, 22000)}ms which will adversely effect operation latency. File size is 67108880 bytes. See the ZooKeeper troubleshooting guide",
                )
                put(
                    down + 9,
                    me,
                    "ERROR",
                    f"LearnerHandler-/{peers[new]}:48122",
                    "LearnerHandler@719",
                    "Unexpected exception causing shutdown while sock still open\njava.net.SocketTimeoutException: Read timed out\n\tat java.base/sun.nio.ch.NioSocketImpl.timedRead(NioSocketImpl.java:288)\n\tat org.apache.jute.BinaryInputArchive.readInt(BinaryInputArchive.java:96)",
                )
                continue
            t = down + rng.uniform(9, 12)
            put(
                t,
                me,
                "WARN",
                f"QuorumPeer[myid={me}](plain=0.0.0.0:2181)(secure=disabled)",
                "Follower@131",
                "Exception when following the leader\njava.io.EOFException\n\tat java.base/java.io.DataInputStream.readInt(DataInputStream.java:398)\n\tat org.apache.zookeeper.server.quorum.Learner.readPacket(Learner.java:233)\n\tat org.apache.zookeeper.server.quorum.QuorumPeer.run(QuorumPeer.java:1514)",
            )
            put(
                t + 0.2,
                me,
                "INFO",
                f"QuorumPeer[myid={me}](plain=0.0.0.0:2181)(secure=disabled)",
                "QuorumPeer@906",
                "Peer state changed: looking",
            )
            for voter in peers:
                for epoch_round in range(rng.randint(2, 6)):
                    vote = new if epoch_round else voter
                    put(
                        t + 0.3 + epoch_round * 0.4 + rng.random() / 3,
                        me,
                        "INFO",
                        f"WorkerReceiver[myid={me}]",
                        "FastLeaderElection$Messenger$WorkerReceiver@389",
                        f"Notification: my state:LOOKING; n.sid:{voter}, n.state:LOOKING, n.leader:{vote}, n.round:0x{17 + (new == 3):x}, n.peerEpoch:0x2b, n.zxid:0x{zxid - rng.choice([0, 0, 1, 12]):x}, message format version:0x2, n.config version:0x0",
                    )
            for other in peers:
                if other != me and rng.random() < 0.6:
                    put(
                        t + rng.uniform(0.1, 9),
                        me,
                        "WARN",
                        f"QuorumConnectionThread-[myid={me}]-{rng.randint(1, 20)}",
                        "QuorumCnxManager@401",
                        f"Cannot open channel to {old} at election address zk{old}.internal/{peers[old]}:3888\njava.net.ConnectException: Connection refused\n\tat java.base/sun.nio.ch.Net.pollConnect(Native Method)",
                    )
            role = "LEADING" if me == new else "FOLLOWING"
            put(
                t + 3,
                me,
                "INFO",
                f"QuorumPeer[myid={me}](plain=0.0.0.0:2181)(secure=disabled)",
                "Leader@702" if me == new else "Learner@395",
                f"{role} - LEADER ELECTION TOOK - {rng.randint(2100, 9400)} MS",
            )
        for at in log.arrivals(down + 9, down + 24, 38000):
            me = rng.choice([n for n in peers if n != old])
            put(
                at,
                me,
                "WARN",
                f"NIOWorkerThread-{rng.randint(1, 32)}",
                "NIOServerCnxn@371",
                "Close of session 0x0\njava.io.IOException: ZooKeeperServer not running",
            )
        zxid = 0x2C00000000 + rng.randint(1, 900)
    for n in range(int((end - start) / 600)):
        for me in peers:
            put(
                start + n * 600 + me * 2,
                me,
                "INFO",
                "PurgeTask",
                "DatadirCleanupManager$PurgeTask@139",
                "Purge task started." if n % 2 else "Purge task completed.",
            )
    return log


def postgres_server() -> Log:
    """A database through a careless migration: lock queue, deadlocks, full connections."""
    log = Log("postgres")
    rng = log.rng
    customers = ["O''Neill", "Søren", "Müller", "山田", "Ngọc", "Smith", "D''Angelo"]

    def put(at: float, pid: int, who: str, level: str, text: str, *, lag: float = 0.0) -> None:
        first, *rest = text.split("\n")
        head = f"{when(at).strftime('%Y-%m-%d %H:%M:%S')}{millis(at)} UTC [{pid}] {who}{level}:  {first}"
        log.add(at, "\n".join([head, *("\t" + line for line in rest)]), lag=lag)

    start, lock, kill, end = 22 * HOUR, 22.5 * HOUR, 22.62 * HOUR, 23.3 * HOUR
    for at in log.arrivals(start, end, 480):
        pid, who = rng.randint(9000, 32000), f"app@orders {rng.choice(['checkout', 'reports', 'worker'])} "
        ms = 100 * rng.paretovariate(1.3)
        order = rng.randint(4_400_000, 4_990_000)
        queries = [
            f"SELECT o.id, o.total\nFROM orders o\nJOIN customers c ON c.id = o.customer_id\nWHERE c.surname = '{rng.choice(customers)}'\n  AND o.created_at > now() - interval '{rng.choice([7, 30, 90])} days'\nORDER BY o.created_at DESC\nLIMIT 50",
            f"UPDATE stock SET held = held - {rng.randint(1, 4)} WHERE sku = '{rng.randint(10040, 10980)}'",
            f"SELECT * FROM orders WHERE id IN ({', '.join(str(order + n) for n in range(rng.randint(3, 40)))})",
        ]
        put(at, pid, who, "LOG", f"duration: {ms:.3f} ms  statement: {rng.choice(queries)}")
        if rng.random() < 0.06:
            put(
                at + 0.1, pid, who, "ERROR", 'duplicate key value violates unique constraint "payments_idempotency_key"'
            )
            put(at + 0.1, pid, who, "DETAIL", f"Key (idempotency_key)=({log.uuid()}) already exists.")
            put(
                at + 0.1,
                pid,
                who,
                "STATEMENT",
                f"INSERT INTO payments (order_id, idempotency_key, amount)\nVALUES ({order}, $1, $2)",
            )
    for n in range(int((end - start) / 300)):
        at, wrote = start + n * 300, rng.randint(900, 61000)
        put(at, 71, "", "LOG", "checkpoint starting: time")
        put(
            at + 269,
            71,
            "",
            "LOG",
            f"checkpoint complete: wrote {wrote} buffers ({wrote / 1310.72:.1f}%); 0 WAL file(s) added, {rng.randint(0, 3)} removed, {rng.randint(1, 40)} recycled; write=268.{rng.randint(100, 999)} s, sync=0.{rng.randint(10, 999):03d} s, total=269.{rng.randint(100, 999)} s; sync files={rng.randint(40, 400)}, longest=0.{rng.randint(1, 99):03d} s, average=0.001 s; distance={wrote * 7} kB, estimate={wrote * 8} kB",
        )
    put(
        lock,
        14022,
        "mira@orders psql ",
        "LOG",
        "statement: ALTER TABLE orders ADD COLUMN gift_note text NOT NULL DEFAULT ''",
    )
    queue: list[int] = []
    for at in log.arrivals(lock + 1, kill, 1150):
        pid = rng.randint(9000, 32000)
        queue.append(pid)
        put(
            at,
            pid,
            "app@orders checkout ",
            "LOG",
            f"process {pid} still waiting for RowExclusiveLock on relation 16471 of database 16384 after {1000 + rng.random():.3f} ms",
        )
        put(
            at,
            pid,
            "app@orders checkout ",
            "DETAIL",
            f"Process holding the lock: 14022. Wait queue: {', '.join(map(str, queue[-12:]))}.",
        )
        if len(queue) > 90:
            put(
                at + 0.2,
                rng.randint(9000, 32000),
                "[unknown]@[unknown] [unknown] ",
                "FATAL",
                "sorry, too many clients already",
            )
    put(kill, 14022, "mira@orders psql ", "ERROR", "canceling statement due to user request")
    put(
        kill,
        14022,
        "mira@orders psql ",
        "STATEMENT",
        "ALTER TABLE orders ADD COLUMN gift_note text NOT NULL DEFAULT ''",
    )
    for pid in queue[-40:]:
        at = kill + rng.random() * 2
        put(
            at,
            pid,
            "app@orders checkout ",
            "LOG",
            f"process {pid} acquired RowExclusiveLock on relation 16471 of database 16384 after {rng.uniform(2000, 90000):.3f} ms",
        )
    for at in log.arrivals(22.7 * HOUR, 22.9 * HOUR, 130):
        a, b, tx = rng.randint(9000, 32000), rng.randint(9000, 32000), rng.randint(880_000, 990_000)
        put(at, a, "app@orders worker ", "ERROR", "deadlock detected")
        put(
            at,
            a,
            "app@orders worker ",
            "DETAIL",
            f"Process {a} waits for ShareLock on transaction {tx}; blocked by process {b}.\nProcess {b} waits for ShareLock on transaction {tx + 1}; blocked by process {a}.\nProcess {a}: UPDATE stock SET held = held + 1 WHERE sku = '10117'\nProcess {b}: UPDATE stock SET held = held + 1 WHERE sku = '10552'",
        )
        put(at, a, "app@orders worker ", "HINT", "See server log for query details.")
    for n, at in enumerate(log.arrivals(start, end, 9)):
        put(
            at,
            74,
            "",
            "LOG",
            f'automatic vacuum of table "orders.public.{["orders", "stock", "payments"][n % 3]}": index scans: 1\npages: 0 removed, {rng.randint(9000, 99000)} remain, {rng.randint(100, 9000)} scanned (4.10% of total)\ntuples: {rng.randint(100, 90000)} removed, {rng.randint(10**5, 10**7)} remain, {rng.randint(0, 900)} are dead but not yet removable\nsystem usage: CPU: user: {rng.uniform(0, 9):.2f} s, system: {rng.uniform(0, 2):.2f} s, elapsed: {rng.uniform(1, 90):.2f} s',
        )
    return log


def hpc_cluster() -> Log:
    """A compute cluster's collected syslog: failing memory, a hung file system, jobs requeued."""
    log = Log("hpc")
    rng = log.rng
    nodes = [f"cn{n:04d}" for n in range(1, 257)]

    def put(at: float, host: str, tag: str, text: str, *, lag: float = 0.0) -> None:
        # Nodes have drifting clocks and the collector writes lines as they arrive.
        drift = (sum(map(ord, host)) % 7 - 3) * 0.8
        shown = when(at + drift)
        log.add(at, f"{shown.strftime('%Y-%m-%dT%H:%M:%S.%f')}+00:00 {host} {tag}: {text}", lag=lag + rng.random() * 2)

    start, hang, heal, end = 4 * HOUR, 5.1 * HOUR, 5.35 * HOUR, 6.2 * HOUR
    job = 881_204
    for at in log.arrivals(start, end, 105):
        job += 1
        size = rng.choice([1, 1, 2, 4, 8, 16])
        first = rng.randint(1, 256 - size)
        span = f"cn{first:04d}" if size == 1 else f"cn[{first:04d}-{first + size - 1:04d}]"
        part = rng.choice(["short", "long", "gpu"])
        put(
            at,
            "head1",
            "slurmctld[2210]",
            f"sched: Allocate JobId={job} NodeList={span} #CPUs={size * 128} Partition={part}",
        )
        for n in range(first, first + min(size, 4)):
            put(
                at + 0.6,
                f"cn{n:04d}",
                f"slurmd[{rng.randint(1900, 2400)}]",
                f"launch task StepId={job}.0 request from UID:{20000 + job % 61} GID:20000 HOST:10.60.0.1 PORT:{rng.randint(33000, 60000)}",
            )
        ended = at + 60 * rng.paretovariate(1.1)
        if ended < end:
            state = rng.choices(
                ["WEXITSTATUS 0", "WEXITSTATUS 1", "WTERMSIG 9", "WEXITSTATUS 137"], weights=[20, 3, 1, 1]
            )[0]
            put(ended, "head1", "slurmctld[2210]", f"_job_complete: JobId={job} {state}")
            put(ended + 0.01, "head1", "slurmctld[2210]", f"_job_complete: JobId={job} done")
    sick = "cn0117"
    for n, at in enumerate(log.arrivals(start, 5.0 * HOUR, 95)):
        put(at, sick, "kernel", f"mce: [Hardware Error]: Machine check events logged ({n + 1})")
        put(
            at,
            sick,
            "kernel",
            f"EDAC MC1: {rng.randint(1, 40)} CE memory read error on CPU_SrcID#1_MC#0_Chan#1_DIMM#0 (channel:1 slot:0 page:0x{log.hexa(7)} offset:0x{log.hexa(3)} grain:32 syndrome:0x{log.hexa(8)} - OVERFLOW err_code:0x0101:0x0090)",
        )
    put(
        5.0 * HOUR,
        sick,
        "kernel",
        "mce: [Hardware Error]: CPU 71: Machine Check Exception: 5 Bank 13: ac00000200a00090",
    )
    put(5.0 * HOUR + 0.1, sick, "kernel", "Kernel panic - not syncing: Fatal machine check")
    put(5.0 * HOUR + 300, "head1", "slurmctld[2210]", f"error: Nodes {sick} not responding, setting DOWN")
    put(5.0 * HOUR + 301, "head1", "slurmctld[2210]", f"requeue job JobId={job - 40} due to failure of node {sick}")
    for at in log.arrivals(hang, heal, 1500):
        node = rng.choice(nodes)
        kind = rng.random()
        if kind < 0.6:
            put(
                at,
                node,
                "kernel",
                f"LustreError: 11-0: scratch-OST0004-osc-ffff{log.hexa(12)}: operation ost_{rng.choice(['read', 'write', 'connect'])} to node 10.60.8.14@o2ib failed: rc = {rng.choice([-107, -110, -11])}",
            )
        elif kind < 0.85:
            put(
                at,
                node,
                "kernel",
                f"Lustre: scratch-OST0004-osc-ffff{log.hexa(12)}: Connection to scratch-OST0004 (at 10.60.8.14@o2ib) was lost; in progress operations using this service will wait for recovery to complete",
            )
        else:
            pid = rng.randint(20000, 90000)
            put(
                at,
                node,
                "kernel",
                f"INFO: task {rng.choice(['wrf.exe', 'python3', 'lammps', 'cp'])}:{pid} blocked for more than 120 seconds.",
            )
            put(at, node, "kernel", "      Tainted: G           OE     5.14.0-570.el9.x86_64 #1")
            put(at, node, "kernel", '"echo 0 > /proc/sys/kernel/hung_task_timeout_secs" disables this message.')
    for at in log.arrivals(heal, heal + 240, 2200):
        node = rng.choice(nodes)
        put(
            at,
            node,
            "kernel",
            f"Lustre: scratch-OST0004-osc-ffff{log.hexa(12)}: Connection restored to 10.60.8.14@o2ib (at 10.60.8.14@o2ib)",
        )
    for at in log.arrivals(start, end, 90):
        node = rng.choice(nodes)
        put(
            at,
            node,
            "ipmiseld[911]",
            f"SEL Event: {rng.choice(['Fan 3A', 'Inlet Temp', 'PSU2 Status', 'CPU1 Temp'])}, {rng.choice(['Upper Non-critical - going high', 'Upper Non-critical - going low ; OK', 'Power Supply AC lost'])}",
        )
    return log


def android_logcat() -> Log:
    """A phone on a train: patchy network, a crash loop, a watchdog and a low battery."""
    log = Log("android")
    rng = log.rng
    app = "com.example.trailmap"

    def put(at: float, pid: int, tid: int, level: str, tag: str, text: str) -> None:
        head = f"{when(at).strftime('%m-%d %H:%M:%S')}{millis(at)} {pid:5d} {tid:5d} {level} {tag:<8}: "
        log.add(at, "\n".join(head + line for line in text.split("\n")))

    start, end = 8 * HOUR, 8.45 * HOUR
    crashes = [8.12 * HOUR, 8.125 * HOUR, 8.131 * HOUR, 8.14 * HOUR]
    pid = 14210
    steps, battery = 3120, 41
    for at in log.arrivals(start, end, 6400):
        pid_now = pid + 37 * sum(at > crash for crash in crashes)
        kind = rng.random()
        if kind < 0.3:
            steps += rng.randint(0, 9)
            put(at, 2110, 2231, "D", "StepSensor", f"onSensorChanged steps={steps} accuracy={rng.randint(0, 3)}")
        elif kind < 0.5:
            put(at, 1204, rng.randint(1300, 1390), "I", "wpa_supplicant", rng.choice([
                f"wlan0: CTRL-EVENT-SIGNAL-CHANGE above=0 signal=-{rng.randint(61, 92)} noise=9999 txrate={rng.choice([6500, 13000, 26000])}",
                f"wlan0: CTRL-EVENT-DISCONNECTED bssid=02:00:5e:{log.hexa(2)}:{log.hexa(2)}:{log.hexa(2)} reason=3 locally_generated=1",
            ]))  # fmt: skip
        elif kind < 0.68:
            tile = f"{rng.randint(12, 17)}/{rng.randint(60000, 61000)}/{rng.randint(39000, 40000)}"
            if rng.random() < 0.35:
                put(
                    at,
                    pid_now,
                    pid_now + 61,
                    "W",
                    "TileFetch",
                    f'tile {tile} failed, attempt {rng.randint(1, 5)}: java.net.UnknownHostException: Unable to resolve host "tiles.example.com": No address associated with hostname',
                )
            else:
                put(
                    at,
                    pid_now,
                    pid_now + 61,
                    "D",
                    "TileFetch",
                    f"tile {tile} {rng.randint(3000, 61000)} bytes in {rng.randint(40, 4000)} ms \U0001f5fa",
                )
        elif kind < 0.8:
            put(
                at,
                pid_now,
                pid_now,
                "I",
                "Choreographer",
                f"Skipped {rng.randint(30, 190)} frames!  The application may be doing too much work on its main thread.",
            )
        elif kind < 0.93:
            put(
                at,
                pid_now,
                pid_now + 8,
                "I",
                app[-15:],
                f"Background concurrent copying GC freed {rng.randint(9000, 190000)}({rng.randint(1, 9)}MB) AllocSpace objects, {rng.randint(0, 40)}({rng.randint(0, 900)}KB) LOS objects, {rng.randint(20, 60)}% free, {rng.randint(20, 90)}MB/{rng.randint(90, 192)}MB, paused {rng.randint(60, 900)}us,{rng.randint(20, 300)}us total {rng.uniform(40, 400):.3f}ms",
            )
        else:
            battery = max(4, battery - (rng.random() < 0.4))
            put(
                at,
                1893,
                2044,
                "D",
                "BatteryService",
                f"level:{battery} scale:100 status:3 health:2 present:true voltage:{3300 + battery * 9} temperature:{rng.randint(280, 391)} technology:Li-ion",
            )
    for n, crash in enumerate(crashes):
        dead = pid + 37 * n
        put(crash, dead, dead, "E", "AndroidRuntime", (
            f"FATAL EXCEPTION: main\nProcess: {app}, PID: {dead}\n"
            f"java.lang.RuntimeException: Unable to resume activity {{{app}/{app}.MapActivity}}: java.lang.IllegalStateException: Can not perform this action after onSaveInstanceState\n"
            "\tat android.app.ActivityThread.performResumeActivity(ActivityThread.java:5236)\n\tat android.os.Handler.dispatchMessage(Handler.java:109)\n"
            "\tat android.os.Looper.loop(Looper.java:317)\n\tat com.android.internal.os.ZygoteInit.main(ZygoteInit.java:932)\n"
            f"Caused by: java.lang.IllegalStateException: Can not perform this action after onSaveInstanceState\n\tat {app}.LayerDialog.show(LayerDialog.kt:{71 + n % 2})\n\t... 11 more"))  # fmt: skip
        put(crash + 0.05, 1893, 2101, "W", "ActivityTaskManager", f"  Force finishing activity {app}/.MapActivity")
        put(crash + 0.2, 1204, 1204, "I", "Zygote", f"Process {dead} exited due to signal 9 (Killed)")
        put(
            crash + 0.9,
            1893,
            1950,
            "I",
            "ActivityManager",
            f"Start proc {dead + 37}:{app}/u0a214 for {{{app}/.MapActivity}}",
        )
    put(
        crashes[-1] + 1.5,
        1893,
        1950,
        "W",
        "ActivityManager",
        f"Process {app} has crashed too many times, killing! Reason: crashed quickly",
    )
    put(
        8.3 * HOUR,
        1893,
        1931,
        "E",
        "ActivityManager",
        f"ANR in {app} ({app}/.MapActivity)\nPID: {pid + 148}\nReason: Input dispatching timed out ({log.hexa(7)} {app}/{app}.MapActivity (server) is not responding. Waited 5001ms for MotionEvent)\nLoad: 21.4 / 18.02 / 11.9\nCPU usage from 0ms to 5122ms later:\n  104% {pid + 148}/{app}: 91% user + 13% kernel / faults: 8112 minor 4 major\n  22% 1893/system_server: 14% user + 8% kernel",
    )
    return log


def proxy_client() -> Log:
    """An office proxy through a certificate expiry that breaks one supplier's site."""
    log = Log("proxy")
    rng = log.rng
    apps = {
        "chrome.exe": 40,
        "Teams.exe": 25,
        "OUTLOOK.EXE": 14,
        "OneDrive.exe": 10,
        "svchost.exe": 8,
        "updater64.exe": 3,
    }
    sites = {
        "chrome.exe": ["www.example.com:443", "intranet.corp.example:80", "cdn.example.net:443", "supplier.example.org:443"],
        "Teams.exe": ["chat.example.com:443", "media.example.com:3478"], "OUTLOOK.EXE": ["mail.example.com:443"],
        "OneDrive.exe": ["files.example.com:443"], "svchost.exe": ["update.example.com:80", "time.example.com:123"],
        "updater64.exe": ["203.0.113.200:8443"],
    }  # fmt: skip
    expiry, end = 11.5 * HOUR, 12.3 * HOUR

    def put(at: float, text: str, *, lag: float = 0.0) -> None:
        log.add(at, f"[{when(at).strftime('%m.%d %H:%M:%S')}] {text}", lag=lag)

    def size(count: int) -> str:
        return f"{count} bytes" if count < 1024 else f"{count} bytes ({count / 1024:.1f} KB)"

    for at in log.arrivals(10.9 * HOUR, end, 700):
        name = rng.choices(list(apps), weights=list(apps.values()))[0]
        site = rng.choice(sites[name])
        shown = f"{name} *64" if rng.random() < 0.3 else name
        if site.startswith("supplier") and at > expiry:
            put(
                at,
                f"{shown} - {site} error : TLS handshake with the site failed: certificate has expired (notAfter=Oct 14 11:30:00 2025 GMT)",
            )
            for retry in range(rng.randint(0, 3)):
                put(
                    at + 1 + retry * 2,
                    f"{shown} - {site} error : TLS handshake with the site failed: certificate has expired (notAfter=Oct 14 11:30:00 2025 GMT)",
                )
            continue
        if rng.random() < 0.03:
            put(
                at,
                f"{shown} - {site} error : Could not connect to proxy proxy.corp.example:3128 - connection attempt failed with error 10061",
            )
            continue
        life = rng.paretovariate(0.9)
        put(at, f"{shown} - {site} open through proxy proxy.corp.example:3128 HTTPS")
        clock = f"{int(life // 60):02d}:{int(life % 60):02d}" if life >= 1 else "<1 sec"
        put(
            at + min(life, 1500),
            f"{shown} - {site} close, {size(int(400 * rng.paretovariate(0.9)) % 9_000_000)} sent, {size(int(900 * rng.paretovariate(0.6)) % 90_000_000)} received, lifetime {clock}",
        )
    # The updater calls home on a fixed beat, whatever the office is doing.
    for n in range(int((end - 10.9 * HOUR) / 60)):
        at = 10.9 * HOUR + n * 60
        put(at, "updater64.exe - 203.0.113.200:8443 open directly")
        put(at + 0.4, "updater64.exe - 203.0.113.200:8443 close, 512 bytes sent, 64 bytes received, lifetime <1 sec")
    put(11.9 * HOUR, "Settings reloaded: rule 'suppliers' changed from 'Proxy' to 'Block'")
    return log


SAMPLES: dict[str, Callable[[], Log]] = {
    "android_logcat.log": android_logcat,
    "apache_access.log": apache_access,
    "hdfs_system.log": hdfs_system,
    "hpc_cluster.log": hpc_cluster,
    "linux_system.log": linux_system,
    "openstack_nova.log": openstack_nova,
    "postgres_server.log": postgres_server,
    "proxy_client.log": proxy_client,
    "spark_application.log": spark_application,
    "zookeeper_cluster.log": zookeeper_cluster,
}


def main() -> None:
    """Write every sample log."""
    parser = argparse.ArgumentParser(description="Write the sample logs.")
    parser.add_argument("--out", type=Path, default=HERE, help="directory to write to (default: this one)")
    out: Path = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    for name, build in SAMPLES.items():
        text = build().render()
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"{name}: {text.count(chr(10))} lines, {len(text.encode()) // 1024} KB")


if __name__ == "__main__":
    main()
