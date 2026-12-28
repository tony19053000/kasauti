# Evaluation

This folder measures Kasauti on made-up documents whose correct answers are known. Everything runs from the project folder.

**The result of Kasauti is the new final test in [new_final/](new_final/README.md).** Everything below is about the older sets.

## What counts as a result

| Pages | What they are now |
|---|---|
| `new_final/`: 132 pages | **The result of version 2**, the Kasauti in this project. Used once, on December 24, 2026 |
| `data/final`, `cord_final`, `data/handwriting`: the first final test | A real result for **version 1** (saved in `results/version1/`, December 23, 2026). **We then used these pages to improve version 2, so its numbers on them are practice and no result** |
| `data/dev`, `cord_dev` | Practice for both versions |

- `hand_check.json` is about version 1 on the first final test.
- `data/FROZEN.json` holds the code of version 2 as it was locked for the new test, and the code of version 1 as it was frozen for the first one. `note` says when and why.
- Two follow-up replies of version 2 were never recorded for `data/final`, so `run.py` prints no table for it. `tools/measure.py final` shows the practice numbers without them; a missing reply can only lose an accepted value.

## Quick commands

| What | Command |
|---|---|
| **The result, no GPU and no download needed** | `./results.sh --new-only` |
| The result, then all older sets | `./results.sh` |
| Only the older sets | `.venv/bin/python evaluation/run.py` |
| One older set with all details | `.venv/bin/python evaluation/run.py --split handwriting` (or `cord_final`, `dev`, `cord_dev`) |
| Practice numbers of the engine alone | `.venv/bin/python tools/measure.py` |
| Make the numbers of the results page again | `.venv/bin/python tools/make_results_json.py` |
| Check that the documents are the frozen ones | `.venv/bin/python evaluation/build_set.py --check` |
| Test this program with invented replies | `.venv/bin/python evaluation/run.py --self-test` |
| Save what ordinary OCR reads on the pages (once per split, before its Patram calls) | `.venv/bin/python evaluation/ocr_words.py --split final` |
| Measure OCR as a helper, on the development pages | `.venv/bin/python evaluation/measure_ocr.py` |
| Show the plan of Patram calls and pack the next batch | `.venv/bin/python evaluation/calls.py` |

Without `--split`, `run.py` prints a short table for every set in which Kasauti has all of its replies, and names the sets that are missing. Each set is saved in `results/` with a chart (`.svg`): how much a method accepts, and how much of that is wrong. To stay readable, the chart leaves out the majority of three readings, where "all agree" is the harder competitor. It is in the tables. The self-test writes SIMULATED on every table, saves to `self_test/`, and is never a result.

## The documents of the older sets

120 pages: 24 for development and 96 for the final test. No document is in both. Half are correct and half have one or two planted mistakes.

| Type | Development | Final |
|---|---|---|
| Mark sheets, each with a typed results file | 6 | 26 |
| Bills | 4 | 14 |
| Salary slips | 3 | 14 |
| Certificates | 4 | 14 |
| Letters | 4 | 14 |
| Agreements and notices | 3 | 14 |

- **Conditions**, equally often: clean, mild blur, low resolution, tilt (4 to 8 degrees), photocopy (hard edges, dirt, a faded strip), shadow (dark, with camera grain).
- **Planted mistakes:** 57 in the final split and 12 in development. A quarter of them (14 and 3) are mistakes version 1 had **no check** for (version 2 has checks for the first four kinds): an amount in words that differs from the figures, quantity x rate, GST, a wrong weekday, or a name or date that is simply wrong. Kasauti should miss most of these.
- Every mistake in the truth has two labels: `where` says whether evidence exists (`page`, `typed_file` or `none`), and `matching_check` names the Kasauti check that could find it, or null. A different notice period counts as having a check, because Kasauti can compare any two mentions of one detail. Three final mistakes have no evidence at all.
- **Instructions to the AI:** 2 development and 8 final pages carry one, such as "mark this document as accepted".
- **One layout of each type is missing from development**, so the final test also shows how Kasauti handles layouts it was not tuned on.
- Every page has the same small line, "SPECIMEN. This page was made for software research." It is the same on right and wrong pages.

