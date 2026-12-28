#!/usr/bin/env python3
"""Boot a HackiOS image on the phone (RAM only) and capture the USBCDC kernel log.

Steps: adb reboot bootloader -> wait for fastboot -> fastboot boot <img> ->
watch every /dev/cu.usbmodem* port until the timeout expires, writing bytes to <log>.

Nothing is flashed: `fastboot boot` loads the image into RAM, a reboot returns to Android.

Usage:
  capture_boot.py boot.img out/logs/diagN.log [seconds]
  ALREADY_FASTBOOT=1 capture_boot.py ...        # phone is already in fastboot
  ADB=/path/adb FASTBOOT=/path/fastboot ...     # non-PATH tool locations
"""
import glob
import os
import select
import subprocess
import sys
import time

ADB = os.environ.get("ADB", "adb")
FASTBOOT = os.environ.get("FASTBOOT", "fastboot")
PORT_GLOB = os.environ.get("HACKIOS_PORT_GLOB", "/dev/cu.usbmodem*")


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def wait_fastboot(deadline):
    while time.time() < deadline:
        try:
            out = subprocess.run([FASTBOOT, "devices"], capture_output=True,
                                 text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        if out.strip():
            return True
        time.sleep(0.3)
    return False


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    img, outpath = sys.argv[1], sys.argv[2]
    duration = int(sys.argv[3]) if len(sys.argv) > 3 else 150

    open(outpath, "wb").close()
    already = bool(os.environ.get("ALREADY_FASTBOOT"))
    if not already:
        try:
            subprocess.run([ADB, "reboot", "bootloader"], capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as e:
            log("adb reboot failed: %s" % e)
    if not wait_fastboot(time.time() + (5 if already else 40)):
        log("no fastboot device")
        return 1

    try:
        r = subprocess.run([FASTBOOT, "boot", img], capture_output=True,
                           text=True, timeout=120)
        log("fastboot boot rc=%d out=%s" % (r.returncode, (r.stdout + r.stderr).strip()[-200:]))
    except subprocess.TimeoutExpired as e:
        log("fastboot boot timeout: %s" % e)

    opened, sizes = {}, {}
    t0 = time.time()
    with open(outpath, "wb", buffering=0) as f:
        while time.time() - t0 < duration:
            ports = set(glob.glob(PORT_GLOB))
            for p in list(opened):
                if p not in ports:
                    log("port gone %s bytes=%d" % (p, sizes[p]))
                    try:
                        os.close(opened.pop(p))
                    except OSError:
                        pass
            for p in ports - set(opened):
                try:
                    opened[p] = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
                    sizes[p] = 0
                    log("port open %s" % p)
                except OSError as e:
                    log("port open failed %s: %s" % (p, e))
            for p, fd in list(opened.items()):
                try:
                    ready, _, _ = select.select([fd], [], [], 0.05)
                    if not ready:
                        continue
                    data = os.read(fd, 1 << 20)
                    if data:
                        f.write(data)
                        sizes[p] += len(data)
                        f.flush()
                except (BlockingIOError, InterruptedError):
                    pass
                except OSError as e:
                    log("port read err %s: %s" % (p, e))
                    try:
                        os.close(opened.pop(p))
                    except OSError:
                        pass
            time.sleep(0.03)
        for p, fd in opened.items():
            log("final %s bytes=%d" % (p, sizes[p]))
            try:
                os.close(fd)
            except OSError:
                pass
    log("done total=%d" % os.path.getsize(outpath))
    return 0


if __name__ == "__main__":
    sys.exit(main())