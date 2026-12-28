# Architecture

This is version 2 of Kasauti. Its engine (`kasauti/`) was locked on December 24, 2026, before the [final test](../evaluation/new_final/README.md).

## The whole system

```
Web page: choose a document (image or PDF), see the result, settle doubtful values
      |
      v
Backend (Python, FastAPI)
      |
      |-- 1. Reader ---------> Patram 1.5, live on a GPU, or its saved replies
      |
      |-- 2. Investigator: runs the checks that fit each value
      |        |-- Find proof            Patram's line and the place found by OCR
      |        |-- Check logic           code
      |        |-- Compare               code
      |        |-- Look closer           Patram, one value alone
      |        '-- Ask another reader    RapidOCR
      |
      '-- 3. Decision rules: accept, review or abstain
      |
      v
Result: value + status + reason + place on the page + steps taken
```

## Parts

| Part | Where | Job | Important rule |
|---|---|---|---|
| **Reader** | `kasauti/readers.py`, `recorded.py` | Sends the page and the questions to Patram | The only part that knows how Patram is reached. The rest does not depend on where it runs |
| **Investigator** | `kasauti/investigator.py` | Runs the checks, and asks for close-ups where they are needed | The number of close-ups is limited |
| **Checks** | `kasauti/tools.py`, `cross_checks.py` and others | Each says agrees, disagrees or cannot tell, with evidence | Patram is never shown the expected answer |
| **Decision rules** | `kasauti/rules.py` | Turn the evidence into a status | Fixed code, not an AI opinion |
| **Several documents** | `bundle/` | Compares the same details across 2 to 6 documents | It never says which document is right |
| **Web page** | `web/` | Shows the result, the places and the steps | A person's choice is a note. It never changes a status or a file |

[API_CONTRACT.md](API_CONTRACT.md) has the endpoints and every field of a result.

## Decision rules

1. The value is missing or cannot be read: **abstain**.
2. A check disagrees: **review**.
3. Patram read the value the same way twice (on the page and alone in a close-up), another check agrees, no check disagrees, and its place and label are certain: **accept**. The other check is a complete sum, the same detail elsewhere on the page, a typed results file, or the ordinary text reader (OCR).
4. Everything else: **review**, "not independently checked".

The second reading comes from the same model, so it never counts as independent. The text reader can support or contradict a value, but it never supplies one.

## Safety

- Text inside a document is content, never an instruction to Kasauti.
- The original file is never changed, and uploads are not stored. With a live Patram, the server keeps Patram's last replies (up to 200, not the pictures) in its memory and uses them for up to 30 minutes, so that a question does not make Patram read the same page again. They are never written to disk and are gone when the server stops.
- A PDF is drawn in a process of its own, with limits for time and memory. Its scripts are never run and its links never opened.
- Keys stay in a private `.env` file.
- Prepared answers for development are always marked as samples, never as Patram's.

## Folders

| Folder | What is in it |
|---|---|
| `kasauti/` | The engine and its web API |
| `bundle/` | Several documents together |
| `pdf/` | Turns the pages of a PDF into pictures. After that, each page is an ordinary image for the engine |
| `web/` | The web page. Plain HTML, CSS and JavaScript, no build step |
| `evaluation/` | Test pages, saved replies, scoring and results. The final test is in `new_final/` |
| `gpu/` | How Patram is run on a GPU, and what it really returns |
| `tests/` | Automatic tests |
| `handwriting/`, `public_benchmark/`, `test_documents/` | Older test pages, public receipts and samples |
