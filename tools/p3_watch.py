#!/usr/bin/env python3
"""Capture onyx USBCDC logs and, on the same ports, drive the SXNU1 control
channel to snapshot Preferences/SpringBoard threads when an app launch is seen.

Read-only with respect to the phone: it only reads USB CDC output and sends
SXNU1 HELLO / SHELL commands (annsh: ps / threads / process / maps). It never
sends REBOOT.
"""
import glob
import os
import re
import select
import sys
import termios
import time
import zlib

LOG_PATH = os.environ.get(
    'P3_WATCH_LOG',
    '/Users/ht/Doubao/chats/2026-12-23/new-chat-21/turbo4pro-ios26/out/logs/diag48-rerun-20261229.log')
CTRL_PATH = os.environ.get(
    'P3_WATCH_CTRL',
    '/Users/ht/Doubao/chats/2026-12-23/new-chat-21/turbo4pro-ios26/out/logs/diag48-rerun-control-20261229.txt')
STATUS_PATH = os.environ.get('P3_WATCH_STATUS', '/tmp/p3_watch_status.txt')
CMD_PATH = os.environ.get('P3_WATCH_CMD', '/tmp/p3_watch_cmd')
MAX_SECONDS = int(os.environ.get('P3_WATCH_SECONDS', '1200'))

FRAME_RE = re.compile(
    r'SXNU1R\s+[0-9a-fA-F]{16}\s+[0-9a-fA-F]{8}\s+([A-Z]+)\s+([^\r\n]*)')
HELLO_OK_RE = re.compile(
    r'SXNU1R\s+[0-9a-fA-F]{16}\s+[0-9a-fA-F]{8}\s+HELLO\s+OK\s+session=([0-9a-fA-F]{16})\s+last_seq=([0-9a-fA-F]{8})')


def frame(session, seq, verb, arg=None):
    body = f'SXNU1 {session:016x} {seq:08x} {verb}'
    if arg is not None:
        body += ' ' + arg.encode('utf-8').hex()
    crc = zlib.crc32(body.encode('ascii')) & 0xffffffff
    return (body + f' {crc:08x}\n').encode('ascii')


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


