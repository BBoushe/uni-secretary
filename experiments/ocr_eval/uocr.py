#!/usr/bin/env python3
"""OCR PDF pages with Unlimited-OCR-2 (local, patched llama.cpp) into the to_text.sh format.

Usage: uocr.py <pdf> <out.txt> [--pages 1,4,7] [--dpi 200]

Writes "=== page N ===" blocks of Markdown (tables stay HTML), and next to it
<out>.raw.txt (model output with layout boxes) and <out>.times.json (seconds per page).
Needs pdftoppm (poppler) and the build + weights under $UOCR_HOME
(default ~/.cache/secretary-ocr, see README.md). Standard library only.

shortcut: one page per request, so no cross-page context; the llama.cpp port is
only measured on single pages. Upgrade when multi-page is verified there.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
from process_unlimitedOCR2 import convert  # noqa: E402

HOME = os.environ.get("UOCR_HOME", os.path.expanduser("~/.cache/secretary-ocr"))
SERVER = os.path.join(HOME, "llama.cpp/build/bin/llama-server")
MODEL = os.path.join(HOME, "models/Unlimited-OCR-2-Q8_0.gguf")
MMPROJ = os.path.join(HOME, "models/mmproj-Unlimited-OCR-2-F16.gguf")
PORT = 18733
URL = f"http://127.0.0.1:{PORT}"


def start_server(log):
    proc = subprocess.Popen(
        [SERVER, "-m", MODEL, "--mmproj", MMPROJ, "--special", "-np", "1", "-c", "32768",
         "--host", "127.0.0.1", "--port", str(PORT)],
        stdout=log, stderr=log)
    for _ in range(180):
        if proc.poll() is not None:
            sys.exit(f"uocr.py: llama-server exited early, see {log.name}")
        try:
            if urllib.request.urlopen(URL + "/health", timeout=2).status == 200:
                return proc
        except OSError:
            time.sleep(1)
    proc.kill()
    sys.exit("uocr.py: llama-server did not become ready in 180 s")


def ocr_page(png, max_tokens):
    with open(png, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    body = {
        # <PAGE> + image + instruction is the training format (see the GGUF model card).
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "<PAGE>"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}},
            {"type": "text", "text": "Multi page parsing."}]}],
        "temperature": 0,
        "max_tokens": max_tokens,  # also the stop for a repetition loop
    }
    req = urllib.request.Request(URL + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as resp:
        out = json.load(resp)
    choice = out["choices"][0]
    text = (choice["message"]["content"] or "").replace("<｜end▁of▁sentence｜>", "")
    return text, choice.get("finish_reason")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("out")
    ap.add_argument("--pages", help="comma-separated page numbers; default all")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--max-tokens", type=int, default=6000)
    args = ap.parse_args()

    for path in (SERVER, MODEL, MMPROJ):
        if not os.path.exists(path):
            sys.exit(f"uocr.py: missing {path}")
    info = subprocess.run(["pdfinfo", args.pdf], capture_output=True, text=True, check=True).stdout
    total = int(next(l.split()[1] for l in info.splitlines() if l.startswith("Pages:")))
    pages = [int(p) for p in args.pages.split(",")] if args.pages else list(range(1, total + 1))
    assert all(1 <= p <= total for p in pages), f"pages must be within 1..{total}"

    times, raw_parts, md_parts = {}, [], []
    with tempfile.TemporaryDirectory() as tmp, open(args.out + ".server.log", "w") as log:
        server = start_server(log)
        try:
            for p in pages:
                stem = os.path.join(tmp, "p")
                subprocess.run(["pdftoppm", "-r", str(args.dpi), "-png", "-singlefile",
                                "-f", str(p), "-l", str(p), args.pdf, stem], check=True)
                t0 = time.time()
                raw, finish = ocr_page(stem + ".png", args.max_tokens)
                times[p] = round(time.time() - t0, 1)
                note = "" if finish == "stop" else f"\n[uocr: page cut off, finish_reason={finish}]"
                raw_parts.append(f"=== page {p} ===\n{raw}{note}\n")
                md_parts.append(f"=== page {p} ===\n{convert(raw).strip()}{note}\n")
                print(f"page={p} seconds={times[p]} chars={len(md_parts[-1])} finish={finish}", flush=True)
        finally:
            server.terminate()
    with open(args.out + ".raw.txt", "w") as f:
        f.write("".join(raw_parts))
    with open(args.out + ".times.json", "w") as f:
        json.dump(times, f)
    with open(args.out, "w") as f:
        f.write("".join(md_parts))
    print(f"file={os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()