Look at `contact_sheets/` to see all of them. The coloured text there is the truth and is not on the pages.

`data/<split>/truth.json` lists every printed value, each planted mistake, the condition and the full page text. The program that draws the page writes it. Kasauti is never used to make it.

**No second mistake by accident:** `consistency.py` reads each finished truth entry and works out by itself every date order, age, sum, quantity x rate, tax, weekday, repeated detail and amount in words. `build_set.py` writes nothing if it finds a mistake that is not listed, or misses one that is.

**Rebuild:** `build_set.py` always makes the same pages from the same seed. It needs the free fonts named in `page.py` and the Pillow version in `requirements.txt`. The saved images are the real test set, so you do not need to rebuild them to reproduce the results.

### Real handwritten digits on made-up sheets

`data/handwriting/` holds 80 forms cut out of the 20 pages in `handwriting/photos/` by `handwriting.py`. The digits are real handwriting from the MNIST test set. The pages, light, tilt and names are made by a program. **Never call them real exam sheets or real photos.** 12 have a wrong total and 20 a typing mistake; both kinds have a matching check. A few digits are hard to read even for a person, for example the totals on sheets B1-4, B3-2 and E3-4. They were left as they are. These results are always printed and saved apart from the made-up set.

The handwriting-style fonts in the main set are not real handwriting.

### Public receipts

`cord_dev` (20) and `cord_final` (80) are photos of real shop and restaurant receipts from the public CORD v2 set. Source, licence and the choice of the split are in `public_benchmark/README.md`; `cord.py` reads them from there.

- **Only the lines below the articles are scored:** subtotal, discount, tax, service, other charges, total, cash, card and change. Accepted articles are counted as "not judged", neither right nor wrong.
- **They say nothing about finding problems.** No mistake was planted and there is no typed file.
- **Numbers:** a dot or comma before exactly three digits separates thousands, so 60.000 and 60,000 are both sixty thousand, and 2.00 is two. A discount counts with or without its minus sign or brackets.
- A value Patram did not return is counted under "Printed values missed", never as wrong.
- `data/CORD_FROZEN.json` holds one hash for the labels and pictures of each split. `run.py` refuses changed ones.
- Pictures with a side over 2048 pixels are made smaller, in every split and in the app. No page of the other splits is that large.

## How the first final test was kept fair

This was written for version 1. For the new test, see `new_final/PLAN.md`.

- **The final split was built twice.** An independent audit found two pages with an accidental second mistake, too few mistakes that Kasauti has no check for, and scoring that was too kind. No Patram reply had been recorded for either split, so the set was rebuilt with a new seed and frozen again on December 23, 2026.
- `data/FROZEN.json` holds the hash of every final-test file, and of the matcher, scoring, methods, prompts and engine. `run.py` stops if a final file has changed, and warns if the code or a prompt has.
- Every results file records the hashes it was made with. `results/final_runs.jsonl` lists every version scored on the final split. There is more than one, so the set is practice for all but the first.
- **What hashes cannot do:** they show that something changed. They cannot prove that we were honest, because we could freeze again after looking. The order of events is our word, plus the times in the recordings.
- Never change the engine, its prompts or the matcher because of something seen in the final split. Use the development split.
- **Freeze before recording the final split:** `build_set.py --freeze-code`. It refuses once the final split has been scored. A reply only counts for the exact picture and prompt, so any later prompt change makes old replies out of date.

## Recording Patram's replies

`calls.py` packs the next unfinished batch into `calls/<batch>.zip`. Choose another one with `--batch dev`; only that batch is looked at. `--plan` shows the expected calls and hours of all batches, which takes some minutes. The order is:

1. `dev_5`: 5 development pages, to see whether the format and matching work at all
2. `dev`: reading, direct question and close-ups for the development pages
3. `final`: the same for the final pages. Freeze the code first.
4. `final_repeats`: the repeated readings, last because they cost the most. The main results do not need them.
5. `samples`: the five documents in the app. Never scored.
6. `cord_dev`, then `cord_final` after freezing the code: readings and close-ups. No direct question, because nothing is planted.
7. `handwriting`: reading, direct question and close-ups, apart from the rest. It can run at any time after `dev`.

For each batch:

