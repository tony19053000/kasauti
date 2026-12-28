<p align="center">
  <a href="https://tony19053000.github.io/kasauti/"><img src="docs/images/kasauti.jpg" width="440" alt="Kasauti, rubbed in gold on a black touchstone"></a>
</p>

<h1 align="center">Kasauti</h1>

<p align="center">Patram reads. Kasauti checks. Know which values to trust, before anyone relies on them.</p>

<p align="center">
  <a href="https://tony19053000.github.io/kasauti/">Online demo</a> ·
  <a href="https://drive.google.com/file/d/1Es75WhoGt95kDHOqYmaMVL17-mcsg5su/view?usp=sharing">Video</a> ·
  <a href="https://tony19053000.github.io/kasauti/results.html">Test results</a> ·
  <a href="docs/WRITEUP.pdf">Write-up</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="evaluation/README.md">How we tested</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="Apache 2.0 licence"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-blue.svg" alt="Python 3.12 or newer">
  <img src="https://img.shields.io/badge/model-Patram%201.5-d9a83f.svg" alt="Model: Patram 1.5">
  <img src="https://img.shields.io/badge/hackathon-Track%203-orange.svg" alt="Patram Innovision Hackathon, Track 3">
</p>

---

**Patram's tools check your documents. Kasauti checks Patram.** Patram 1.5 reads a document, fixed code tests every value, and a person decides about anything doubtful. Our entry for the Patram Innovision Hackathon by BharatGen, Track 3 "Zero silent errors". Team: TEAM STARK.

```
✗ MISREAD   Question 4, Marks

  Patram, whole page     14
  Patram, close-up       19      never told its first answer
  The sum with 14        3 + 5 + 20 + 14 + 18 = 60    the page says 65    ✗
  The sum with 19        3 + 5 + 20 + 19 + 18 = 65    the page says 65    ✓

  Not accepted. Shown to a person, with its place on the page.
```

These are Patram's real answers for [a test sheet with real handwritten digits](evaluation/new_final/data/handwriting/images/hand-NA03-1.png). A *kasauti* (कसौटी) is a touchstone, the dark stone used to test gold.

![A rent agreement with impossible dates: Kasauti names the problem and shows both dates on the page](docs/images/result.jpg)

## Contents

