# Handoff: PDF extraction test (pdftotext vs Unlimited-OCR-2 vs agent)

This is context from another Claude Code session, for the session that develops the
`secretary` plugin in `~/Developer/Programming/uni_secretary`. Read it, then help me
decide the open question at the end. Nothing in the plugin's pipeline was changed by
the tests; everything they produced is in `experiments/ocr_eval/` (untracked, not committed).

## How this started

I was using the plugin on my semester folder
(`~/Stash/University/Masters/Courses/s1_w2026`, course DS1 = Digital Systems 1).
I wanted to add Baidu's Unlimited-OCR (https://github.com/baidu/Unlimited-OCR) as a
local script, on the idea that it would extract PDFs better than the current extractor
(`scripts/to_text.sh`, which runs `pdftotext -layout` page by page, followed by
`scripts/scan.py`, which builds the view the `secretary:reader` agent reads). I asked
for a comparison of three extractors on the PDFs I consider ambiguous, before
replacing anything:

1. the current extractor (`to_text.sh`, i.e. `pdftotext -layout`),
2. Unlimited-OCR-2, run locally,
3. an agent reading the PDF pages directly and transcribing them.

## Test documents

All in `~/Stash/University/Masters/Courses/s1_w2026/in/`:

| Short name | File | Pages tested | Why it is hard |
|---|---|---|---|
| schedule | `2026-10-08 Digital System 1 - Course Schedule.pdf` | 1-2 (all) | A calendar grid: one row per date, columns Lectures / Lab 0 and 2 / Lab 1 and 3 / Project, with tall boxes spanning many rows. A deadline only means something with its row (the date) and its column (which lab). |
| lab | `Lab 1.2 Docker - Tasks.pdf` | 1-10 (all) | Not hard: a clean text layer. It is the control. |
| lectureA | `Lecture 1 - Computer Networks - Chapter A.pdf` (41 pages) | 12, 15, 17, 18, 30, 39 | Slides whose content is inside raster images (OSI header diagram, Metcalfe's hand drawing, collision panels, Ethernet frame layout, VLAN diagram, sequence chart). |
| lectureB | `Lecture 1 - Computer Networks - Chapter B.pdf` (50 pages) | 3, 13, 23, 31, 33, 48 | Same: ARP diagram with MAC addresses, protocol/layer boxes, IP class diagram, routing table image, DHCP sequence, IPv6 header. |

Every page of all four PDFs has a text layer. The lecture slides were chosen because
they are image-heavy, so they are the worst case for `pdftotext`, not the average slide.

## How the test worked

- I (the assisting model, not haiku) read the page images and wrote 53 questions with
  answer keys: 16 schedule, 10 lab, 13 lecture A, 14 lecture B. They are in
  `questions.json`; each key is a list of regexes that must all match.
- Each extractor produced one text file per document, in the `=== page N ===` format
  that `to_text.sh` writes: `out/pdftotext/`, `out/uocr/`, `out/agent/`.
- Two scores, both printed by `python3 score.py`:
  - **presence**: is the fact in the extracted text of its page at all? Pure regex, no
    model, for the 32 questions whose answer is a literal string.
  - **qa**: a haiku agent got only one extractor's four text files plus the questions
    (without the keys, `out/qa_questions.json`), was told to answer `NOT FOUND` rather
    than use its own knowledge, and wrote `out/<arm>/answers.json`.
- **All agents were haiku**: the four transcription agents (one per document) and the
  three answering agents. Haiku was used because the plugin's `secretary:reader` is haiku.
- Unlimited-OCR-2 setup: Baidu's own code needs an NVIDIA GPU, so on this Mac (M2,
  16 GB) it ran through llama.cpp tag `b11913` with a community patch
  (`RX5950XT/Unlimited-OCR-2-GGUF` on Hugging Face), the 8-bit quantised weights
  (Q8_0, 3.1 GB) plus the vision encoder (0.8 GB), one page per request at 200 dpi.
  Raw output was converted with Baidu's own `process_unlimitedOCR2.py`.
  **This installation has been deleted** (4.1 GB); `uocr.py` documents how it was run
  but will not run again without rebuilding it.

## Results

Answers correct (qa):

| Document | pdftotext | Unlimited-OCR-2 | Agent transcription (haiku) |
|---|---|---|---|
| schedule | 16/16 | 2/16 | 16/16 |
| lab | 10/10 | 10/10 | 10/10 |
| lectureA | 0/13 | 4/13 | 13/13 |
| lectureB | 2/14 | 6/14 | 14/14 |
| **total** | **28/53** | **22/53** | **53/53** |

Facts present in the text (presence, 32 literal facts): pdftotext 7/32,
Unlimited-OCR-2 17/32, agent 32/32.

