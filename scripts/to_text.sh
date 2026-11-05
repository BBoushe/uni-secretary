#!/usr/bin/env bash
# Convert one input file to text so the secretary pipeline can read it.
#
# Usage: to_text.sh <input-file> <output-dir>
#
#   .pdf                   pdfinfo + pdftotext, one page at a time
#                          -> <outdir>/<name>.pdf.txt, prints "page=N chars=M" per page
#   .pptx .docx .xlsx      markitdown -> <outdir>/<name>.<ext>.md, prints "chars=M"
#   .txt .md .eml          copied to <outdir>/<basename>, prints "chars=M"
#   .png .jpg .jpeg .heic .webp  prints "vision=required" (the agent reads the image)
#
# The output name keeps the source extension, so x.pdf and x.txt never collide.
# "file=<path>" is printed once the output is complete. Output is written to a
# temp file first and renamed, so a failed conversion leaves no partial file.
# Empty text is not an error. Output never goes into the input file's folder
# or any folder below it.
#
# markitdown needs its extras for Office files: pipx install 'markitdown[docx,pptx,xlsx]'.
#
# Exit codes: 0 ok, 1 conversion failed, 2 usage error, 3 required tool missing.

set -euo pipefail

usage() {
  echo "usage: to_text.sh <input-file> <output-dir>" >&2
  exit 2
}

require_tool() {
  local tool="$1" hint="$2"
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "to_text.sh: '$tool' not found. Install with: $hint" >&2
    exit 3
  fi
}

# Character count of stdin, not bytes. LC_ALL=UTF-8 is a macOS locale that is
# always present, so the count is right even when the caller has no UTF-8 locale.
count_chars() {
  LC_ALL=UTF-8 wc -m | tr -d ' '
}

# Temp file used by the PDF and markitdown paths. Global so the EXIT trap can see it.
tmp_out=""
trap 'if [ -n "$tmp_out" ]; then rm -f -- "$tmp_out"; fi' EXIT

# Physical path of a path that may not exist yet: resolve the deepest existing
# ancestor, then append the rest. Lets us refuse a bad output dir before mkdir.
resolve_path() {
  local p="$1" rest=""
  while [ ! -d "$p" ]; do
    rest="/$(basename -- "$p")$rest"
    p="$(dirname -- "$p")"
  done
  printf '%s%s' "$(cd -- "$p" && pwd -P)" "$rest"
}

[ "$#" -eq 2 ] || usage
input="$1"
outdir="$2"

[ -f "$input" ] || { echo "to_text.sh: not a file: $input" >&2; exit 2; }

base="$(basename -- "$input")"
case "$base" in
  *.*) name="${base%.*}"; ext="$(printf '%s' "${base##*.}" | tr '[:upper:]' '[:lower:]')" ;;
  *)   name="$base"; ext="" ;;
esac

input_dir="$(cd -- "$(dirname -- "$input")" && pwd -P)"
case "$outdir" in
  /*) ;;
  *) outdir="$PWD/$outdir" ;;
esac
case "$(resolve_path "$outdir")/" in
  "$input_dir/"*)
    echo "to_text.sh: output dir must not be the input file's folder or inside it" >&2
    exit 2
    ;;
esac
mkdir -p -- "$outdir"
abs="$input_dir/$base"

convert_pdf() {
  require_tool pdfinfo "brew install poppler"
  require_tool pdftotext "brew install poppler"

  local info pages out page text chars
  if ! info="$(pdfinfo "$abs" 2>&1)"; then
    echo "to_text.sh: pdfinfo failed for $base: $info" >&2
    exit 1
  fi
  pages="$(printf '%s\n' "$info" | awk '/^Pages:/ {print $2}')"
  case "$pages" in
    ''|*[!0-9]*) echo "to_text.sh: could not read the page count of $base" >&2; exit 1 ;;
  esac

  out="$outdir/$base.txt"
  tmp_out="$(mktemp "$outdir/.to_text.XXXXXX")"

  for ((page = 1; page <= pages; page++)); do
    if ! text="$(pdftotext -layout -f "$page" -l "$page" "$abs" -)"; then
      echo "to_text.sh: pdftotext failed on page $page of $base; no output written" >&2
      exit 1
    fi
    # pdftotext ends every page with a form feed; it is not text, so drop it.
    text="${text//$'\f'/}"
    {
      printf '=== page %d ===\n' "$page"
      printf '%s\n' "$text"
    } >> "$tmp_out"
    chars="$(printf '%s' "$text" | count_chars)"
    echo "page=$page chars=$chars"
  done

  mv -f -- "$tmp_out" "$out"
  echo "file=$out"
}

convert_markitdown() {
  require_tool markitdown "pipx install 'markitdown[docx,pptx,xlsx]'"

  local out chars
  out="$outdir/$base.md"
  tmp_out="$(mktemp "$outdir/.to_text.XXXXXX")"
  if ! markitdown "$abs" > "$tmp_out"; then
    echo "to_text.sh: markitdown failed for $base; no output written." >&2
    echo "to_text.sh: .docx, .pptx and .xlsx need the converter extras: pipx inject markitdown 'markitdown[docx,pptx,xlsx]'" >&2
    exit 1
  fi
  mv -f -- "$tmp_out" "$out"
  chars="$(count_chars < "$out")"
  echo "file=$out"
  echo "chars=$chars"
}

copy_text() {
  local out chars
  out="$outdir/$base"
  cp -- "$abs" "$out"
  chars="$(count_chars < "$out")"
  echo "file=$out"
  echo "chars=$chars"
}

case "$ext" in
  pdf)
    convert_pdf
    ;;
  pptx|docx|xlsx)
    convert_markitdown
    ;;
  txt|md|eml)
    copy_text
    ;;
  png|jpg|jpeg|heic|webp)
    echo "vision=required"
    ;;
  *)
    echo "to_text.sh: unsupported file type: '.$ext' ($base)" >&2
    exit 2
    ;;
esac