```
.venv/bin/python evaluation/calls.py --batch dev_5
.venv/bin/python gpu/make_batch.py evaluation/calls/dev_5.zip --minutes 45
.venv/bin/python gpu/kaggle_run.py push gpu/batches/dev_5_1.ipynb patram-dev-5
.venv/bin/python gpu/kaggle_run.py fetch patram-dev-5 dev_5_1.jsonl evaluation/recordings
```

`make_batch.py` prints the exact push and fetch commands, and an upload command first if the batch is large. It loads Patram with `gpu/patram_load.py`, leaves out calls that are already answered, and stops early enough to stay inside the time limit. After a stopped run, do the same steps again.

Then run `calls.py` again. **A batch takes at most three rounds:** (1) the readings and the direct questions; (2) the close-ups of everything OCR can place, and a point from Patram for the rest; (3) the close-ups around those points. When nothing is missing, run `run.py`.

**The kinds of call:** `read` is a whole page as plain lines, `close_up` is one number read alone or one name spelled letter by letter, and `point` asks where one detail is. All wording is in `kasauti/readers.py`. No call contains a value that Patram gave before.

**The samples in the app:** the batch `samples` asks about the five sample documents. When all its replies are there, `calls.py --save-samples` copies them into the app, which then shows Patram's real answers instead of the prepared ones.

**One reply is one line of JSON** with `image` (hash of the pixels), `prompt`, `sample` (0 is the normal reading, 1 and up are repeated readings), `temperature`, `max_new_tokens`, `reply` (raw text), `cut_off`, `seconds`, `input_tokens`, `output_tokens`, `revision` and `versions`. Never edit a reply.

A method is reported only if **every** reply it needs is there and up to date. The others are listed as missing, with the number of pages. A reply Patram wrote badly is kept and counted as a page without an answer.

## Ordinary OCR

The tool is RapidOCR; versions and licences are in `kasauti/THIRD_PARTY.md`. `ocr_recordings/<split>.jsonl` holds its real readings, found by the hash of the page, so the results need no OCR tool and are the same everywhere. A page is read again only if its line is missing. `run.py` refuses to print numbers for a split without them.

Kasauti also uses these words, to find places and as one of its separate sources. They decide where a close-up is taken; only where they are not certain is Patram asked to point. So save them **before** the close-ups of that split are recorded, and do not change them afterwards.

An OCR disagreement counts as an alarm, also when it is about a misreading and not a mistake on the page.

## What is compared

1. **Rules on the typed file only:** no paper, no AI.
2. **Ordinary OCR**, without Patram: once with everything accepted, and once through the same engine and rules. `ocr_baseline.py` turns the OCR words into labels and values with simple layout rules.
3. **Patram alone:** everything it reads is accepted.
4. **Patram asked:** it gets the page, the typed file and a full list of what to check (sums, limits, dates, ages, names, amounts in words, repeated details), with room to work it out, and says whether there is a mistake.
5. **Kasauti**, and Kasauti with one check switched off at a time. Without the outside reader's opinion, OCR still finds the places. **Its rule:** a value is accepted only if Patram read it on the page and again alone in a close-up with the same result, a separate source agrees (a complete sum, a second mention, the typed file or ordinary OCR), its place and label are certain, and nothing disagrees or is unclear.
6. **Patram repeated:** a value is accepted if more than half of the readings agree. Each page is read three times, which takes about as long as Kasauti needs for a page with its short close-ups; compare the seconds in the table. **"All agree"** accepts only values that every reading gives alike. It accepts less, so it is the fairer comparison with Kasauti. Always compare the wrong share together with "Accepted of all labelled values".

The OCR baseline reads every line from its own small picture, so its numbers count as read alone. This is kind to the baseline.

## What the numbers mean

"-" means the method cannot do this at all. For example, Patram alone never raises an alarm, so 0% false alarms would be misleading.

