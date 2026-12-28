#!/usr/bin/env python3
"""Send SXNU1 control frames over the onyx XNU USBCDC debug port.

Protocol: usbcdc/kernel/QcomUsbControl.h
  SXNU1 <16hex session> <8hex seq> <VERB> <8hex crc32_of_prefix>\n
  SXNU1 <16hex session> <8hex seq> SHELL <hex-encoded command> <8hex crc32_of_prefix>\n
  Reply: SXNU1R <session> <seq> <VERB> <OK|ERR> ...\n

HELLO (session=0, seq=0) returns the current nonzero session. Every other verb
requires that session and seq = last_seq + 1.

SHELL queues the decoded command into the kernel mailbox read by /annibale/bin/annsh
(kern.annibale.cmd); annsh's output goes to the kernel/USBCDC log (annsh <seq>| ...).

Usage:
  sxnu_control.py HELLO
  sxnu_control.py STATUS
  sxnu_control.py REBOOT          # halt_all_cpus(TRUE): leave iOS, back to loader
  sxnu_control.py SHELL ls /      # run one annsh command
  sxnu_control.py SCREENSHOT
"""
import glob
import os
import re
import select
import sys
import termios
import time
import zlib


def frame(session, seq, verb, arg=None):
    body = f"SXNU1 {session:016x} {seq:08x} {verb}"
    if arg is not None:
        body += " " + arg.encode('utf-8').hex()
    crc = zlib.crc32(body.encode('ascii')) & 0xffffffff
    return (body + f" {crc:08x}\n").encode('ascii')


def open_raw(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0                                   # iflag
    attrs[1] = 0                                   # oflag
    attrs[2] = termios.CS8 | termios.CLOCAL | termios.CREAD
    attrs[3] = 0                                   # lflag
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    return fd


def drain(fd, seconds):
    end = time.time() + seconds
    out = bytearray()
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.15)
        if r:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if chunk:
                out += chunk
                end = time.time() + 0.4
    return bytes(out)


def talk(fd, session, seq, verb, arg=None, wait=1.2):
    drain(fd, 0.15)
    os.write(fd, frame(session, seq, verb, arg))
    return drain(fd, wait)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    verb = sys.argv[1].upper()
    arg = None
    if verb == 'SHELL':
        arg = ' '.join(sys.argv[2:]).strip()
        if not arg:
            print('SHELL needs a command, e.g. SHELL ls /')
            return 2
        if len(arg.encode('utf-8')) > 40:
            print('SHELL command too long (max 40 bytes; SXNU1 line limit is 127)')
            return 2
    ports = sorted(glob.glob(os.environ.get('HACKIOS_PORT_GLOB', '/dev/cu.usbmodem*')))
    if not ports:
        print('no /dev/cu.usbmodem* port')
        return 1
    for port in ports:
        print(f'== {port}', flush=True)
        try:
            fd = open_raw(port)
        except OSError as e:
            print('open failed:', e)
            continue
        try:
            hello = talk(fd, 0, 0, 'HELLO', None, 1.5)
            text = hello.decode('ascii', 'replace')
            print('HELLO:', text[-500:].strip(), flush=True)
            m = re.search(r'SXNU1R\s+[0-9a-fA-F]{16}\s+[0-9a-fA-F]{8}\s+HELLO\s+OK\s+session=([0-9a-fA-F]{16})\s+last_seq=([0-9a-fA-F]{8})', text)
            if not m:
                continue
            session = int(m.group(1), 16)
            last_seq = int(m.group(2), 16)
            print(f'HELLO OK session={session:016x} last_seq={last_seq:08x}', flush=True)
            if verb == 'HELLO':
                return 0
            reply = talk(fd, session, (last_seq + 1) & 0xffffffff, verb, arg, 0.8 if verb == 'REBOOT' else 2.0)
            print(f'{verb}:', reply.decode('ascii', 'replace')[-800:].strip(), flush=True)
            return 0
        finally:
            os.close(fd)
    return 1


if __name__ == '__main__':
    sys.exit(main())
