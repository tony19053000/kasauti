# Kasauti: checking what an AI reads before anyone relies on it

**Track 3, Zero silent errors. Team: TEAM STARK**

**Patram's tools check your documents. Kasauti checks Patram.**

## Problem

Document AI can read a rent agreement, a bill or a mark sheet. When it misreads a number, the answer looks as certain as a right one. That is a silent error. BharatGen reports that Patram 1.5 is good at saying when it does not know. Our test looks for the misreadings that still get through.

A wrong number does real harm. In April 2026, a Karnataka student's board result showed 28 marks in English; the answer sheet said 72, and a data entry mistake was blamed [1]. In Gujarat, 9,218 teachers were fined about Rs 1.54 crore for totalling mistakes in board exams [2]. An AI that copies documents without a check can add mistakes of the same kind.

**Our user and process:** a clerk in an Indian school or exam office who copies marks from paper into a results file, where one wrong digit changes a student's result. The same check helps with bills, salary slips and agreements. We have not interviewed a clerk yet.

## A real example

On a test sheet with real handwritten digits, the paper says **19**. Patram 1.5 read **14**, and nothing in its reply shows that it is wrong. Kasauti made Patram read that number again, alone. This time it read 19, and only with 19 does the sum fit: 3 + 5 + 20 + 19 + 18 = 65. Kasauti showed the misreading to the person, with its place on the page.

This is our design: **Patram reads, fixed code checks, and a person decides about the rest.**

## Approach

**A value is accepted only when Patram reads it the same way twice, another check agrees, and no check disagrees.**

1. **First reading.** Patram lists the details on the page.
2. **Second reading.** Patram reads values again, alone, from a close-up. It is never told the first answer.
3. **Another check.** One of these must agree: a complete sum, the same detail elsewhere on the page, a typed file, or an ordinary text reader (OCR) at the same place.
4. **More checks.** Code tests sums, quantity x rate, tax, amounts in words, weekdays, date order, limits and repeated details.
5. **The person.** For a doubtful value, the app shows its place on the page. The person picks a reading or types the value. It is marked "Checked by you", never "Accepted".

| Status | When |
|---|---|
| Accept | The rule above is met |
| Review | Something disagrees, or nothing else confirms the value |
| Abstain | The value is missing or cannot be read |

Fixed code gives the status, not a model. No template is needed for each kind of document. Text inside a document is content, never an instruction.

## How we use Patram 1.5

Patram does all the document reading, and we use more of it than plain page reading:

- **Reading by element:** each detail comes with its label, and each table number with its row and column.
- **Choosing a part of the page:** Patram points to a value when its place is unclear, then reads only that close-up.
- **Spelling letter by letter:** a name with a possible mistake is spelled, so that Patram does not quietly correct it.
- **Saying "not clear":** Patram may answer null. Kasauti then abstains or asks a person.
- **Questions:** Patram answers questions about the pages, and the app says whether the value was checked.

**Working around its limits:** Patram can be wrong without a sign of doubt, so we never ask it how sure it is. We compare two separate readings with evidence from outside the model. Tilted pages are straightened first, and long PDFs are read page by page.

## Evaluation

**Final test: 132 new pages, used once.** The pages, the rules and the engine were fixed before we read any of Patram's replies for them. 72 are printed pages (mark sheets, bills, salary slips, certificates, letters, agreements). 60 are made-up mark sheets with real handwritten digits from the public MNIST set, each with a typed results file to compare with, as 12 of the printed mark sheets also have. 84 pages use layouts we had never worked with, and 60 pages hold 67 planted mistakes.

**Public benchmark:** 80 real shop receipts from CORD v2. We used them while improving the engine, so they are practice, not a fresh test.

## Results

| Final test | Patram alone | Kasauti, among accepted |
|---|---|---|
| **Values misread** | **25 of 2,037 (1.2%)** | **0 of 1,052** |
| ... only numbers written by hand | 13 of 418 (3.1%) | 0 of 213 |
| Labelled values accepted | takes everything | 1,016 of 1,715 (59%) |
| Planted mistakes named | not tested | 22 of 67 |
| Correct pages with a false "problem" | not tested | 9 of 72 |

- **Kasauti accepted none of Patram's 25 misreadings.** Nine of them are hard to read for a person too. Mark sheets were checked together with a typed results file, as in our use case. **Without these files, Kasauti accepted 1 of the 25** (among 1,045 accepted values): a seat number, 8865 read as 8845. "None" does not mean never: a misread value could still be accepted on up to 2.8% of such pages (95%).
- **The price:** Kasauti held back 985 values, and 960 of them were read rightly. A person has to look at them.
- **How we counted:** after the test, partly by hand. A misreading is a value that is not what the page says at that place. All 25, with every decision, are in the repository. Our automatic scorer had counted many right values as wrong, so we do not use it for this comparison.
- **Both parts are needed.** Without the second reading, nothing meets the rule. Without the ordinary text reader, far fewer values are accepted.
- **Receipts (practice):** 120 of 292 labelled values accepted; 6 of 125 accepted values are not the answer in the public list.

Reproduce it with one command, without a GPU or a download: `./results.sh --new-only`

Code: https://github.com/tony19053000/kasauti. Online demo with saved results: https://tony19053000.github.io/kasauti/

## Failures and limits

- **Kasauti checks the reading, not the whole document.** On layouts we knew, it named 16 of 21 planted mistakes; on new layouts only 6 of 46.
- **4 of 16 wrong totals were accepted.** Patram read them as printed, and Kasauti did not notice that the sum was wrong.
- An amount in words is compared only if its label clearly belongs to the figure.
- If Patram makes the same mistake twice and the other check happens to fit, a wrong value is accepted.
- We made the pages ourselves, with damage added by a program. They are not photos from real offices.

## Next steps

Understand unfamiliar tables, so that wrong sums are noticed there too, and accept more of what was read rightly. Then try it with a real office, with permission.

## Sources

[1] Asianet Newsable, April 2026. https://newsable.asianetnews.com/amp/karnataka-news/karnataka-sslc-error-marksheet-shows-28-instead-of-72-student-relieved-after-correction-articleshow-u23pb05
[2] Oneindia, February 2024. https://www.oneindia.com/india/gujarat-teachers-fined-crore-board-exam-evaluation-errors-gen-3745059.html
