# The new final test: the result of Kasauti

```
./results.sh --new-only
```

This works out the result again from Patram's saved replies, in about 20 seconds: how many values Patram misread and how many of those Kasauti (version 2) accepted, then what that costs and where Kasauti is weak. Add `--plan` to `reproduce.py` for the table of the fixed plan, version 1 against version 2. It needs no GPU and no download. It stops and shows no result if a page, the truth, the scorer, a reply or the engine is not the one of the test, or if one page gives another number than the saved one.

| | |
|---|---|
| The rule, the measures and their limits | `PLAN.md`, written before any reply was read. Its paths are explained below |
| What was locked, when and why | `FROZEN.json` |
| Pages and truth | `data/final/` (72 printed pages), `data/handwriting/` (60 sheets with real handwritten digits) |
| Scorer and measures | `scorer/`, `measure.py`, unchanged since before the replies were read |
| Patram's replies | `recordings/`: 132 readings and 1,478 follow-up questions |
| Words of the ordinary text reader | `ocr_recordings/` |
| The result | `result/comparison.txt`, and page by page `v1_pages.json` and `v2_pages.json` |
| **Misread values**, counted after the verdict, not part of the plan, partly by hand | `audit/`: every misreading, every decision and the program that counts |
| Looked at after the verdict, not part of the rule | `result/after_the_verdict.json`: Patram alone by the scorer (see below), only the handwritten numbers, and every accepted value that the scorer does not call right |
| How the pages were made | `make/`, `hand/`, `check_labels.py`, `contact_sheets/` |
| How the test was run on the GPU | `setup_copy.py`, `gpu_run/`. They need the folders of that day, so they are here to be read, not to be started |

## With and without the typed results file

Kasauti accepted **none of Patram's 25 misread values**. That is the result as the test was planned: the 60 handwritten sheets and 12 of the printed mark sheets were checked together with a typed results file. **Without it, Kasauti accepted 1 of the 25** (among 1,045 accepted values): on sheet `hand-NB06-3` the seat number 8865 was read as 8845. Details are in `audit/README.md`.

## What the scorer's own numbers mean

The scorer was fixed before the test and gave the verdict between version 1 and version 2, which it counted alike. It matches a value by its label, so it cannot tell a misreading from a label it does not know.

| Kasauti version 2, accepted values | |
|---|---|
| Worst case ("wrong among accepted, worst case") | 39 of 1,050 (3.7%): every accepted value that the scorer could not call right |
| "Best case" or "surely wrong" | 2 of 1,050: its label seems to belong to a detail that has another value. Both are the heading "Rs", rightly read |

For Patram alone the scorer says 96 of 1,918 "surely wrong". **That is not the number of misreadings, and it is not a fair comparison:** most of them are rightly read. Use `audit/` instead. The scorer counts 1,050 accepted values and 1,918 readings, the audit 1,052 and 2,037, because the scorer leaves out values without a printed label and exact copies that are not in its list.

## Paths in PLAN.md

`PLAN.md` must stay as it was, because its hash list belongs to the test. It was written in an older folder, so some of its paths and links lead nowhere here:

| In PLAN.md | Here |
|---|---|
| `version2/README.md` (the rule) | The rule is quoted in full in `PLAN.md` |
| `version2/work`, "main folder", `DEST/v1`, `DEST/v2` | Version 2 is now the main folder (`kasauti/`). Version 1 is not part of this repository; its saved numbers are in `result/v1_pages.json` |
| `DEST/recordings` | `recordings/` |
| `evaluation/results/` for version 1 | `evaluation/results/version1/` |
| "How to run" | Needs the folders of that day. Use `./results.sh --new-only` |

## Good to know

- Version 1 is not run again. Its saved numbers are used.
- **These pages have been seen now.** If the engine is changed, they are practice for it, and a new result needs new pages.
- No shop receipts are in this test.
- The scorer here and `evaluation/matcher.py` match labels in two languages in slightly different ways. The one here was fixed before the replies were read, so it is kept as it is. The other one is for the older sets.
