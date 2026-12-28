# What Patram really returns (December 23, 2026)

34 calls on five made-up pages, some deliberately blurred. Raw answers: `gpu/patram_probe_results.json`. This is a small look, not an accuracy result. Loading took 162 seconds and the run used 0.26 GPU hours.

| Question | Answer |
|---|---|
| Does it return usable JSON? | 3 of 5. The other two repeated the same relation until they hit the 2,500-token limit |
| Are the values right on clear pages? | All values in the three complete replies were right |
| Does it copy text exactly? | **No.** The page says "Sharna". It gave "Sharma" at 400, 300 and 220 px, and in the sharp close-up of that line |
| Can it give boxes? | Not usable. They are round guesses, often on the wrong row |
| Can it point? | **Yes.** 4 of 4 points were on or beside the right text, in thousandths of the page |
| Do close-ups work? | Yes for numbers, 4 of 4, in about 1.3 seconds each |
| Does it say when it is unsure? | On blurred crops it wrote `<illegible_partial>24</illegible_partial>`. On very blurred whole pages it never said null |
| Can it link details (sum, age)? | Poorly. No links on the certificates, one right sum on the mark sheet, endless repeats on the letter |

## Confident inventions on very blurred pages

| Page | Printed | Patram, with no warning |
|---|---|---|
| Certificate, 160 px | 12 May 2015, NI-20418 | 01 May 1995, NI-2018-001 |
| Certificate, 120 px | 12 May 2015, NI-20418 | 20 May 1990, M-2010-001 |
| Marks, 120 px | 21, 24, 27, total 72 | 27, 24, 27, **total 78** |
| Letter, 160 px | 28 and 25 August 2025 | 28 and 23 August 2023 |

A person could not read the 120 px pages reliably either, or the certificate and letter at 160 px. The fault is not that it failed, but that it did not say so.

**The marks row matters most.** The wrong marks add up to the wrong total. Numbers read together in one answer are not independent, so a balanced sum is not proof by itself.

## What the engine must do

1. A sum may confirm values only if each number was also read alone, from its own crop, or matches the typed file.
2. Take positions from ordinary OCR, or from Patram's points. Never use its boxes.
3. Work out the links between details in code. Do not ask Patram for them.
4. Compare names with the outside reader, because Patram repairs spelling.
5. Treat its illegible markers as "unclear", not as text.

# Second short run (December 23, 2026)

45 calls, 0.25 GPU hours. Raw answers: `gpu/patram_probe2_results.json`.

| Question | Answer |
|---|---|
| Are numbers read alone more honest? | **Yes.** On the two very blurred mark sheets, all 8 numbers read alone came back as `<illegible_complete>`. Read as whole pages, the same images gave invented details |
| Are numbers read alone right on a clear page? | 4 of 4, about 1 second each |
| Can it keep a spelling mistake? | Asked for the name: "Sharma" from the greeting line. Asked to **spell it letter by letter**: "S h a r n a", correct. The correctly printed name stayed "S h a r m a" |
| Can it point to several places at once? | The points are good, but they come back in page order, not in the order asked. Ask one at a time, or match by position |
| What is the fastest way to read a page? | Plain lines or plain text: 8 to 32 seconds. JSON: 33 to 62 seconds. No reply was cut off |

More inventions from very blurred whole pages: maximum marks of 30, 30, 30 and 90 instead of 30, 35, 35 and 100 (they add up), and certificate numbers "51-000000" and "123456789" instead of "NI-20418".

**So:** read the page as plain lines, check every important number alone, and spell important names letter by letter. Small samples: these are findings to build on, not accuracy results.

## Which way of asking reads a page best

Five development pages, 88 printed values. A value counts only if it appears in the reply exactly as printed.

| Way of asking | Values found | Total time for five pages |
|---|---|---|
| Plain lines (`label \| value`) | 87 of 88 | 99.7 s |
| Plain text | 86 of 88 | 85.2 s |
| JSON | 81 of 88 | 265.5 s |

All three missed the same value: a name misspelt on purpose. This only checks that the value is somewhere in the reply, not that it has the right label. Five pages are too few for an accuracy claim.

# First real close-ups (December 23, 2026)

349 calls on the 24 development pages and 5 samples. Raw replies: `evaluation/recordings/r2_dev_samples_1.jsonl`.

- **Honest:** no close-up that Patram gave without a warning differed from the print. All 19 spelled names were right, including the planted "Kamlbe".
- **Too careful:** 95 of 189 close-ups were marked unclear, 10 of them without any text. Of the other 85, 83 were right.
- We guessed that strong enlargement caused this. The next test showed that it was not the main reason.

# How to cut close-ups (December 23, 2026)

512 calls, 0.28 GPU hours. Raw replies: `gpu/crop_compare_results.jsonl`. Four ways of cutting, same areas and questions.

| Areas | Old: enlarged to 768 px | **New: at most 2 times, on a plain canvas** | At most 3 times, on a canvas | Bare crop |
|---|---|---|---|---|
| 60 that were unclear before: clear and right | 0 | 4 | 2 | 13 |
| 30 that were clear before: clear and right | 30 | 24 | 25 | 30 |
| 41 unreadable: confident answers | 0 | 0 | 0 | 0 |
| 12 half readable: **confident and wrong** | **3** | **0** | **0** | **3** |

- The first two rows were chosen by the old way's own answers, so its 0 and 30 are fixed.
- The old way read 21 as 20, 72 as 22 and 27 as 20, with no warning. We chose the new way because it made no confident mistake.
- With the new way, Patram often marks readable print as partly unclear. It gave a text with that mark 65 times, and all 65 were right. So such a reading may count, but only if the ordinary text reader also agrees. The next practice round must confirm this.
