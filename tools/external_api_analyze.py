#!/usr/bin/env python3
"""Read-only external-API analysis helper for onyx-ios26.

Sends curated evidence (logs / source / docs) to the configured OpenAI-compatible
responses endpoint and stores the returned analysis as a Markdown note.
This tool NEVER edits kernel or project source code.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.request

BASE = "https://api.hzapi.vip/v1"
TOKEN_FILE = os.path.expanduser("~/.workbuddy/onyx-api-token")
DEFAULT_MODEL = "gpt-6.1-sol"
MAX_PER_FILE = 48000
MAX_TOTAL = 220000


def load_token():
    with open(TOKEN_FILE, "r", encoding="utf-8") as f:
        return f.read().strip()


def extract_text(data):
    if isinstance(data, dict) and "output" in data:
        parts = []
        for item in data["output"]:
            if item.get("type") == "message":
                for c in item.get("content", []):
                    if c.get("type") == "output_text":
                        parts.append(c.get("text", ""))
        if parts:
            return "\n".join(parts)
    # Fallback for chat-completions-shaped responses
    for choice in (data.get("choices") or []):
        msg = choice.get("message", {})
        if msg.get("content"):
            return msg["content"]
    return json.dumps(data, ensure_ascii=False)[:3000]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True, help="Question / task for the external analyst")
    ap.add_argument("--material", action="append", default=[], help="Evidence file path (repeatable)")
    ap.add_argument("--material-dir", help="Directory whose *.md/*.c/*.h/*.inc files are included (shallow)")
    ap.add_argument("--out", required=True, help="Output Markdown note path")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--max-tokens", type=int, default=12000)
    ap.add_argument("--reasoning-effort", default="medium", choices=["minimal", "low", "medium", "high"])
    args = ap.parse_args()

    files = list(args.material)
    if args.material_dir:
        for name in sorted(os.listdir(args.material_dir)):
            if name.endswith((".md", ".c", ".h", ".inc", ".txt")):
                files.append(os.path.join(args.material_dir, name))

    blocks = []
    total = 0
    for p in files:
        if total >= MAX_TOTAL:
            break
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            print("SKIP", p, e, file=sys.stderr)
            continue
        room = min(MAX_PER_FILE, MAX_TOTAL - total)
        if len(text) > room:
            text = text[:room] + "\n...[truncated]...\n"
        total += len(text)
        blocks.append("===== FILE: %s =====\n%s" % (p, text))

    instruction = (
        "You are a senior kernel/GPU engineer analyzing a Qualcomm SM8735 (onyx) "
        "Adreno 825 (A8xx Gen8, chip_id 0x44030000) GPU port on XNU xnu-12377.121.6 "
        "(iOS 26.6.2, 16K CPU pages, 4K GPU SMMU). The current driver uses the K90 "
        "gen8/GP route: bsd/dev/adreno8 + AnnibaleGPU + annibalemetal.m.\n"
        "STRICT BOUNDARIES:\n"
        "1. ANALYSIS ONLY. Do not invent hardware facts or claim a fix is verified.\n"
        "2. Every claim must cite a specific file/line or log line from the evidence.\n"
        "3. Distinguish confirmed root cause from plausible hypothesis, and state "
        "what measurement would falsify each hypothesis.\n"
        "4. Give minimal, precise, low-risk code changes (file, function, line, patch "
        "sketch) that preserve the frozen architecture and avoid speculative hardware writes.\n"
        "5. Rank fixes by evidence strength and safety; note any risk to BootUI/Metal.\n"
    )
    user_input = (
        args.prompt
        + "\n\n===== EVIDENCE (READ-ONLY) =====\n"
        + "\n\n".join(blocks)
        + "\n\n===== END EVIDENCE =====\n"
    )
    payload = {
        "model": args.model,
        "instructions": instruction,
        "input": user_input,
        "max_output_tokens": args.max_tokens,
        "reasoning": {"effort": args.reasoning_effort},
        "store": False,
    }
    req = urllib.request.Request(
        BASE + "/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + load_token(),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    print("REQUEST model=%s files=%d chars=%d" % (args.model, len(files), total), flush=True)
    with urllib.request.urlopen(req, timeout=900) as r:
        data = json.loads(r.read().decode("utf-8"))
    text = extract_text(data)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    note = (
        "# 外部 API 分析：%s\n\n"
        "- 时间：%s\n- 模型：`%s`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）\n"
        "- 输入材料：\n%s\n- usage：`%s`\n\n---\n\n%s\n"
        % (
            args.prompt.splitlines()[0][:120],
            now,
            args.model,
            "\n".join("  - `%s`" % p for p in files),
            json.dumps(data.get("usage", {}), ensure_ascii=False),
            text,
        )
    )
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(note)
    print("SAVED", args.out, "chars=", len(text), flush=True)
    print(text[:1200], flush=True)


if __name__ == "__main__":
    main()
