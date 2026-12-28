#!/usr/bin/env python3
"""Export/parse onyx DTB and classify every 'compatible' string.

Modes:
  Android (root, A slot):  python3 tools/onyx_dtb_classify.py --device
  Existing DTS:            python3 tools/onyx_dtb_classify.py --dts truth/base_dts/vendor_boot.img.0.dts
  Existing DTB:            python3 tools/onyx_dtb_classify.py --dtb path/to/file.dtb

Output: Markdown table (node path | compatible | class | note) + counts.
Classes are a triage aid for XNU porting, not a hardware driver claim:
  可伪装 : standard block already covered by an existing XNU/loader driver once
           compatible/reg is remapped in the boot DTB (verify per node before use).
  需重写 : vendor Linux driver exists; XNU kext needs a device-specific port.
  需新写 : onyx/SM8735-specific glue, firmware-loader or userspace protocol stack.
"""
import argparse, os, re, subprocess, sys, collections

# Ordered: first match wins. All entries cite onyx DTS evidence where applicable.
RULES = [
    # loader/UEFI/standard ARM blocks already understood by XNU or easy to alias
    (r'^(arm,psci|arm,psci-1\.0|arm,idle-state|domain-idle-state|arm,cortex-a|cache|simple-bus|syscon|fixed-clock|arm,primecell)$', '可伪装', 'standard ARM block; verify clock/reset parenting'),
    (r'^(qcom,smem|qcom,cmd-db|qcom,qfprom|qcom,tuna-qfprom|qcom,scm|qcom,smcinvoke|ramoops)$', '可伪装', 'linear shared/static block; map via loader or XNU early mmu'),
    (r'^(qcom,kgsl-3d0|qcom,adreno-gpu-gen8-6-0|qcom,adreno-smmu|qcom,qsmmu-v500|qcom,qtb500|qcom,qsmmuv500-tbu|qcom,smmu-kgsl-cb)$', '需重写', 'Adreno 825 / QSMMUv500; target of NativeAdrenoMetalV2 + 4K->16K SMMU adapter'),
    (r'^(qcom,ufshc|qcom,ufsphy.*)$', '需重写', 'UFSHC @0x1d84000; native UFS driver port + 64-bit LBA/APFS'),
    (r'^(qcom,mdss|qcom,dsi-|qcom,sde|mca,mca_panel|novatek,NVT-ts-spi|xiaomi-touch|st,fts)$', '需重写', 'display/touch; touch already bring-up path, display modes need IOFramebuffer port'),
    (r'^(qcom,pci-msm|qcom,pci-msi|qcom,pcie|qcom,pcie-.*)$', '需重写', 'PCIe0 @0x1c00000 for WCN7750; needs link training + MSI + PCIe root complex'),
    (r'^(qcom,tuna-wpss-pas|qcom,wcn7750|qcom,qrtr-mhi|qcom,qrtr-gunyah)$', '需新写', 'WCN7750 WiFi/BT subsystem; firmware wpss.mdt + MHI/QRTR glue'),
    (r'^(qcom,tuna-modem-pas|qcom,mhi|qcom,ipa|qcom,ipa-.*|qcom,glink|qcom,smem.*)$', '需新写', '5G modem: PAS boot + QMI/QRTR + IPA data path glue'),
    (r'^(qcom,csiphy|qcom,csi|qcom,cam-|qcom,cci|qcom,msm-cam|qcom,csid|qcom,vfe|qcom,camcc|qcom,cam-crm).*$', '需重写', '3-ISP/camera complex (csiphy2.2.1, csid975, tfe975, icp v2.1)'),
    (r'^(qcom,pm|qcom,spmi|qcom,qti-pmic|qcom,pmic|qcom,rpmh|qcom,bcm-voter|qcom,tsens).*$', '需重写', 'PMIC/SPMI/regulator/thermal; PM8550/PM8010 on onyx'),
    (r'^(qcom,kryo|qcom,cpufreq|qcom,msm-id|qcom,board-id)$', '可伪装', 'CPU topology/frequency; verify onyx OPP tables'),
    (r'^(qcom,.*|arm,.*|st,.*|novatek,.*|mca,.*|xiaomi-.*)$', '需新写', 'SM8735/onyx vendor node; no generic XNU binding, port or mask per dependency'),
]
COMPILED = [(re.compile(p, re.I), c, n) for p, c, n in RULES]

