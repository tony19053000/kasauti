# How many values did Patram misread, and how many did Kasauti accept?

```
.venv/bin/python evaluation/new_final/audit/count.py
```

**Counted after the verdict. It is not part of the fixed plan (`../PLAN.md`), and it was done partly by hand.** `./results.sh --new-only` works it out again too.

| | Patram alone | Accepted by Kasauti |
|---|---|---|
| All 132 pages | 25 misread of 2,037 values (1.2%; 95% range 0.7% to 1.8%) | 0 of 1,052 |
| 72 printed pages | 10 of 1,052 | 0 of 545 |
| 60 handwritten sheets | 15 of 985 | 0 of 507 |
| Only the 420 numbers really written by hand | 13 of the 418 it gave; 405 read right, 2 left out | 0 of 213 |

(1,052 appears twice by chance: printed values, and all values that Kasauti accepted.)

**None does not mean never.** The page is the unit, because values on one page go wrong together. Kasauti accepted a misread value on 0 of 131 pages. The exact 95% range still allows up to 2.8% of pages (handwritten numbers: 0 of 51 pages, up to 7.0%).

## Without the typed results file

The 60 handwritten sheets and 12 of the 72 printed pages were tested together with a typed results file (`typed/`). Kasauti compares the paper with it. **The "0" above holds only with these files.** The same engine and the same replies without any typed file:

| | Accepted by Kasauti | Misread among them |
|---|---|---|
| All 132 pages | 1,045 | **1** |
| 72 printed pages | 545 | 0 |
| 60 handwritten sheets | 500 | 1 |

- The one is the seat number 8865 on `hand-NB06-3`, read as 8845. Patram read 8845 twice and the ordinary text reader read the same, so Kasauti accepted it. The typed file has no 8845; with it, the value goes to a person. The digit is hard to read for a person too.
- 10 values are no longer accepted without the file, and 3 are accepted only without it: the one above and two that are read rightly (`result.json`, `accepted_only_without`). They are settled by the same rules as all others.
- That is 1 page of 129 with accepted values. The exact 95% range goes up to 4.2% of pages.
- No reply was missing for this count. If one were, the program would say how many.

## Why it was needed

Our scorer matches a value by its label. It also counts rightly read values as wrong: column numbers, unit prices, "100" under "Sum", "Rs" as a heading. So its "surely wrong" numbers, 96 for Patram alone and 2 for Kasauti, say how often a label did not fit, not how often something was misread. They must not be used as a comparison. The scorer also missed one misreading: a handwritten 14 read as 4 (`hand-NB06-4`), because a 4 stands elsewhere on the sheet.

## What counts

- **A misreading** is a value that is not what the page says at that place. A handwritten digit is what the public digit set says it is.
- **Right is what the page says,** also when it has a spelling mistake or a wrong sum on purpose. Patram twice wrote the usual spelling of a name that is misspelt on the page. Both are misreadings.
- **Only a difference in form is right:** spaces, capitals, a colon or stop at the end of a word, or more words around the value ("58 of 80").
- **Not misreadings, counted apart by kind** in `result.json`: a missing or unclear label, a right value that our list lacks, a heading or column number given as a value (119, of which Kasauti accepted 11), and lines such as "SPECIMEN".
- **Every value counts, in the same way for both.** "Patram alone" is every value that Patram gave. Kasauti sees the same values and accepts some. Values that Patram left out or called unreadable are not counted.
- A mistake in a label alone is not counted ("will be hold on" for "will be held on"; the date beside it is right).

## How each value was settled

| How | Values |
|---|---|
| The same text as the value with this label in the truth | 1,480 |
| Patram's whole line stands on the page word for word | 205 |
| Its place in the table of the second handwriting layout, with the values before and after it | 284 |
| By hand, with the page image (`decisions.json`) | 68 |

"By hand" means: by the AI model that helped to build Kasauti, looking at the page images. It knew which method had accepted what. A second, independent check, by another AI and not by a person, found the same 25 misreadings.

## Doubtful decisions

- **9 of the 25 misreadings are hard to read for a person too** (`hard_for_a_person`): for example 8887, whose third digit looks like a 9, or a leaning 1 that looks like a slash. They are counted. Without them it would be 16. With the typed files, Kasauti accepted none of the 25 either way.
- `hand-NB09-2`: Patram gave the column number 2 beside the mark 21. We call it a column number, not a misreading.

## Files

- `misreadings.csv`: every misreading, with the page, what it says, what Patram read, Kasauti's status with and without the typed file, and the reason
- `decisions.json`: every decision by hand with its reason
- `result.json`: all counts
- `count.py`: works out everything again from Patram's saved replies. It stops without a number if a decision is missing, not needed or about another value, or if the result is not the saved one
