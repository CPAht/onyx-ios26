#!/usr/bin/env python3
"""Extract + decrypt iPhone18,2 iOS 26.6.2 (23G90) disk images from local IPSW."""
import os, subprocess, sys, zipfile, plistlib

IPSW = "/Users/ht/Downloads/iPhone18,2_26.6.2_23G90_Restore.ipsw"
OUT = "/Users/ht/Doubao/chats/2026-12-23/new-chat-21/turbo4pro-ios26/ipsw-iPhone18,2"
AEA_KEY = "/Users/ht/WorkBuddy/2026-12-15-15-38-58/k90-port-ref/tools/ipsw/aea-key.py"
os.makedirs(OUT, exist_ok=True)

# Read Paths from BuildManifest rather than hardcode
bm = plistlib.loads(zipfile.ZipFile(IPSW).read("BuildManifest.plist"))
ident = bm["BuildIdentities"][0]
man = ident["Manifest"]
members = {
    "os.dmg": (man["OS"]["Info"]["Path"], True),
    "systemos.dmg": (man["Cryptex1,SystemOS"]["Info"]["Path"], True),
    "appos.dmg": (man["Cryptex1,AppOS"]["Info"]["Path"], False),
}
print("IPSW:", IPSW)
print("Members:", members)
z = zipfile.ZipFile(IPSW)
infos = {i.filename: i for i in z.infolist()}

def extract_member(member, raw):
    if os.path.isfile(raw) and os.path.getsize(raw) == infos[member].file_size:
        print(f"  raw exists {raw} ({os.path.getsize(raw):,})", flush=True)
        return
    print(f"  extracting {member} ...", flush=True)
    with z.open(member) as src, open(raw, "wb") as dst:
        total = 0
        while True:
            chunk = src.read(32 * 1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)
            total += len(chunk)
            if total % (1024**3) < 32*1024*1024:
                print(f"    {total/2**30:.2f} GiB", flush=True)
    print(f"  extracted {member}: {total:,} bytes", flush=True)

for output, (member, encrypted) in members.items():
    final = os.path.join(OUT, output)
    if os.path.isfile(final) and os.path.getsize(final) > 0:
        print(f"[{output}] exists {os.path.getsize(final):,}, skip")
        continue
    raw = os.path.join(OUT, member)
    extract_member(member, raw)
    if not encrypted:
        os.replace(raw, final)
        print(f"[{output}] plain -> {final}")
        continue
    print(f"[{output}] AEA decrypt {member} ...", flush=True)
    key = subprocess.check_output([sys.executable, AEA_KEY, raw], text=True).strip()
    subprocess.run(["aea", "decrypt", "-key-value", "base64:" + key, "-i", raw, "-o", final], check=True)
    os.remove(raw)
    print(f"[{output}] decrypted -> {final} ({os.path.getsize(final):,})", flush=True)
print("DONE")
