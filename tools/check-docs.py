#!/usr/bin/env python3
"""Check local links and heading anchors in this repository's Markdown.

Usage:
  check-docs.py               # check every tracked .md
  check-docs.py docs/x.md     # check one file

Checks:
  - relative links / images resolve to an existing path;
  - #anchor targets exist in the destination file (GitHub-style slugs, duplicates
    get -1/-2 suffixes);
  - links starting with http(s):// or mailto: are ignored (external).
Exit code 1 if anything is broken.
"""
import os
import re
import sys

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
CODE_FENCE = re.compile(r"^\s*(```|~~~)")


def slug(text):
    text = text.strip().lower()
    text = re.sub(r"`", "", text)
    text = re.sub(r"[^\w\u4e00-\u9fff\- ]", "", text)
    text = text.replace(" ", "-")
    return text


def headings(path):
    seen, out = {}, set()
    in_code = False
    with open(path, encoding="utf-8") as f:
        for line in f:
            if CODE_FENCE.match(line):
                in_code = not in_code
                continue
            if in_code:
                continue
            m = HEADING.match(line)
            if not m:
                continue
            base = slug(m.group(2))
            n = seen.get(base, 0)
            seen[base] = n + 1
            out.add(base if n == 0 else "%s-%d" % (base, n))
    return out


def md_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules")]
        for fn in filenames:
            if fn.endswith(".md"):
                yield os.path.join(dirpath, fn)


def check(path, root):
    problems = []
    in_code = False
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if CODE_FENCE.match(line):
                in_code = not in_code
                continue
            if in_code:
                continue
            for target in LINK.findall(line):
                if target.startswith(("http://", "https://", "mailto:", "#!")):
                    continue
                file_part, _, anchor = target.partition("#")
                dest = os.path.normpath(os.path.join(os.path.dirname(path), file_part)) \
                    if file_part else path
                if not os.path.exists(dest):
                    problems.append("%s:%d missing %s" % (path, lineno, target))
                    continue
                if anchor and dest.endswith(".md"):
                    if anchor not in headings(dest):
                        problems.append("%s:%d bad anchor %s" % (path, lineno, target))
    return problems


def main(argv):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    targets = argv[1:] or list(md_files(root))
    bad = []
    for t in targets:
        p = t if os.path.isabs(t) else os.path.join(root, t)
        if not os.path.exists(p):
            bad.append("%s: not found" % t)
            continue
        bad.extend(check(p, root))
    if bad:
        print("\n".join(bad))
        print("%d problem(s)" % len(bad))
        return 1
    print("ok: %d file(s)" % len(targets))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))