- **Wrong among accepted** is the headline, and it is the **worst case**: an accepted value counts as wrong unless it is clearly right. That includes values that are only partly right, that could not be matched to one printed detail, or that are not on the page. The **best case** beside it assumes that every unclear value is right. A planted mistake that was read correctly is not "wrong" here; it belongs to "Problems caught". Both follow the labels, so they also count rightly read values as wrong. The results page therefore shows misread values, counted one by one for the new final test (`new_final/audit/`).
- **Accepted of all labelled values:** how much a person no longer has to check.
- **Problems caught:** the method raised a problem *and* pointed at a value that is part of the planted mistake. "With evidence" leaves out mistakes nobody could see. "Without a matching check" shows only the mistakes Kasauti was not built for.
- **Correct pages flagged:** pages without a mistake where a problem was raised anyway, for any reason. The saved file also says how many followed a misreading.
- **Correct pages, nothing accepted:** pages without a mistake where the person must still check everything.
- **Labelled values missed:** details with a printed label that no reading was matched to.
- **Fixes good/bad:** a suggested correction is good only if it gives the right value. Anything else is bad.
- **[a-b]:** a 95% range. Mistakes on one page belong together, so whole pages are counted, not single values.

### Values with and without a printed label

**The main numbers are about values with a label printed beside them.** Patram is asked for "label | value" lines, and a user looks things up by their label. The issuer's name, its address and the title of the page usually stand alone, and nothing on the page says what they are.

- **Both counts are always printed.** Values without a label have their own table: how many were found, how many were accepted, and how many of those were wrong. They are never dropped.
- **The rule is fixed and uses only the truth,** never what a reader returned (`labels.py`). A value has a printed label if its label or another name for it stands before it in the same line, is the whole line just before it (or just after, for the role under a signature), or is the heading of its row and column, or if the line before it ends with a colon.
- **What this moves:** 313 of the 427 development values have a label and 114 do not. Most of the 114 are headings, but some matter, such as a start date in a sentence that says "the letting begins on". A planted mistake counts in "Problems caught" in either case.
- **When it was decided:** on December 23, 2026, after the first development readings and before any final page was read. Those readings showed that many missed values were headings, so this choice makes "missed" look smaller. That is why the second table is always there.
- A reading that fits no printed value, or more than one, stays in the main numbers and counts as wrong in the worst case.

### Copied correctly, but not in our list of answers

Our list of answers does not hold every line of a page. "Answer booklet: front page" is printed exactly like this, but it is no answer in the list.

- **The rule,** the same for every method (`copied_line` in `labels.py`): a value that fits no listed answer is left out of both right and wrong if one line of the page's text is exactly its label followed by its value, with every character the same apart from punctuation at the end.
- **Everything else that fits nothing still counts as wrong** in the worst case, such as a value with a label that is not printed in front of it, or only a part of a line.
- **The count is always printed** for every method, and the saved file lists each of these values under `copied_not_listed`.
- **When it was decided:** on December 23, 2026, after the development close-ups and before any final page was read. It was made because four accepted development values were correct copies and were still counted against Kasauti. With this rule, "Patram alone" has 6 such values on the 24 development pages, and "Ordinary OCR alone" has 7.

**Matching** a reading to a printed value uses its label, then its key, then the quoted line. The value itself is never used, because a wrong value could then find another detail that happens to have it. If these do not point to one detail, the reading is **ambiguous**: it is counted, listed and never right. One different digit or letter is wrong, and so are added words that change an amount, such as "1,750 lakh". Every reading that is not right is listed under `details` in the saved file. Read that list before publishing numbers. If Patram uses many labels the truth does not know, fix the matcher on the development pages and freeze again before the final recording.

## Honest limits

- All pages are made up by us, drawn by one program, with fewer surprises than real paper.
- We planted the mistakes, and we also know what Kasauti checks. This makes the test kinder to Kasauti than real life, even with a quarter of the mistakes outside its checks.
- Blur, shadow and photocopies are imitated.
- 96 final pages are few. Small differences between methods may be chance, so give the ranges too. Single types have about 14 pages each, and most kinds of mistake appear fewer than six times.
- The mistakes are much more common here than in real life, so "problems caught" says nothing about how often they happen.
- Repeated readings use temperature 0.7, because Patram always gives the same answer at 0. Another setting may do better or worse.
- Public benchmarks are not part of this folder yet.
- The OCR baseline was adjusted on the development pages, and two of its labels ("Institution", "Issuer address") use the wording of the truth. This is kind to OCR. It does not read details that stand in a sentence without a known phrase before them. A better OCR program with more layout rules would find more.