- [Why Kasauti](#why-kasauti)
- [How it works](#how-it-works)
- [Results](#results)
- [What Kasauti will not do](#what-kasauti-will-not-do)
- [Quick start](#quick-start)
- [Several documents together](#several-documents-together)
- [How Patram 1.5 is used](#how-patram-15-is-used)
- [Status and limitations](#status-and-limitations)
- [Documentation](#documentation)
- [Project layout](#project-layout)
- [Development](#development)
- [Test data and credits](#test-data-and-credits)
- [About](#about)
- [License](#license)

## Why Kasauti

Document AI can misread a number, and the wrong answer looks **as certain as a right one**. A clerk in a school or exam office who copies marks from paper cannot see which value to doubt, and one wrong digit changes a student's result.

Asking the model how sure it is does not help: it can be wrong without any sign of doubt. Kasauti makes Patram read a value again, alone, and compares both readings with evidence from outside the model. What cannot be confirmed goes to a person, with its place on the page.

## How it works

**A value is accepted only when Patram reads it the same way twice, another check agrees, and no check disagrees.**

| Step | What happens | Who does it |
|---|---|---|
| 1. **Read** | Lists the details on the page, each with its label. | Patram |
| 2. **Find proof** | Shows where each value stands on the page. | OCR tool, or a point given by Patram |
| 3. **Check** | Tests sums, quantity x rate, tax, amounts in words, weekdays, limits, date order, repeated details and the typed file. | Fixed code |
| 4. **Look closer** | Reads single numbers and spells names from close-ups. It is never told the expected answer. | Patram |
| 5. **Decide** | Gives each value a status by fixed rules. | Fixed code |
| 6. **Settle the rest** | Looks at the page, picks a reading or types the value. It is marked "Checked by you", never "Accepted". | **You** |

| Status | Meaning |
|---|---|
| **Accept** | Patram read it the same way twice, another check agrees, and no check disagrees |
| **Review** | Something disagrees, or nothing independent could confirm it |
| **Abstain** | The value is missing or cannot be read |

The other check in the rule is a complete sum, the same detail elsewhere on the page, the typed file or the OCR tool.

## Results

One final test: 132 new pages, used once, after the engine was locked. 72 are printed pages and 60 are mark summaries with real handwritten digits.

| | Patram alone | Kasauti, among accepted |
|---|---|---|
| **Values misread** | **25 of 2,037 (1.2%)** | **0 of 1,052** |
| Only numbers written by hand | 13 of 418 (3.1%) | 0 of 213 |
| Labelled values accepted | takes everything | 1,016 of 1,715 (59%) |
| Planted mistakes named | not tested | 22 of 67 |
| Correct pages with a false "problem" | not tested | 9 of 72 |

- **With a typed file.** The handwritten sheets and 12 printed mark sheets were checked together with a typed results file. Without these files, Kasauti accepted **1 of the 25** misread values.
- **"None" does not mean never.** A misread value could still be accepted on up to 2.8% of such pages (95%).
- **The price.** About 41% of the labelled values go to a person.
- **Public benchmark, as practice.** On 80 real shop receipts (CORD v2), Kasauti accepted 120 of 292 labelled values; 6 of 125 accepted values are not the answer in the public list. We used them while improving the engine, so this is not a fresh test.
- **Counted openly.** We counted the misread values after the test, partly by hand; [every one is listed](evaluation/new_final/audit/README.md). Nine of the 25 are hard to read for a person too.

Reproduce it, without a GPU:

```bash
./results.sh --new-only    # the final test, downloads nothing
./results.sh               # also the older practice sets; downloads the public receipts once (234 MB)
```

Both replay Patram's saved replies through the same engine. If a reply is missing or was made with another prompt, no result is printed for that set. See [evaluation/README.md](evaluation/README.md).

## What Kasauti will not do

- **Let a model decide.** Only fixed code gives a status.
- **Help Patram to the answer.** When Patram reads again, it is never shown its first answer or the expected one.
- **Follow instructions inside a document.** Text on the page is content, never a command.
- **Say which paper is right.** It shows a difference; a person decides.
- **Change your files.** Your decisions go into the downloaded report only.
- **Pass off saved or prepared answers as live ones.** Every result says where its answers come from.

## Quick start

### Try it in the browser

Open <https://tony19053000.github.io/kasauti/> and press **Try a sample**. No install and no account are needed.

The online demo shows Patram's saved real answers and Kasauti's saved results for 12 samples. No Patram runs behind it, so it cannot check your own documents, and it says so.

### Run the app

Requirements: Linux or macOS, and Python 3.12 or newer. No GPU is needed.

```bash
git clone https://github.com/tony19053000/kasauti && cd kasauti
./run.sh                   # then open http://127.0.0.1:8000
```

The first start installs the packages. Choose a PDF or a photo, or press "Try a sample". The pages of a PDF are checked one by one, up to 6 at a time, and not compared with each other. The first page opens while the others are still being checked.

Without a live Patram, any of the 132 pages of the final test can be uploaded too: the PNG files in `evaluation/new_final/data/`. For a handwritten sheet, choose `evaluation/new_final/data/handwriting/typed/all.csv` together with the picture; the page is then compared with this typed file, as in the test. Any other upload is not read, and Kasauti says so.

### Check your own documents

This needs a computer with a GPU (about 24 GB of memory in total). [gpu/serve.py](gpu/serve.py) runs Patram there and explains each step. Then put these lines in a file named `.env` next to `run.sh` and start `./run.sh` again:

```bash
PATRAM_URL=http://127.0.0.1:8001/v1
PATRAM_MODEL=patram
```

If you already run Patram behind an address with the usual chat format, use that address, and add `PATRAM_KEY` if it needs a key.

### Where an answer comes from

| Shown as | Meaning |
|---|---|
| **Recorded** | Patram's real answers, saved earlier. In the app, the checks run now |
| **Live** | Patram answers now. The server keeps its last replies in memory for up to 30 minutes. Nothing is written to disk |
| **Sample mode** | Answers we prepared by hand for development. They are never results |

## Several documents together

![Four papers of one student: the completion date and the course fee do not match](docs/images/compare.jpg)

Give Kasauti 2 to 6 photos that belong to one person, such as a certificate, a mark sheet and a form. It checks each one, then compares the same details across them.

- A difference is always shown, with its place on each document.
- It says when a document may belong to someone else. Documents count as one person's only if a personal number agrees, or the full name and birth date both agree.

The test results above do not cover this part. The rules are in [bundle/](bundle/).

## How Patram 1.5 is used

Patram does all the document reading, and more than plain page reading:

- **By element.** Each detail comes with its label, each table number with its row and column.
- **One part of the page.** Patram points to a value when its place is unclear, then reads only that close-up.
- **Letter by letter.** A name with a possible mistake is spelled, so that it is not quietly corrected.
- **"Not clear" is an answer.** Patram may reply with null. Kasauti then abstains or asks a person.
- **Questions.** Patram answers questions about the pages, and the app says whether the value was checked.

What Patram really returns is written down in [gpu/PROBE_REPORT.md](gpu/PROBE_REPORT.md).

## Status and limitations

Kasauti checks how Patram **reads**. It does not find every mistake in a document. Plainly:

- On page layouts it had never seen, it named only **6 of 46** planted mistakes; on layouts it knew, 16 of 21.
- It accepted **4 of 16** wrong totals: read as printed, but the wrong sum was not noticed.
- If Patram misreads the same number in the same way twice, and the other check still fits, Kasauti can be wrong.
- A detail that appears once, with nothing to compare it with, goes to a person.
- **Accept** means that the value was read correctly. It does not mean that the document is right or genuine.
- We made the test pages ourselves. They are not photos from real offices, and no clerk has tried Kasauti yet.

## Documentation

| Document | What it covers |
|---|---|
| [Write-up](docs/WRITEUP.md) ([PDF](docs/WRITEUP.pdf)) | Problem, approach, results, failures and next steps, on 2 pages |
| [Architecture](docs/ARCHITECTURE.md) | The parts and the rules |
| [API contract](docs/API_CONTRACT.md) | What the server returns |
| [How we tested](evaluation/README.md) | The test sets, the plan and the scoring |
| [The 25 misreadings](evaluation/new_final/audit/README.md) | Each one, with the decision |
| [The rent agreement](evaluation/rent_demo/README.md) | The demonstration, and what went less well |

## Project layout

```
kasauti/           the engine: readers, checks, decisions (fixed code)
bundle/            compares several documents
pdf/               turns PDF pages into pictures
web/               the web app
evaluation/        test sets, Patram's saved replies, scoring, results
public_benchmark/  public receipts (CORD v2)
gpu/               runs Patram on a GPU
tests/             pytest and browser tests
tools/             results page, online demo, write-up
```

## Development

```bash
./results.sh               # once: some tests need the public receipts
tests/parallel.sh          # all tests, 10 to 20 minutes on 4 processors
```

The browser tests also need Node.js 22 or newer and Google Chrome (`google-chrome`); without Node.js they are skipped. Some tests need these fonts on Ubuntu: `fonts-liberation fonts-dejavu fonts-lato fonts-noto-core fonts-texgyre fonts-smc-karumbi fonts-smc-chilanka`.

`tools/make_online_demo.py` writes the online demo from the app's own replies.

## Test data and credits

| What | Source | Licence |
|---|---|---|
| Patram 1.5 7B | [bharatgenai/Patram1.5-7B](https://huggingface.co/bharatgenai/Patram1.5-7B), BharatGen | See the model page. The model is not included here |
| Shop receipts | [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2), NAVER Clova | CC BY 4.0. Images are not included; see [public_benchmark](public_benchmark/README.md) |
| Handwritten digits | [MNIST](https://huggingface.co/datasets/ylecun/mnist) | Listed there as MIT |
| OCR | RapidOCR with PaddleOCR models | Apache-2.0; see [THIRD_PARTY.md](kasauti/THIRD_PARTY.md) |
| PDF pages | pypdfium2 with PDFium | BSD-3-Clause / Apache-2.0; see [THIRD_PARTY.md](pdf/THIRD_PARTY.md) |
| Font of the intro | [Eczar](https://github.com/rosettatype/eczar) | SIL Open Font License 1.1; see [the text](web/fonts/OFL-Eczar.txt) |

All other documents are made up. No real student, medical or identity records are used. The handwriting pages are real digits placed on made-up sheets, not real exam sheets.

## About

Kasauti is built by Aayush Kumar (TEAM STARK) in India for the Patram Innovision Hackathon, December 2026.

## License

Our code is under Apache-2.0. See [`LICENSE`](LICENSE). Patram, the data and the libraries keep their own licences.
