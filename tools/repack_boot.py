#!/usr/bin/env python3
"""Rebuild an onyx HackiOS Android-boot image from the verified r54 base.
Replaces loader.efi/kernel/ramdisk inside the XNUP payload, optionally adds/replaces a
`checkpoint` entry, recompresses the payload gzip and refreshes boot header.
Usage:
  repack_boot.py --base r54.img --kernel mach.bin --loader loader.efi \
      --output out.img [--checkpoint N] [--cmdline-file cmd.txt] [--usb]
"""
import argparse, gzip, hashlib, struct, zlib

PAGE = 2048
ENTRY = 24
ALIGN = 16

def parse_payload(blob):
    i = blob.find(b'XNUP')
    if i < 0:
        raise SystemExit('XNUP not found')
    psize = struct.unpack_from('<I', blob, i + 4)[0]
    p = i + 8
    end = p + psize
    entries = []
    while p + ENTRY <= end:
        raw = blob[p:p + ENTRY]
        name = raw[:16].split(b'\0')[0]
        sz = struct.unpack_from('<I', raw, 16)[0]
        data = blob[p + ENTRY:p + ENTRY + sz]
        if not name:
            break
        entries.append([name, data])
        p += ENTRY + ((sz + ALIGN - 1) // ALIGN) * ALIGN
    return i, entries

def build_payload(entries):
    out = bytearray(b'XNUP\0\0\0\0')
    for name, data in entries:
        nm = name[:16].ljust(16, b'\0')
        out += nm + struct.pack('<I', len(data)) + b'\0' * 4
        out += data
        # loader advances by sizeof(payload_entry) + align16(entry.size); pad the
        # entry's own data, not the absolute offset (24-byte header shifts phase)
        out += b'\0' * ((-len(data)) % ALIGN)
    out += b'\0' * ENTRY
    psize = len(out) - 8
    struct.pack_into('<I', out, 4, psize)
    return bytes(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True)
    ap.add_argument('--kernel')
    ap.add_argument('--loader')
    ap.add_argument('--ramdisk', help='replace the root APFS image in the payload ramdisk entry')
    ap.add_argument('--leftover-loader', help='replace the backup/resident loader too')
    ap.add_argument('--output', required=True)
    ap.add_argument('--checkpoint', type=int)
    ap.add_argument('--cmdline-file')
    ap.add_argument('--usb', action='store_true')
    a = ap.parse_args()

    img = open(a.base, 'rb').read()
    assert img[:8] == b'ANDROID!'
    ksize = struct.unpack_from('<I', img, 8)[0]
    k = img[PAGE:PAGE + ksize]
    # v1 boot images carry the device tree appended after the gzip stream inside the
    # kernel section (kernel_size covers gz + dtb). Keep it! Dropping the dtb makes
    # OpenDuet die with no device tree (or ABL hand off a tree-less kernel).
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    blob = d.decompress(k) + d.flush()
    dtb = d.unused_data
    off, entries = parse_payload(blob)
    prefix = blob[:off]

    new_entries = []
    have = set()
    for name, data in entries:
        if a.kernel and name == b'kernel':
            data = open(a.kernel, 'rb').read()
        if a.loader and name == b'loader.efi':
            data = open(a.loader, 'rb').read()
        if a.ramdisk and name == b'ramdisk':
            data = open(a.ramdisk, 'rb').read()
        if a.cmdline_file and name == b'cmdline':
            # The HackiOS loader (hakios-upstream arch/arm64/boot/src/payload.c
            # payload_text()) requires the cmdline entry to hold a NUL inside its
            # size -- otherwise it reports "payload entry 'cmdline' has no end to
            # its text: the payload is damaged" and never starts the kernel
            # (which looks exactly like a 0-byte USBCDC capture).  The kernel
            # also stops parsing at the first NUL, so the entry is: text + one
            # trailing NUL, no embedded NULs.
            raw = open(a.cmdline_file, 'rb').read().rstrip(b'\0\n')
            if b'\0' in raw:
                raise SystemExit('cmdline file has an embedded NUL byte: %s' % a.cmdline_file)
            data = raw + b'\0'
        if name in (b'checkpoint',):
            continue  # re-added at end
        new_entries.append([name, data])
        have.add(name)
    if a.usb:
        new_entries = [e for e in new_entries if e[0] != b'usb']
        new_entries.append([b'usb', b''])
    if a.checkpoint is not None:
        new_entries.append([b'checkpoint', (str(a.checkpoint) + '\0').encode()])
    new_payload = build_payload(new_entries)
    new_blob = prefix + new_payload
    new_k = gzip.compress(new_blob, compresslevel=6, mtime=0)
    ksec = new_k + dtb

    # header: keep v1 fields except kernel_size / ID; ramdisk stays 5-byte dummy
    hdr = bytearray(img[:PAGE])
    struct.pack_into('<I', hdr, 8, len(ksec))
    rsize = struct.unpack_from('<I', hdr, 16)[0]  # 5
    dummy = img[PAGE + ((ksize + PAGE - 1) // PAGE) * PAGE:PAGE + ((ksize + PAGE - 1) // PAGE) * PAGE + rsize]
    digest = hashlib.sha1(ksec).digest() + hashlib.sha1(dummy).digest()
    hdr[576:608] = (digest + b'\0' * 32)[:32]

    out = bytearray(hdr)
    out += ksec
    while len(out) % PAGE:
        out += b'\0'
    out += dummy
    while len(out) % PAGE:
        out += b'\0'
    min_len = len(img)  # pad to original 96 MiB allocation
    if len(out) < min_len:
        out += b'\0' * (min_len - len(out))
    while len(out) % PAGE:
        out += b'\0'
    open(a.output, 'wb').write(out)
    print(f'wrote {a.output}: {len(out)} bytes, kernel_gz={len(new_k)}, dtb={len(dtb)}, entries={[(n.decode(),len(d)) for n,d in new_entries]}')
    print('kernel sha256', hashlib.sha256(open(a.kernel, 'rb').read()).hexdigest()[:16] if a.kernel else 'unchanged')

if __name__ == '__main__':
    main()
