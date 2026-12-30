#!/usr/bin/env python3
"""P3 live diagnostics over the onyx USBCDC debug port (RAM-only boot).

Boots the given image with `fastboot boot` (never flashes), captures the USBCDC
log into <log>, and drives the SXNU1 SHELL control verb (annsh) at scheduled
times to snapshot the Preferences app while it is stuck at the white card:

  t_ready+5s   : ps
  t_ready+100s : ps  (openapp27 waits 95s after boot before opening Preferences)
  then         : process/threads/maps for Preferences, SpringBoard, backboardd

USBCDC is a single byte stream shared by kernel log + SXNU1R replies, so this
tool reads and writes the same file descriptors (one O_RDWR fd per port).

Usage:
  diag_p3_live.py <boot.img> <out.log> [duration_seconds]
  ALREADY_FASTBOOT=1 diag_p3_live.py ...
  ADB=... FASTBOOT=... diag_p3_live.py ...
"""
import glob
import os
import re
import select
import subprocess
import sys
import termios
import time
import zlib

ADB = os.environ.get("ADB", "adb")
FASTBOOT = os.environ.get("FASTBOOT", "fastboot")
PORT_GLOB = os.environ.get("HACKIOS_PORT_GLOB", "/dev/cu.usbmodem*")


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def wait_fastboot(deadline):
    while time.time() < deadline:
        try:
            out = subprocess.run([FASTBOOT, "devices"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        if out.strip():
            return True
        time.sleep(0.3)
    return False


def open_raw(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CLOCAL | termios.CREAD
    attrs[3] = 0
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    return fd


def sxnu_frame(session, seq, verb, arg=None):
    body = "SXNU1 %016x %08x %s" % (session, seq, verb)
    if arg is not None:
        body += " " + arg.encode("utf-8").hex()
    crc = zlib.crc32(body.encode("ascii")) & 0xFFFFFFFF
    return (body + " %08x\n" % crc).encode("ascii")


class Driver:
    def __init__(self, log_path):
        self.log_path = log_path
        self.f = open(log_path, "wb", buffering=0)
        self.fds = {}          # path -> fd
        self.tail = b""        # last bytes of stream (for pattern scanning)
        self.session = None
        self.last_seq = 0
        self.first_port = None
        self.t_ready = None
        self.events = []       # (time, kind, detail)
        self.pid_pref = None
        self.pid_sb = None
        self.pid_bb = None
        self.sent = []         # scheduled (t, cmd)
        self.pending_reply = bytearray()

    # --- stream handling -------------------------------------------------
    def pump(self, timeout=0.05):
        ready, _, _ = select.select(list(self.fds.values()), [], [], timeout)
        for fd in ready:
            try:
                data = os.read(fd, 1 << 20)
            except OSError:
                continue
            if not data:
                continue
            self.f.write(data)
            self.f.flush()
            if self.first_port is None:
                for p, f in self.fds.items():
                    if f == fd:
                        self.first_port = p
            self.tail = (self.tail + data)[-65536:]
            self._scan()

    def _scan(self):
        if self.t_ready is None and b"annsh: ready" in self.tail:
            self.t_ready = time.time()
            self.events.append((self.t_ready, "ready", ""))
            log("annsh ready detected")
        for m in re.finditer(rb"P pid=(\d+) ppid=(\d+) uid=(\d+) stat=\d+ \S+ comm=([^\r\n]+)", self.tail):
            comm = m.group(4).strip().decode("utf-8", "replace")
            pid = int(m.group(1))
            if comm == "Preferences":
                self.pid_pref = pid
            elif comm == "SpringBoard":
                self.pid_sb = pid
            elif comm == "backboardd":
                self.pid_bb = pid
        m = re.search(rb"SXNU1R [0-9a-f]{16} [0-9a-f]{8} HELLO OK session=([0-9a-f]{16}) last_seq=([0-9a-f]{8})", self.tail)
        if m and self.session is None:
            self.session = int(m.group(1), 16)
            self.last_seq = int(m.group(2), 16)
            self.events.append((time.time(), "hello", "session=%016x last=%08x" % (self.session, self.last_seq)))
            log("HELLO OK session=%016x last_seq=%08x" % (self.session, self.last_seq))

    def write_frame(self, verb, arg=None):
        if not self.fds:
            log("no port to write %s" % verb)
            return False
        self.last_seq = (self.last_seq + 1) & 0xFFFFFFFF
        fr = sxnu_frame(self.session or 0, self.last_seq if verb != "HELLO" else 0, verb, arg)
        for p, fd in self.fds.items():
            try:
                os.write(fd, fr)
            except OSError as e:
                log("write %s failed: %s" % (p, e))
        log("sent %s %r seq=%08x" % (verb, arg, self.last_seq))
        return True

    def shell(self, cmd):
        self.sent.append((time.time(), cmd))
        return self.write_frame("SHELL", cmd)

    # --- main loop -------------------------------------------------------
    def run(self, duration, already_fastboot, img):
        if not already_fastboot:
            try:
                subprocess.run([ADB, "reboot", "bootloader"], capture_output=True, timeout=20)
            except (OSError, subprocess.SubprocessError) as e:
                log("adb reboot failed: %s" % e)
        if not wait_fastboot(time.time() + (5 if already_fastboot else 40)):
            log("no fastboot device")
            return 1
        try:
            r = subprocess.run([FASTBOOT, "boot", img], capture_output=True, text=True, timeout=120)
            log("fastboot boot rc=%d out=%s" % (r.returncode, (r.stdout + r.stderr).strip()[-160:]))
        except subprocess.TimeoutExpired as e:
            log("fastboot boot timeout: %s" % e)

        t0 = time.time()
        next_hello = None
        script_done = False
        while time.time() - t0 < duration:
            ports = set(glob.glob(PORT_GLOB))
            for p in list(self.fds):
                if p not in ports:
                    try:
                        os.close(self.fds.pop(p))
                    except OSError:
                        pass
            for p in ports - set(self.fds):
                try:
                    self.fds[p] = open_raw(p)
                    log("port open %s" % p)
                except OSError as e:
                    log("port open failed %s: %s" % (p, e))
            self.pump(0.03)
            now = time.time()

            if self.t_ready is not None and self.session is None and next_hello is None:
                next_hello = now + 2.0
            if next_hello is not None and self.session is None and now >= next_hello:
                self.write_frame("HELLO")
                next_hello = now + 3.0

            if self.session is not None and not script_done:
                dt = now - self.t_ready
                if dt >= 5.0 and not any(c == "ps" for _, c in self.sent):
                    self.shell("ps")
                if dt >= 100.0 and sum(1 for _, c in self.sent if c == "ps") == 1:
                    self.shell("ps")
                if dt >= 104.0 and self.pid_pref and not any(c.startswith("process %d" % self.pid_pref) for _, c in self.sent):
                    self.shell("threads %d" % self.pid_pref)
                    self.shell("process %d" % self.pid_pref)
                    self.shell("maps %d" % self.pid_pref)
                    if self.pid_sb:
                        self.shell("threads %d" % self.pid_sb)
                        self.shell("process %d" % self.pid_sb)
                    if self.pid_bb:
                        self.shell("threads %d" % self.pid_bb)
                if dt >= 122.0:
                    script_done = True
                    log("diag script done; pref=%s sb=%s bb=%s" % (self.pid_pref, self.pid_sb, self.pid_bb))
        log("capture loop finished, log bytes=%d" % os.path.getsize(self.log_path))
        for p, fd in self.fds.items():
            try:
                os.close(fd)
            except OSError:
                pass
        self.f.close()
        return 0


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    img, outpath = sys.argv[1], sys.argv[2]
    duration = int(sys.argv[3]) if len(sys.argv) > 3 else 180
    open(outpath, "wb").close()
    d = Driver(outpath)
    return d.run(duration, bool(os.environ.get("ALREADY_FASTBOOT")), img)


if __name__ == "__main__":
    sys.exit(main())