class Watch:
    def __init__(self):
        self.t0 = time.time()
        self.log_f = open(LOG_PATH, 'ab', buffering=0)
        self.ctrl_f = open(CTRL_PATH, 'a', buffering=1, encoding='utf-8')
        self.ports = {}
        self.control_path = None
        self.session = None
        self.seq = 0
        self.queue = []
        self.ps_sent = False
        self.app_seen = False
        self.auto_pid = None
        self.auto_done = set()
        self.last_hello = 0.0
        self.last_status = 0.0
        self.last_log_size = self.log_f.tell()
        self.text_tail = ''
        self.ctrl_tail = ''
        self.cmd_seen = 0
        self.sb_pid = 243
        self.pref_pid = None
        self.openapp_seen = False
        self.second_snap = False

    def note(self, msg):
        line = f'[{time.strftime("%H:%M:%S")}] {msg}'
        print(line, flush=True)
        self.ctrl_f.write(line + '\n')

    def send_frame(self, verb, arg=None):
        if self.control_path is None or self.session is None:
            return False
        fd = self.ports.get(self.control_path)
        if fd is None:
            return False
        self.seq = (self.seq + 1) & 0xffffffff
        f = frame(self.session, self.seq, verb, arg)
        try:
            os.write(fd, f)
        except OSError as e:
            self.note(f'write {verb} failed on {self.control_path}: {e}')
            return False
        if verb == 'SHELL':
            self.note(f'TX SHELL {arg!r} seq={self.seq:08x}')
        return True

    def queue_cmd(self, cmd, delay=1.2):
        self.queue.append([time.time() + delay, cmd])

    def ensure_auto_snapshot(self):
        if not self.app_seen:
            return
        if self.session is None:
            return
        pid = self.pref_pid
        if pid is None:
            return
        for key, cmd, delay in [
            ('threads_pref', f'threads {pid}', 0.0),
            ('process_pref', f'process {pid}', 3.0),
            ('maps_pref', f'maps {pid}', 6.0),
            ('threads_sb', f'threads {self.sb_pid}', 9.0),
            ('process_sb', f'process {self.sb_pid}', 12.0),
            ('maps_sb', f'maps {self.sb_pid}', 15.0),
            ('threads_bb', 'threads 35', 18.0),
        ]:
            if key not in self.auto_done:
                self.auto_done.add(key)
                self.queue_cmd(cmd, delay)
                self.note(f'queue auto {key}: {cmd}')
        if not self.second_snap and time.time() - self.app_seen_at() > 9:
            self.second_snap = True

    def app_seen_at(self):
        return getattr(self, '_app_seen_at', time.time())

    def process_text(self, chunk):
        txt = chunk.decode('utf-8', 'replace')
        self.text_tail = (self.text_tail + txt)[-200000:]
        # Capture SpringBoard PID from usual console lines.
        m = re.search(r'SpringBoard\[(\d+):', self.text_tail)
        if m:
            self.sb_pid = int(m.group(1))
        if not self.openapp_seen and ('openapp27' in self.text_tail or 'Preferences[' in self.text_tail):
            self.openapp_seen = True
            self.note('detected openapp27/Preferences launch in console')
            # Wait briefly for Preferences[PID] line to appear.
        m = re.search(r'Preferences\[(\d+)[:\]]', self.text_tail)
        if m:
            pid = int(m.group(1))
            if pid != self.pref_pid:
                self.pref_pid = pid
                self.note(f'detected Preferences pid={pid} SpringBoard={self.sb_pid}')
        if (self.pref_pid is not None and not self.app_seen):
            self.app_seen = True
            self._app_seen_at = time.time()
            self.ensure_auto_snapshot()
            if not self.ps_sent and self.session is not None:
                self.ps_sent = True
                self.queue_cmd('ps', 2.0)
        # A later second thread snapshot, from a repeated trigger line or manual file.
        if self.app_seen and self.session is not None and self.pref_pid and not self.second_snap:
            if self.text_tail.count('Preferences[') >= 1 and time.time() - getattr(self, '_app_seen_at', time.time()) > 12:
                self.second_snap = True
                self.queue_cmd(f'threads {self.pref_pid}', 0.2)
                self.note(f'queue second snapshot: threads {self.pref_pid}')

    def poll_manual_cmds(self):
        try:
            st = os.stat(CMD_PATH)
        except OSError:
            return
        if st.st_size < self.cmd_seen:
            self.cmd_seen = 0
        if st.st_size == self.cmd_seen:
            return
        try:
            with open(CMD_PATH, 'r', encoding='utf-8') as f:
                data = f.read()
        except OSError:
            return
        new = data[self.cmd_seen:]
        self.cmd_seen = len(data)
        for line in new.splitlines():
            cmd = line.strip()
            if cmd:
                self.queue_cmd(cmd, 0.2)
                self.note(f'manual queued: {cmd}')

    def run(self):
        self.note(f'watch start log={LOG_PATH} ctrl={CTRL_PATH} seconds={MAX_SECONDS}')
        while time.time() - self.t0 < MAX_SECONDS:
            now = time.time()
            ports = set(glob.glob('/dev/cu.usbmodem*'))
            for p in list(self.ports):
                if p not in ports:
                    self.note(f'port gone: {p}')
                    try:
                        os.close(self.ports.pop(p))
                    except OSError:
                        pass
                    if self.control_path == p:
                        self.control_path = None
                        self.session = None
            for p in sorted(ports):
                if p not in self.ports:
                    try:
                        self.ports[p] = open_raw(p)
                        self.note(f'port open: {p}')
                    except OSError as e:
                        self.note(f'open failed {p}: {e}')
            if self.ports and self.session is None and now - self.last_hello > 2.0:
                self.last_hello = now
                # Try HELLO on every port until one answers. HELLO does not advance seq.
                for p, fd in self.ports.items():
                    try:
                        os.write(fd, frame(0, 0, 'HELLO'))
                    except OSError as e:
                        self.note(f'HELLO write failed {p}: {e}')
            if self.queue and self.session is not None and self.queue[0][0] <= now:
                _, cmd = self.queue.pop(0)
                if not self.send_frame('SHELL', cmd):
                    self.queue.insert(0, [now + 1.0, cmd])
            r, _, _ = select.select(list(self.ports.values()), [], [], 0.1)
            for p, fd in list(self.ports.items()):
                if fd not in r:
                    continue
                try:
                    chunk = os.read(fd, 1 << 20)
                except (BlockingIOError, InterruptedError):
                    continue
                except OSError as e:
                    self.note(f'read failed {p}: {e}')
                    continue
                if not chunk:
                    continue
                self.log_f.write(chunk)
                txt = chunk.decode('ascii', 'replace')
                self.ctrl_tail = (self.ctrl_tail + txt)[-8192:]
                hm = HELLO_OK_RE.search(self.ctrl_tail)
                if hm and self.session is None:
                    self.session = int(hm.group(1), 16)
                    self.seq = int(hm.group(2), 16)
                    self.control_path = p
                    self.note(f'control HELLO OK on {p} session={self.session:016x} last_seq={self.seq:08x}')
                    if not self.ps_sent:
                        self.ps_sent = True
                        self.queue_cmd('ps', 0.5)
                fm_new = FRAME_RE.findall(txt)
                for verb, rest in fm_new:
                    if verb != 'HELLO':
                        self.ctrl_f.write(f'RX {p} {verb} {rest}\n')
                self.process_text(chunk)
            self.poll_manual_cmds()
            if self.session is not None:
                self.ensure_auto_snapshot()
            if now - self.last_status > 5.0:
                self.last_status = now
                size = self.log_f.tell()
                status = (f'ports={sorted(self.ports)} control={self.control_path} '
                          f'session={"ok" if self.session is not None else "none"} '
                          f'pref_pid={self.pref_pid} sb_pid={self.sb_pid} '
                          f'openapp_seen={self.openapp_seen} queue={len(self.queue)} '
                          f'size={size} last_growth={size - self.last_log_size}')
                self.last_log_size = size
                try:
                    with open(STATUS_PATH, 'w', encoding='utf-8') as f:
                        f.write(status + '\n')
                except OSError:
                    pass
        self.note('watch timeout; exiting')
        for fd in self.ports.values():
            try:
                os.close(fd)
            except OSError:
                pass
        self.log_f.close()
        self.ctrl_f.close()


if __name__ == '__main__':
    Watch().run()