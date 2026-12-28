#!/usr/bin/env python3
"""Replace a compressed file inside a raw APFS system volume, in place.

Why: rebuilding the whole system volume takes tens of minutes; swapping one dylib
(bundle binary) takes about half a minute.  The file must already be stored as a
zlib decmpfs file with its bytes in the resource fork (ctype 4), which is how the
iOS 26 system volume stores binaries.  The new file may be larger than the old one,
as long as the compressed pieces still fit before the resource fork map.

What it does:
  1. resolves the path to an inode, reads its com.apple.decmpfs header;
  2. splits the new binary into 64 KiB pieces and zlib-compresses each one;
  3. rebuilds the HFS-style resource fork (piece table + data), keeping the map;
  4. rewrites the decmpfs header's uncompressed size, recomputes the block's
     Fletcher-64, writes the bytes back at the same physical offset;
  5. re-opens the image and verifies size and contents hash.

Usage:
  apfs_inject.py --image in.apfs --path /lib/Foo.bundle/Foo --binary Foo \
      --output out.apfs [--volume NAME] [--verify-only]

The APFS reader (tools/apfs/) comes from the K90 userland project (MIT).
"""
import argparse
import hashlib
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "apfs"))
import apfs  # noqa: E402

BLOCK = 4096
PIECE = 64 * 1024


def load_image(path):
    with open(path, "rb") as f:
        return bytearray(f.read())


def resolve_inode(image_path, path, volume):
    container = apfs.Container(image_path)
    vol = apfs.pick_volume(container, volume)
    hit = vol.lookup(path)
    if hit is None:
        raise SystemExit("path not found: %s" % path)
    oid, dtype = hit
    inode = vol.inode(oid)
    if inode is None:
        raise SystemExit("inode %d missing" % oid)
    return vol, inode


def build_pieces(payload):
    pieces = [zlib.compress(payload[i:i + PIECE], 9)
              for i in range(0, len(payload), PIECE)]
    return pieces


def rewrite_decmpfs_header(raw, old_header, new_size):
    off = raw.find(old_header)
    if off <= 0:
        raise SystemExit("decmpfs header not found in image")
    if raw.find(old_header, off + 1) != -1:
        raise SystemExit("decmpfs header not unique; refusing to guess")
    blk_no, in_blk = divmod(off, BLOCK)
    blk = bytearray(raw[blk_no * BLOCK:(blk_no + 1) * BLOCK])
    if not apfs.checksum_ok(blk):
        raise SystemExit("block %d checksum invalid before patch" % blk_no)
    if bytes(blk[in_blk:in_blk + len(old_header)]) != old_header:
        raise SystemExit("decmpfs header offset mismatch")
    magic, ctype, _old = struct.unpack_from("<IIQ", old_header, 0)
    new_header = struct.pack("<IIQ", magic, ctype, new_size)
    blk[in_blk:in_blk + 16] = new_header
    blk[:8] = apfs.fletcher64(bytes(blk[8:])).to_bytes(8, "little")
    if not apfs.checksum_ok(blk):
        raise SystemExit("block %d checksum invalid after patch" % blk_no)
    raw[blk_no * BLOCK:(blk_no + 1) * BLOCK] = blk
    return new_header


def rewrite_resource_fork(raw, rsrc_old, pieces):
    probe = rsrc_old[:128]
    off = raw.find(probe)
    if off <= 0 or off % BLOCK:
        raise SystemExit("resource fork start not found on a block boundary")
    if raw.find(probe, off + 1) != -1:
        raise SystemExit("resource fork start not unique; refusing to guess")

    data_off, map_off, data_len, map_len = struct.unpack_from(">IIII", rsrc_old, 0)
    map_bytes = bytes(rsrc_old[map_off:map_off + map_len])
    base = data_off + 4
    table_len = 4 + 8 * len(pieces)
    first_piece = base + table_len
    total = sum(len(p) for p in pieces)
    capacity = map_off - first_piece
    # Piece offsets are measured from `base` (the start of the table), not from the
    # fork's start: the reader computes rsrc[base + off].  The first piece therefore
    # starts right after the table, i.e. at offset `table_len`.
    if total > capacity:
        raise SystemExit(
            "compressed size %d exceeds capacity %d by %d bytes; the file does not fit"
            % (total, capacity, total - capacity))

    rsrc = bytearray(len(rsrc_old))
    struct.pack_into(">IIII", rsrc, 0, data_off, map_off, data_len, map_len)
    struct.pack_into(">I", rsrc, data_off, data_len)
    struct.pack_into("<I", rsrc, base, len(pieces))
    cur = table_len
    for i, piece in enumerate(pieces):
        struct.pack_into("<II", rsrc, base + 4 + 8 * i, cur, len(piece))
        rsrc[base + cur:base + cur + len(piece)] = piece
        cur += len(piece)
    rsrc[map_off:map_off + map_len] = map_bytes
    raw[off:off + len(rsrc)] = rsrc
    return off, total, capacity - total


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", required=True, help="raw APFS volume")
    ap.add_argument("--path", required=True, help="absolute path inside the volume")
    ap.add_argument("--binary", help="replacement file")
    ap.add_argument("--output", required=True)
    ap.add_argument("--volume", help="volume name or index (default: first with a root dir)")
    args = ap.parse_args()

    payload = open(args.binary, "rb").read()
    print("new file   %d bytes  sha256 %s" % (len(payload), hashlib.sha256(payload).hexdigest()))

    vol, inode = resolve_inode(args.image, args.path, args.volume)
    header = inode.decmpfs
    if header is None:
        raise SystemExit("%s is not decmpfs-compressed; this tool only replaces ctype 4 files"
                         % args.path)
    magic, ctype, old_size = struct.unpack_from("<IIQ", header, 0)
    if magic != apfs.DECMPFS_MAGIC:
        raise SystemExit("bad decmpfs magic 0x%08x" % magic)
    if ctype != 4:
        raise SystemExit("compression type %d is not supported (need 4, resource fork zlib)"
                         % ctype)
    print("inode      %d  path %s" % (inode.obj_id, args.path))
    print("decmpfs    ctype %d  old size %d" % (ctype, old_size))

    rsrc_old = vol.xattr_bytes(inode.obj_id, apfs.RSRC_FORK_XATTR_NAME, inode.xattrs)
    if rsrc_old is None:
        raise SystemExit("inode %d has no resource fork" % inode.obj_id)

    pieces = build_pieces(payload)
    print("pieces     %d x %d KiB compressed" % (len(pieces), PIECE // 1024))

    raw = load_image(args.image)
    new_header = rewrite_decmpfs_header(raw, header, len(payload))
    off, total, headroom = rewrite_resource_fork(raw, rsrc_old, pieces)
    print("rsrc fork  off %d (block %d)  data %d  headroom %d"
          % (off, off // BLOCK, total, headroom))
    with open(args.output, "wb") as f:
        f.write(raw)
    print("wrote      %s (%d bytes)" % (args.output, len(raw)))

    container = apfs.Container(args.output)
    v2 = apfs.pick_volume(container, args.volume)
    oid, _ = v2.lookup(args.path)
    inode2 = v2.inode(oid)
    data = inode2.contents()
    ok = (inode2.size == len(payload) and
          hashlib.sha256(data).hexdigest() == hashlib.sha256(payload).hexdigest())
    print("verify     size %d  contents %s  match %s"
          % (inode2.size, "ok" if len(data) == len(payload) else "len-mismatch", ok))
    print("header     %s" % (struct.unpack_from("<IIQ", new_header, 0),))
    if not ok:
        raise SystemExit("verification failed")


if __name__ == "__main__":
    main()