# Made-up rent agreements, read by Patram

**A demonstration, not a test result.** These pages count in no number of the write-up or the results page. The result of Kasauti is in [new_final](../new_final/README.md).

Start `./run.sh` and click "Open our made-up rent agreement". The PDF takes the same way as an upload: you choose the pages, and each page is checked alone. Without a live Patram, the app uses the saved replies in this folder.

## What happened

One run with live Patram 1.5 on December 24, 2026: 6 pages, 42 replies, no error, 35 to 70 seconds a page. The PDFs went through the PDF upload of the app.

| Page | Accepted | To check | What happened |
|---|---|---|---|
| `rent_two_mistakes.pdf`, page 1 | 7 | 7 | Named: the end date is before the start date |
| `rent_two_mistakes.pdf`, page 2 | 3 | 11 | Named: 67,200 in figures, 76,200 in words |
| `rent_correct.pdf`, page 1 | 9 | 5 | No false problem |
| `rent_correct.pdf`, page 2 | 3 | 11 | No false problem, but the right total is not accepted |
| `rent_photo.jpg`: page 1 of the correct PDF, tilted and blurred | 10 | 4 | Patram read "Navgaon Khurd" as "Navaon Khurd". Kasauti did not accept that address, but did not say that it is wrong |
| `rent_agreement.jpg`: an agreement in sentences. The picture is not in this folder | 1 | 23 | All values read rightly, almost nothing accepted |

All 33 accepted values are what the paper says.

## The weak side

- **Text in sentences.** Many right values stay "to check", and clause numbers and "Page 1 of 2" are listed as values.
- **We chose the mistakes.** Kasauti has a check for both kinds.
- We made the pages, so they are easier than many real papers.
- Patram had read `rent_agreement.jpg` before, with other questions.

## How it was made

- A program drew the pages. All names, addresses and numbers are made up. `truth.json` says what the pages print; it was written before any reply.
- A recorder between the app and Patram saved each reply with its question, the hash of the picture, the model revision and the time. Nothing in `replies.jsonl` was written or changed by hand.
- The app here gives the same decision for every value as in the live run (`live_results.json`); `tests/test_rent_demo.py` checks this for the documents in this folder.
- `FILES.json` holds the hash of every file and of the engine. If something is missing or changed, the app starts without these documents and says why in its log.
- A page is found again by its exact pixels. If your computer draws the PDF differently, the app does not offer the documents.