What each result means:

- **Schedule.** `pdftotext -layout` keeps one line per date with the columns as
  horizontal positions, and haiku answered every deadline correctly from it (its
  answering agent noted it had to work out the column positions to tell the two lab
  columns apart). Unlimited-OCR-2 produced an HTML table with the right columns but
  merged each week's five dates into one cell, so no entry can be tied to a day. The
  agent transcription wrote one Markdown row per date and was fully correct, but its
  prompt told it the column names and to write one row per date.
- **Lecture slides.** `pdftotext` sees none of the text inside images (0/13 and 2/14).
  Unlimited-OCR-2 reads tables that are images (Ethernet frame, routing table, IPv6
  header) but treats diagrams as pictures and emits only a placeholder for them. The
  agent read everything, including Metcalfe's handwriting.
- **Lab sheet.** All equal. The only `pdftotext` flaw: one URL is split across two lines
  (`.../store-` / `ui.git`), which the presence test caught and the answering agent
  repaired by itself.
- **Cost.** Unlimited-OCR-2: 13-25 s per page on the M2, 4.1 GB on disk, a patched
  llama.cpp build. Agent transcription: 25-90 s and roughly 50-60k tokens per document
  (2 to 10 pages each). `pdftotext`: instant and free.

Conclusion reached in that session: Unlimited-OCR-2 is not worth adding. The gap in
the current pipeline is text inside images on slides, and an agent looking at the page
image closes it.

## Limits of the test

- One run per arm, 53 questions, 24 pages. No variance measured.
- The lecture sample is deliberately the hardest slides.
- The transcription prompts gave layout instructions (schedule columns, "transcribe
  every label in the diagrams"). An agent with a generic prompt may do worse.
- The current pipeline was tested as raw `to_text.sh` output. The real reader also looks
  at some image pages (`vision_read` from `scan.py`, capped at 10 per lecture deck and
  20 per other document), so the real pipeline is somewhere between the `pdftotext`
  and the agent column, not at the `pdftotext` column.
- The OCR model was the 8-bit quantised community port, not Baidu's full-precision
  original. The two failures (merged date cells, skipped diagrams) look like model
  behaviour rather than quantisation, but that was not verified.
- One answer key (S13) was loosened after the first scoring, because it rejected the
  correct bare answer "1" from two arms.

## Where everything is

In `~/Developer/Programming/uni_secretary/experiments/ocr_eval/`:

- `questions.json`: the 53 questions and regex keys.
- `score.py`: prints both score tables. Run `python3 score.py`.
- `uocr.py`: the OCR runner (starts `llama-server`, renders pages with `pdftoppm`,
  one request per page). Needs the deleted build and weights under `~/.cache/secretary-ocr`.
- `vendor/process_unlimitedOCR2.py`: Baidu's converter from raw model output to Markdown (MIT).
- `out/` (git-ignored): `pdftotext/`, `uocr/`, `agent/`, each with `schedule.txt`,
  `lab.txt`, `lectureA.txt`, `lectureB.txt` and `answers.json`. `out/uocr/` also has
  `*.raw.txt` (model output with layout boxes) and `*.times.json` (seconds per page).
  `out/qa_questions.json` is the question list without keys.

Plugin files the question touches: `scripts/to_text.sh`, `scripts/scan.py`,
`agents/reader.md`, `reference/pipeline.md` (phase 1, the Convert and scan steps),
`reference/reading.md` (section 2, the scan contract and `vision_read`),
`scripts/batch_inputs.py`, `tests/test_to_text.py`, `tests/test_scan.py`.

## The open question

I am still in the ideation phase of this plugin and have to test it out. My reading of
these results: maybe we should remove the pdf-to-text step in the extractor and just
use agents for that part. Or would it be better to keep it for certain things? I am
not sure.

Things to weigh when answering:

- `pdftotext` was perfect on the two text-layer documents and costs nothing; the agent
  costs tokens and time on every page.
- `scan.py` depends on the converted text: date hits, triggers, headings, the effort
  estimate, `is_lecture_deck`, and the `vision_read` page list all come from it.
  Removing the text step removes those, or they must be rebuilt on agent output.
- Script output is deterministic; an agent transcription can vary between runs and can
  invent text. Only one run was measured.
- A middle option: keep `to_text.sh`, and decide per page whether the agent must look
  at the image (for example pages with large embedded images and little text), instead
  of the fixed caps of 10 and 20 pages.
- For the pipeline's actual job (deadlines and tasks into Todoist), text inside lecture
  diagrams may matter much less than the schedule and lab sheets, where `pdftotext`
  already scored 26/26.
