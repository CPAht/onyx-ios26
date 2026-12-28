#!/usr/bin/env python3
"""Evaluate an onyx iOS 26 USBCDC capture against the documented GPU/BootUI criteria.

Usage: check_capture.py out/logs/diag20-r54-capture-a.log [more.log ...]

Counts are literal substring/regex matches on the raw log, matching the tables in
docs/progress/2026-12-28-diag17-ondevice-verification.md and
docs/progress/2026-12-28-diag19-diag20-metal-unblocked.md.
"""
import os
import re
import sys

CHECKS = [
    ('IoKitError', r'IoKitError'),
    ('Failed to allocate (total)', r'Failed to allocate'),
    ('Failed to allocate MTLTexture', r'Failed to allocate MTLTexture'),
    ('Failed to allocate 1216x2624', r'Failed to allocate 1216x2624'),
    ('compute bindless pool', r'compute bindless pool'),
    ('A8-SNAP wait_timeout', r'\[A8-SNAP\]'),
    ('GPU has stopped', r'the GPU has stopped'),
    ('BO_ALLOC not-ready', r'BO_ALLOC not-ready'),
    ('diag19 BO_FAIL', r'\[diag19\] BO_FAIL'),
    ('diag19 GPU REPORT', r'\[diag19\] GPU REPORT'),
    ('diag19 RECOVER ABORT', r'\[diag19\] GPU RECOVER ABORT'),
    ('diag19 SUBMIT FENCE0', r'\[diag19\] SUBMIT FENCE0'),
    ('diag21 BO_FAIL', r'\[diag21\]: BO_FAIL'),
    ('diag21 GPU_REPORT', r'\[diag21\]: GPU_REPORT'),
    ('diag21 RECOVER_ABORT', r'\[diag21\]: RECOVER_ABORT'),
    ('diag21 release-mapping fail', r'\[diag21\]: release-mapping fail'),
    ('diag21 submit fence0', r'\[diag21\]: submit fence0'),
    ('diag21 SMMU snapshot', r'\[diag21\]: BO_FAIL smmu'),
    ('diag21 context_fail', r'\[diag21\]: context_fail'),
    ('diag21 context_slot_fail', r'\[diag21\]: context_slot_fail'),
    ('diag21 context_health fail', r'\[diag21\]: context_health fail'),
    ('diag21 hwsched_start fail', r'\[diag21\]: hwsched_start'),
    ('diag21 gpu_fail', r'\[diag21\]: gpu_fail'),
    ('diag21 hfi_failed', r'\[diag21\]: hfi_failed'),
    ('diag21 bo_stop', r'\[diag21\]: bo_stop'),
    ('diag21 fault describe', r'\[diag21\]: fault '),
    ('diag21 submit history', r'\[diag21\]: submit ctx'),
    ('diag21 context inflight', r'\[diag21\]: context inflight'),
    ('diag25 pte now', r'\[diag21\]: fault 0x[0-9a-f]+: page pte now'),
    ('diag18 A825 TRUTH', r'diag18 A825 TRUTH'),
    ('DRAW-SKIP', r'DRAW-SKIP'),
    ('SMMU fault', r'SMMU fault'),
    ('wrc=0', r'wrc=0'),
    ('TouchEvents', r'\[TouchEvents\]'),
    ('tl: split', r'tl: split'),
    ('Sustaining boot overlay (hold tick)', r'Sustaining the boot overlay'),
    ('Overlay remove requested', r'removeOverlayWithAnimationSettings'),
    ('Overlay didFinishFirstBoot', r'Dismissing overlay: didFinishFirstBoot'),
    ('Overlay shell launched', r'Dismissing overlay: shell launched'),
]

ZERO_TARGETS = [
    'IoKitError', 'Failed to allocate (total)', 'Failed to allocate MTLTexture',
    'Failed to allocate 1216x2624', 'compute bindless pool', 'A8-SNAP wait_timeout',
    'GPU has stopped', 'BO_ALLOC not-ready', 'diag19 BO_FAIL', 'diag19 GPU REPORT',
    'diag19 RECOVER ABORT', 'diag19 SUBMIT FENCE0', 'diag21 BO_FAIL', 'diag21 GPU_REPORT', 'diag21 RECOVER_ABORT',
    'diag21 release-mapping fail', 'diag21 submit fence0', 'diag21 SMMU snapshot',
    'diag21 context_fail', 'diag21 context_slot_fail', 'diag21 context_health fail',
    'diag21 hwsched_start fail', 'diag21 gpu_fail', 'diag21 hfi_failed', 'diag21 bo_stop',
    'diag21 fault describe', 'diag21 submit history', 'diag21 context inflight',
    'diag25 pte now',
    'DRAW-SKIP', 'SMMU fault',
]

NONZERO_TARGETS = [
    'wrc=0', 'Overlay remove requested', 'Overlay didFinishFirstBoot',
    'Overlay shell launched', 'diag18 A825 TRUTH',
]

TRUTH = ('va_start=0x100000000 va_size=0x300000000 gmem_base=0x4000000 '
         'gmem_bytes=0x260000 uche_trap_base=0x1fffffffff000 highest_bank_bit=16 '
         'ubwc_mode=5 ubwc_swizzle=6 macrotile_mode=1')


def evaluate(path):
    data = open(path, 'rb').read().decode('ascii', 'replace')
    counts = {name: len(re.findall(pat, data)) for name, pat in CHECKS}
    failed = [k for k in ZERO_TARGETS if counts[k] != 0]
    failed += [k for k in NONZERO_TARGETS if counts[k] == 0]
    truth_ok = TRUTH in data
    if not truth_ok:
        failed.append('A825 TRUTH exact match')
    verdict = 'PASS' if not failed else 'FAIL'

    print(f'=== {os.path.basename(path)} ({len(data)} bytes): {verdict}')
    for name, _ in CHECKS:
        tag = ''
        if name in ZERO_TARGETS and counts[name] != 0:
            tag = '  <-- unexpected'
        elif name in NONZERO_TARGETS and counts[name] == 0:
            tag = '  <-- missing'
        print(f'  {name:38s} {counts[name]:6d}{tag}')
    if failed:
        print('  failed criteria:', ', '.join(failed))
    return 0 if verdict == 'PASS' else 1


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    rc = 0
    for p in sys.argv[1:]:
        rc |= evaluate(p)
    return rc


if __name__ == '__main__':
    sys.exit(main())