def parse_compat(dts_text):
    """Return [(node_path, [compat,...], line_no)] plus raw unique count."""
    stack = []
    out = []
    # join multi-line compatible properties
    lines = dts_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        # node open: [label:] name { ; root is '/ {' ; property values use = <...>;
        m = re.match(r'^(?:[A-Za-z0-9_.\-]+:\s*)*(/|[A-Za-z0-9_,.\-@]+)\s*\{', stripped)
        if m and not stripped.startswith('='):
            stack.append(m.group(1))
        elif stripped.startswith('}'):
            if stack: stack.pop()
        if stripped.startswith('compatible'):
            buf = line
            while ';' not in buf and i + 1 < len(lines):
                i += 1; buf += ' ' + lines[i]
            vals = re.findall(r'"([^"]+)"', buf)
            if vals:
                path = '/' + '/'.join(stack[1:]) if len(stack) > 1 else '/'
                out.append((path or '/', vals, i + 1))
        i += 1
    return out

def classify(compats):
    # first compatible string (most specific) decides, then scan all
    for c in compats:
        for rx, cls, note in COMPILED:
            if rx.search(c):
                return cls, note
    return '需新写', 'unclassified vendor node; inspect driver'

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--device', action='store_true', help='pull /sys/firmware/fdt via adb root and decompile with dtc')
    ap.add_argument('--dtb'); ap.add_argument('--dts')
    ap.add_argument('--out', default='-')
    ap.add_argument('--adb', default=os.environ.get('ADB', '/Users/ht/android-tools/platform-tools/adb'))
    a = ap.parse_args()
    dts_path = a.dts
    if a.device:
        os.makedirs('out/hardware-survey', exist_ok=True)
        dtb = 'out/hardware-survey/onyx-device.dtb'
        dts_path = 'out/hardware-survey/onyx-device.dts'
        try:
            raw = subprocess.check_output([a.adb, 'exec-out', "su -c 'cat /sys/firmware/fdt'"])
        except Exception as e:
            sys.exit(f'adb pull /sys/firmware/fdt failed: {e}; need Android A-slot root')
        open(dtb, 'wb').write(raw)
        subprocess.run(['dtc', '-I', 'dtb', '-O', 'dts', '-o', dts_path, dtb], check=True)
        print(f'[ok] {dtb} -> {dts_path} ({len(raw)} bytes)', file=sys.stderr)
    elif a.dtb:
        dts_path = a.dtb + '.dts'
        subprocess.run(['dtc', '-I', 'dtb', '-O', 'dts', '-o', dts_path, a.dtb], check=True)
    if not dts_path or not os.path.exists(dts_path):
        sys.exit('pass --device, --dts, or --dtb')
    rows = parse_compat(open(dts_path, encoding='utf-8', errors='replace').read())
    # dedup node+comp
    seen = set(); final = []
    counts = collections.Counter()
    for path, comps, ln in rows:
        k = (path, tuple(comps))
        if k in seen: continue
        seen.add(k)
        cls, note = classify(comps)
        counts[cls] += 1
        final.append((path, ' | '.join(comps), cls, note, ln))
    lines = ['# onyx DTB compatible classification', '',
             f'source: `{dts_path}`', '',
             '| class | nodes |', '|---|---:|']
    for c in ('可伪装', '需重写', '需新写'):
        lines.append(f'| {c} | {counts[c]} |')
    lines += ['', '| node | compatible | class | note | line |', '|---|---|---|---|---:|']
    for p, c, cls, note, ln in final:
        lines.append(f'| `{p}` | `{c}` | {cls} | {note} | {ln} |')
    text = '\n'.join(lines) + '\n'
    if a.out == '-':
        sys.stdout.write(text)
    else:
        open(a.out, 'w', encoding='utf-8').write(text)
        print(f'[ok] {a.out}: {len(final)} nodes, {dict(counts)}', file=sys.stderr)

if __name__ == '__main__':
    main()
