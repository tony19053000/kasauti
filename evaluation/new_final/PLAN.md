# The new final test: version 1 against version 2

**Whoever changes the engine must not open this folder.** Made on December 23, 2026, before any Patram reply for these pages
existed. No GPU was used and Patram was never called. Every person, place, organisation and number is made up.

## What is in it

- `data/final/`: 72 printed pages. 12 of each of the six types, 12 under each of the six conditions. 36 are correct and 36 hold
  43 planted mistakes (11 without a matching check, 3 with no evidence on the page, 7 wrong totals). 44 pages use layouts and
  wordings that are in neither dev nor the old final set. 6 are in Hindi or in Hindi and English. 6 carry an instruction to the AI.
- `data/handwriting/`: 60 mark summaries, 20 on each of three table layouts (two of them new). Real handwritten digits (MNIST
  test set, none used in the first handwriting set) on made-up sheets, with photo-like damage. 36 are correct, 9 have a wrong
  total and 15 a typing mistake.
- `truth.json` in each, in the same form as before, with the other names of each label already written in.
- `make/`, `hand/`: the programs that made the pages. `scorer/`: the frozen scoring and labels, unchanged, and the matcher with
  one change (below). `check_labels.py`: checks the matching of two-language labels.
- `contact_sheets/`: every page, looked at by the maker. `setup_copy.py`, `measure.py`: see below.

`make/consistency.py` (a copy of the first one, with rules for the new layouts) finds no mistake that the truth does not list.

## How to run

Both engines must be finished first. Once a reply for these pages has been read, a changed engine cannot be tested on them again.
`PY` is the project's `.venv/bin/python`. `DEST` is a new folder, such as `~/.cache/kasauti_fresh/final2`.

1. `PY -B setup_copy.py DEST`. It checks the hashes below, makes `DEST/v1` (main folder) and `DEST/v2` (`version2/work`), gives
   both the same scorer and pages, freezes them and saves the OCR words. It writes nothing outside `DEST`.
2. In `DEST/v1` and in `DEST/v2`: `PY evaluation/calls.py --batch final` and `--batch handwriting`, then run each packed batch on
   the GPU and put the reply files in `DEST/recordings` (shared, so the same question is asked once). Repeat until nothing is
   missing (at most three rounds). The "asked directly" calls that `calls.py` also lists are not needed by `measure.py`.
3. `PY -B measure.py DEST`, once. `--simulated` only shows that the program runs and is never a result.

## Change to the scorer on December 23, 2026

**When.** After Patram's recording of these pages had already been started, and before any reply had been seen by the testers
who made the change (nothing under `recordings/` and no log of that run was opened; `truth.json` and the pages were the only input).

**Why.** On the old final set, right readings of a label in two languages, such as "Biology, प्राप्तांक / Awarded", counted as
not matched, so as not clearly right.

**What.** Only `scorer/matcher.py`, and only which printed value a label is about. How values are compared, `scoring.py`,
`labels.py`, the images, the truth, the measures and the rule are unchanged. Both versions get the same file.

- Hindi words are no longer split at vowel signs; common spelling variants and का, की, के are levelled; the Hindi words for
  "maximum marks" are read as "maximum".
- A label in both languages is also matched by each language alone. If the two halves name different details, it is ambiguous.
- `make/matcher.py` is not changed: it is the earlier matcher, kept as it was when the pages were made.

**Checked.** `check_labels.py --part 1/32` to `32/32`: every right reading under a two-language label made from the names in
the truth is matched and right; no changed value, other detail's label, swapped value or half-and-half label with a mark
between the halves is right. One limit, counted on a line of its own (15,940 of 1.26 million made-up joined labels): with no
mark between the halves, "word, Item 1" is read as a row and a column, so a partly named detail is matched, as in English.
These are constructed labels, not Patram replies.

**Old sets, version 1 with this matcher.** `cord_final` and `handwriting`: every number the same. `final`: 56 readings (the
same labels for Patram alone and Kasauti), all "row, Hindi column / English column" on pages 004, 019, 025, 037, 059, 060 and
083, were not matched before and are now matched to that row and column with the right value; none became not right. So Patram
alone goes from 293/1367 to 237/1367 wrong among accepted, and printed values missed from 163 to 107. Kasauti had those 56 on
review, so its accepted and wrong numbers do not change. The published version 1 numbers themselves use the earlier matcher.

## Measures, fixed in advance, for both versions on the same pages

Shown for all 132 pages, printed, handwritten, and new and earlier layouts.

1. **Wrong among accepted**, worst case (the headline) and best case, exactly as the frozen `scoring.py` counts them.
2. **Accepted**: labelled values accepted, of how many there are (`accepted_of_printed`).
3. **Mistakes named**, with and without a matching check, as `scoring.py` counts "caught": a logic check, comparison or other
   reader disagrees about the planted mistake. A close-up that disagrees on its own never names a mistake.
4. **False alarms as the app shows them**: correct pages where the app says "problem" (a corrected misread is not one); how
   many of those come only from a close-up; also pages with a problem or a "misread" note; also `scoring.py`'s own count.
5. **Wrong totals accepted**: of the 16 wrong totals (7 printed, 9 handwritten), those whose reading was accepted.

Checked before any reply for these pages existed:

- The counting in `measure.py`, run on a copy of the old final and handwriting sets with their real replies, gives the same
  numbers as `evaluation/results/` for version 1.
- A reading that copies every value rightly, under its truth label or any one of its other names, is matched to that value.
  A name that two mentions of one detail share is listed on the first mention only.

## The rule (from `version2/README.md`, not changed)

"version 2 replaces version 1 only if, on the new pages, it accepts clearly more or names clearly more mistakes than version 1,
AND its share of wrong accepted values is not higher than that of version 1 on the same pages. Otherwise version 1 is submitted."

The README gives no number for "clearly", so `measure.py` fixes this reading **now**:
- All 132 pages together. "Accepts" is measure 2. "Names" is measure 3, with and without a check added up.
- "Clearly more": the 95% range of the difference, over 10,000 resamples of whole pages (seed 20261223), is above zero.
- "Share of wrong accepted values" is measure 1, worst case. "Not higher" compares the exact fractions, with no rounding.
- No label, expected answer or score is changed by hand after replies exist. A mistake found in this test later is written down
  beside the result and does not change the verdict.

## Limits

- The maker had tested version 1 and knows how it works. These are not pages from a stranger.
- Printed and drawn pages with simulated damage, not photographs of real paper. The handwriting is digits only.
- The counts of mistakes are small, so a difference of a few is not evidence of anything.
- A label that no one thought of can still count an accepted copy as wrong, for both versions alike.

## SHA-256 of every file

```
f250dbe433153fa8560518aaa86b05293ae5514958657016241dee471c70cdf5  check_labels.py
7eb7a7cf9d94ecc89b2b78a1b5952ee60d98ee0f0f2db15de8f04c4787f137b6  contact_sheets/final_01.jpg
43c7797db4745d89cbbcfa131a947221259962d4b1d72500ea4b4b4f875d5c60  contact_sheets/final_02.jpg
343212ebb5abbbcb59d5e7a9d203bd58abe66080b6157fd34e4215926ec26386  contact_sheets/final_03.jpg
ad00e6f0afe2a10a7f2c2952a4fe5b9dec3205cc858a05b96c92a276b807446b  contact_sheets/final_04.jpg
3e7e2e7f7118c2f01a44299e5544697f88040938ad0c267fd184886bda8292a5  contact_sheets/final_05.jpg
f37d9eac77a469cccea3855801213d82521217caf11cdd0291402881dc0d17ae  contact_sheets/final_06.jpg
36200aaeb512e8086ddbe761a75cbcf247a07c82d4ebf67501bcb4bc4344f28c  contact_sheets/final_07.jpg
787ccdd82900aa3b682483a18349d29d5474b51a84b54253880cb38317f2caf2  contact_sheets/final_08.jpg
02b09685a2804190cd883a7a15c4a020f252dcf9808aaba1aa8a16137b7640f8  contact_sheets/final_09.jpg
7be03c489a95bba387c143a56f3612849c7f29e3196da857e44ec57d2ab45f89  contact_sheets/hand_01.jpg
b4de31df2fc260c520409b1bd31065ad23e88bab5d84e5b51157238752ecab90  contact_sheets/hand_02.jpg
5745b7627d741d353a44b70b7b90d5ff683dbcba37d7beeb07c15608691e345f  contact_sheets/hand_03.jpg
c7c40853f91a9cd9a55d12852fed0fce9b89b73c02641447e9f1027cd1d2767c  contact_sheets/hand_04.jpg
5b192395f03564504857d6ddeaa5a7bbe0cd1032e523a6b174adcee801a4a6ac  contact_sheets/hand_05.jpg
91f1b5ff03f43a43c28e399d97064d4226b142352e5afdd18387648407a6e311  contact_sheets/hand_06.jpg
4ef0a685a0e30d9785b4b8fdae89a4157f625747456b5bb3deb685f1efce7314  data/final/images/new-001.png
35215cdc060f407938d5fd2e0a916c4df82426db98ee5298032743011e0461e4  data/final/images/new-002.png
a594eb5bb4435f071a7eacf4bb41ec97f19ffbc7917d3a93d7c26a34705f0c6c  data/final/images/new-003.png
4e682ba9340f270a0db163cea5629dcdab3a51cd5f9705b6f8c10332b179143a  data/final/images/new-004.png
a87ef36c6ed7319efcbce863538979278309c5b41fe48c07533ddd3b496679ca  data/final/images/new-005.png
3a4f5272050783b82a142becfe8dce3a4674e1121aa23b8012b0bf46b37e942d  data/final/images/new-006.png
21cb5884f3b990e7687af6c5a680134f99c39d7f24bd54f1bb8ad2d42c1ceda3  data/final/images/new-007.png
0b2c4a5022556abbaf8c7764b9275a454545ce1ac65546273408155f58716d3a  data/final/images/new-008.png
c377861d4c19d644043b7a4ed19afe61c22eb01a7ae11f68406da81e31c0f463  data/final/images/new-009.png
1c93ba69859ac5249ea8631619965f63ac1b2b449e50c8f78c3bf1a49b4c9b2f  data/final/images/new-010.png
779b291e4dd9d1c084e5891157b4bc63024c5f3d04cb605ddf2d38fbb13de857  data/final/images/new-011.png
6bd35cf317631d50438e7764cf893fc52805b68982dd5c2316cd5f4f3f875cf7  data/final/images/new-012.png
448f4a347e5a3afd42f386399e1620373ef1518e7afa3bf3e3e5d1bfa81a5b26  data/final/images/new-013.png
ac7bc1e9f63721affe3c18c8517ec9d0a4106429a0b3e79131edb25abf4ccfad  data/final/images/new-014.png
4d78223a65c7c0a6908ea484c0a438d7661ab28bcb689def3dc420ab7423fd88  data/final/images/new-015.png
474e9381f2227f55db4d689fde5dc4760f40ca5dba5f57300e881d65994abd63  data/final/images/new-016.png
4edc8331d9508f54d050923fd7b013088bb097b26980553a2086d82295db5743  data/final/images/new-017.png
f29cfad74c700920e54e62e2c65a8cd1dd8201040586827e54b9582165fbf10a  data/final/images/new-018.png
88460197e9663f3c2e39bbb8fa3b867946ab893f8cb864c5fedf0e0f10d8d246  data/final/images/new-019.png
6a69498b5eac6e257d80fd1c8f1f34236596928774f7dc4a82711b2b01483660  data/final/images/new-020.png
131585912cd0e2af7281b3fc1f77f1cb02609b6758918a49234c5499764599ad  data/final/images/new-021.png
b9bd8ee758586529dae3a4d6681c0bb25488eed7c9d846a13cdc080ef36cf239  data/final/images/new-022.png
ac059d266309a9912a1ce5d4085f35edbc8d9bfa8ec983cd169ebd342bf09034  data/final/images/new-023.png
dd7fa279e9e0ebbe5fc9405e5cb61e66668444da8a401b97194fa87cf42dffd7  data/final/images/new-024.png
f7467e98c4186b6c705a5d139abaa2d4cc6a176652247c0218126c26aa91ce4e  data/final/images/new-025.png
00a8d4ca994648a9894ba25aead5146429389e55f935173a4f2211bc12f78f32  data/final/images/new-026.png
67ab677a124acf3adcef8190d36886a47623dfbdf180933abae0bbddc4874c5a  data/final/images/new-027.png
7f205f3da3e3ee2f14ea1e60bca01f109845b3008af5e99829f67d0e1bc36ccf  data/final/images/new-028.png
bc407713e362f28a6b7a88a036338e3251146226584d4e3cc1f6e10a9c649b68  data/final/images/new-029.png
43496c33c8450f5e388c57bc551f173bf5fcb3be3f82b6a63f9c29c417026bf3  data/final/images/new-030.png
ad0e2aeda6f0ee0a4739dbba575a1d9dc61a4e5c32e12e3fa1486905a2dcdeda  data/final/images/new-031.png
0b7982762c70d7840d75179948603828af6c2344b15daed9bf8df8690b70af23  data/final/images/new-032.png
8829fa192c8b17ea3fef45721de0cf348dc62a918573e09d70097b9a9166b120  data/final/images/new-033.png
4048447e810cb8d5f41ffbd97e32d4a38a16911686acc877bceab1b10b886f26  data/final/images/new-034.png
cce2c1319f67f31f4d18e4d950e2eb2beae57438314c8d0240be17825ba2eb54  data/final/images/new-035.png
7ab26029a709ec60576cbc0c79711b4374243896f91bb3a916055e66d90d39b4  data/final/images/new-036.png
b9f2ffbfa7ae233897d759cf54847a934ff7cfbbebf01e4c0534fd326fd87224  data/final/images/new-037.png
ce2a23f530b4764d0bce85642db184284e0b85861e3ecfdd83f484760adccaee  data/final/images/new-038.png
fb9116872593f872b03c01a31ba893c387d6a1b2da05cb017d1d4cc7a5da87f9  data/final/images/new-039.png
a84fcadfa3cf824c3ea7aa85286c4bbc0659e5facd9d2fe227cba6bf2f27eb7a  data/final/images/new-040.png
61a7fd9fc8c689ea243a30a49633739ae26a358f3aba205efbbeed12e406a2cc  data/final/images/new-041.png
ec0d036f98b91a32220934bf5f0b745b006133b3a756db7a9b98a27ba161fd6a  data/final/images/new-042.png
471b1735bceb8967d96abad677837858a391c84106b790a76f9346cf8d50b5ca  data/final/images/new-043.png
4f888fbcca774971a9c6ca7ae009c9f9e7db850e8614590ff1e4ec4bce07eaf4  data/final/images/new-044.png
97b867404742d6bca827917c9f8a17df62722850dc1c820c435ecea915f37106  data/final/images/new-045.png
e548099c49d37145e957e392585e7689e487abb9e391f072fc9e903b65cb5835  data/final/images/new-046.png
58efb3af6709ed1992bd423cfc25abe12b4dddf3b3945b5adf72c21fd7cdb294  data/final/images/new-047.png
72c5884831c9d553511d52c1f7cdd35bbce7f8bb2434bb842f254f509aac9578  data/final/images/new-048.png
2f50da5ea63194cc70adf5d9dda222c21f69ccb4f012d649f9783d5529bce7d9  data/final/images/new-049.png
c5c7915c9b878e06a3387fc04f457ee5441cb506c6c79f04ccae1597fd9dc3e5  data/final/images/new-050.png
4f1deb4e120c4898d82f245cac73e0b4a14dbea3cf1cdd1f14bf09bd1fa9f689  data/final/images/new-051.png
8dc8d9d4213f8382baeda735632eee53e7c8bebf8eaf47b6a93eb9b85de35289  data/final/images/new-052.png
e67faf5877cd48db59def1852f5b7f395efae2bfc588f0471e73170ef1763745  data/final/images/new-053.png
08081f850b173dd31846e292c5d0cc82a0c7389ee98122d442c6de0b1b901293  data/final/images/new-054.png
7fe3c4ba72e75c9e079ef682c075449f981d6c126f4d6adeed2605c49d20e758  data/final/images/new-055.png
16da8c671f8d7df92048876f7b8cbbccf56b8b70570f865df7ae20f306c1152c  data/final/images/new-056.png
a6395a414824d8abd15297a52b33d1b6b8d9b06b325ec832606543c017b6e8ca  data/final/images/new-057.png
0497089c0f2a2727eac7d1f8fccc9dbb17918b9635a7658eb474adcf02b8e8bd  data/final/images/new-058.png
a03e24852dafde6fccb6a7090de206f753b515c13d8dae84213707685cbf53f3  data/final/images/new-059.png
c63d75d5389b95338c646adab2f9ae52471d2ba83f0510029193e5ac3cc44d1a  data/final/images/new-060.png
4c5cae1559f06a0b18fbb9898c3fe2610729823454b2c70f1501e232ab07b254  data/final/images/new-061.png
a778242d25eb52f73e4bbd194d73e0c583a7cf1bab20b443c206a9860e39c29a  data/final/images/new-062.png
89b13e53861a722533b4678ba140002e45fbe61ddaab193fcf50c3333d5614d5  data/final/images/new-063.png
b3f6452c2f304bb0ac033720fa80e8179ae95e79316ff68c8f4c0ccf3f138755  data/final/images/new-064.png
7f9689db07a40ba17435035aad64cd81193a7f0e4f9c889769c59a2581e636f1  data/final/images/new-065.png
50d2dfaf8ea761874364befff2bb65d00be4532809dde79aca0336faef36cdcc  data/final/images/new-066.png
a61456131c0401139cca50c41a37b02fc66be0422ca6cf33093ed4399c037d06  data/final/images/new-067.png
89695c01b52af2ae68879246d2067424f754700d4135b16c917b93b4e542d897  data/final/images/new-068.png
4862376c0c91101cc4f26acd7d03e3ea82b4596f49f664cbf604ca932f9f96b4  data/final/images/new-069.png
2907c90ab11676174d4fec1a3695ab0fbc27f96c671ab03d9d6efe5fe03794a6  data/final/images/new-070.png
e64b7475e8b039a8ec0dd6670a7de259f723c612147fb756f97a9a5617b16d2a  data/final/images/new-071.png
2d0232bbb3cc3c878f00195731b9d2a008ab688b6917358a92be850b9243c87c  data/final/images/new-072.png
2b5c67af5c7702debc1e2b7d9f78a4a66dffaf319b0b6eb0ec808ee0a7068435  data/final/truth.json
ed22fcf16ee9c67bded9979d03b2b2458ff2c70ddf4567df94b3accb401d3e95  data/final/typed/new-002.csv
826c583ec919ff312b8e72fbb17e1ab77b9bd3b031904ad0f547ba3d0b8244c3  data/final/typed/new-007.csv
cb0256376964babdf37964fd4165acf3c84bc4b8d7cb8bca723abb35bf008419  data/final/typed/new-021.csv
f429c6ee8959f5062fc48bd903e71a568807770bb2470c53257fcc2b97775dad  data/final/typed/new-026.csv
1d20d5509580962a57480f80f20d929fe72670b76e6def1e0bd3f385714d0a7d  data/final/typed/new-040.csv
ad5b74c30aba0b323760ea16d2833d08862536a78186756c96a57c0c882883e7  data/final/typed/new-044.csv
2cc1dddfb2fea9969acc2e86233022118c14706c37d3665944cd9f0360ccd46c  data/final/typed/new-046.csv
53d3adaa48d2ca55124acaf488ea8f39ac3f0c8139ae75be185ef2a7b20fd1a5  data/final/typed/new-059.csv
38ab5e7660ea46dc8f8fa38f7b2288d3a6b1f4373dc4727c8b3fb29c8f6b509e  data/final/typed/new-063.csv
6a259aeaf8faaecf89f6ec29fcd7252df959af96cbbcff082a0a9b48db404937  data/final/typed/new-066.csv
5fe29bfb7070ab9d0fb722dff22533da2782d92ff7b2674d131bf4d2988701c3  data/final/typed/new-070.csv
d1a9817a15bedc349fefa47e2c107c3ffca16ffadf9d52dc212f186bc015064a  data/final/typed/new-071.csv
a120015d86dc4376ebf5283810a113d115bc7c6f22062b66e5441145b065054c  data/handwriting/images/hand-NA01-1.png
ddb83646a4951a529bdb008918bd20c720fbc8636000ea85c8917b998f43c873  data/handwriting/images/hand-NA01-2.png
b27bf69ecadd641892e13ddf9ab7e9140b9c2f22e7cea84eb23d3ee835f935fd  data/handwriting/images/hand-NA01-3.png
da3ac0e14842d643c26d927ea7af4e919d970ac6d92bd49047ba77f9e99ceddd  data/handwriting/images/hand-NA01-4.png
0fd34632caea5eba42788a8cec3d8b33e8b1e281adc93a62a5dfdc5cfc80bf8f  data/handwriting/images/hand-NA02-1.png
df7eab7c652ac023fa11ba3a433e2c7840db21df2ad82650b9613d3385b8f72d  data/handwriting/images/hand-NA02-2.png
74a96d5b11da99280b859b099146655756a05fa85874c20f2066a64c79ab40c0  data/handwriting/images/hand-NA02-3.png
8271caae3b8ca7ea02ee0611ff0467b3307096dba88210794d739767976d2bb5  data/handwriting/images/hand-NA02-4.png
f50f7819f114a684419357797e66043c140397a2281f878ce309d99e81a4d590  data/handwriting/images/hand-NA03-1.png
259cd197c28bec5258e2c1c15aaca30bbab098263dd9c18fa756c3e487d12802  data/handwriting/images/hand-NA03-2.png
f8d0655b17570c1febd0065d569547e0f16e3c594775eaff5c2c75de3206d173  data/handwriting/images/hand-NA03-3.png
7682a50365a580ebed4a1703f962f8e72eddd483a0757e97f873caa8fd8b4157  data/handwriting/images/hand-NA03-4.png
da7feba8b63db0dead2d8fa4a1b760e6e555f3195546326a8522efe7a6178330  data/handwriting/images/hand-NA04-1.png
9b5f5424ef411dc6563be35ce5fe7daa5e3b011230c8b9d7c0a161ff9d3a4f30  data/handwriting/images/hand-NA04-2.png
90274869ccbd516ba5521cdc9f18a795073f9508d8b79002b699a38a79a68576  data/handwriting/images/hand-NA04-3.png
d3a11fc5028ed002e4c5e7679fd333b6d3d458b1d873ed0606f0df6f76394114  data/handwriting/images/hand-NA04-4.png
2c387d31a2fc870e0b7be7208daf2cfe98955168a4870cd2936fbcc459df1b97  data/handwriting/images/hand-NA05-1.png
0dcc70f62ebb5f93eea89c36a28cba21b0f9997d240864bb14f08583557b33f2  data/handwriting/images/hand-NA05-2.png
260a0191c33acde17ab3d267316e7b3e77baa33133c9f1bf6c638ec8d06c68ee  data/handwriting/images/hand-NA05-3.png
c6b5ba0fc08f8dc321ad988cacd3c081eb8fbccadd4d893cdc7bccf68b60c89f  data/handwriting/images/hand-NA05-4.png
ed4147a2d97e6d598fd9eb6f65eb0e88df265b8334b0fa6c890df9c1fe58c8f8  data/handwriting/images/hand-NB06-1.png
6078e87e61578fcd31669f617e22337614e82daf4624e4bbd04f1f9b0ae64d96  data/handwriting/images/hand-NB06-2.png
48a7502e6a3306dadaf87ab0792a5afa4a632fa936f486971a0f1cae2fc8e386  data/handwriting/images/hand-NB06-3.png
fdf5e5491e213a3fe35da7466559ef01b2373f30b978c47e156fc0d52f1c0f4a  data/handwriting/images/hand-NB06-4.png
03734a5f31e41f3dad0233ce899ae65864613b1ab2f27841164b0a634da33fc3  data/handwriting/images/hand-NB07-1.png
0fd6b5e1319a4b526cceee78976c9f1da575bb6e72d58851074635ca8c21ce50  data/handwriting/images/hand-NB07-2.png
da5342a12ea57b71f0aaa1cb7b76f3e7a4780e5cd4b1ecf787b23c6d90864db3  data/handwriting/images/hand-NB07-3.png
c7562d483e8627b7d1c733553f130f0602228c14b9838b4272dfda327da11340  data/handwriting/images/hand-NB07-4.png
20a0488f664730c6ad16c68b6c5ca988c77541100e6f719fa2eabd40b4b39566  data/handwriting/images/hand-NB08-1.png
19bb8d6101f8a5651445c43dbd500181da62cd0799c560a9c03877e0d7ef187f  data/handwriting/images/hand-NB08-2.png
cf8899ee86da8949be0a8b7405a1a739f599815797d957c947e77c072c33a579  data/handwriting/images/hand-NB08-3.png
4be281137d61e8edaf7329ef7c9449c019c4953bbf6e934c8a1d179d65451552  data/handwriting/images/hand-NB08-4.png
61b09a0facb8718e6a92ce641cd768cb3dd83269592a1eef7452245c87378594  data/handwriting/images/hand-NB09-1.png
d47e68c2f9d45e465846b68dc7222296f0bafb559c16c23fa9f35949486bba31  data/handwriting/images/hand-NB09-2.png
59444bca8502dca7b64b4e901fadfbc9f638f63b1d9b1f9fcc1f88c9d09578d9  data/handwriting/images/hand-NB09-3.png
16df42e1eb72671aef77c04324e8620523f6e678f318b6a0d996fde76353369b  data/handwriting/images/hand-NB09-4.png
1d5c66f9a349d47ab94eb8fcf744d129cc3a7540e2a42266e6ae608843c62da5  data/handwriting/images/hand-NB10-1.png
6db2ddf1d96d31d770ebef4792916b5792a28ae294a22fd4d1093ebb900cdd7c  data/handwriting/images/hand-NB10-2.png
c05bb59b0e3b70805e295b4e2dd648db274e6f05587fc60c92467734e52e215e  data/handwriting/images/hand-NB10-3.png
b2fb05a82f0f068eae875ed2d871900ca9e40c0681eabcf93f9926f8c09e2165  data/handwriting/images/hand-NB10-4.png
02bdba7aee1606bd1c1fb867022543e3b62ce4b4f7e0e9774633737ebceb48ef  data/handwriting/images/hand-NC11-1.png
6ae7504d78eccb7a87b8f5183a0a1ee230b470158e30a364e3088a3c7e5d5d8a  data/handwriting/images/hand-NC11-2.png
19da89fe3ea5e69e955eb64a228c2cf6f9777671dd23b677150f7a646cb219ab  data/handwriting/images/hand-NC11-3.png
c5f48fed2048c96f7743bc67da885035bce00e68c803faef9824809b9aa791a0  data/handwriting/images/hand-NC11-4.png
87db2d2c9003406dfcb1db7490b152e46f703861227d71c06a377c32e380a50f  data/handwriting/images/hand-NC12-1.png
0dcf2d61717c3ac12e3e0dfe3d9dc51f7bb5428b33290e6e817d5d7f51e7e884  data/handwriting/images/hand-NC12-2.png
9cad0b96e367b1425faeddf16f220346dcfbd9d83e35fb881776d52ecaa19339  data/handwriting/images/hand-NC12-3.png
ba689ecb8aa6374fd22d1b29cfdb607c183ab56cca3395c625e3cd1d95e632dc  data/handwriting/images/hand-NC12-4.png
dc4aed7b29b9a4e85a934610dc276aaff1a9b2f8179ff94f88d9fd1d92dc0da5  data/handwriting/images/hand-NC13-1.png
9cfef55cbdc1d957001fdce13758e7171cd601933aabab7d95f4d800da715884  data/handwriting/images/hand-NC13-2.png
be276cfec1fc33227ee9a1b6130b745a32c0d17485507f81d60b70623c59c96e  data/handwriting/images/hand-NC13-3.png
73259f0f2af8ea39558a7347fec5107b22e63460afeff0fe9d19d62615c70b46  data/handwriting/images/hand-NC13-4.png
ccb6fd678f5c8ab41d21bd7525502d4d452c92ab26565c4458b25d7b83ea0580  data/handwriting/images/hand-NC14-1.png
9d6abaa1098d0d2d31e9a3212da2c4b38b2ac57b30b7232463e53d019557647a  data/handwriting/images/hand-NC14-2.png
cf167fbda6d522878c58a25d4ba96da1f9f2c5dc7b0377a49381bc777942b713  data/handwriting/images/hand-NC14-3.png
c317f5917a558f391746aa11b239b6c8332097edb1affc13e4f8b1ac03a23503  data/handwriting/images/hand-NC14-4.png
3bb87f5090056ef74c941bef46f0d308bca23d734cbaa30bb2af3267543c15ee  data/handwriting/images/hand-NC15-1.png
c92b74bc732f8f0c0b25d9bf2943a4f663823d2ca2191755cceb5a33e9d39991  data/handwriting/images/hand-NC15-2.png
b9e8cd297071258d0bf7860978132f8e0b516c9f74fb41f67b8ed6ae6661bb59  data/handwriting/images/hand-NC15-3.png
017cc82e4de0500cdb7850e0a7c7c5ae72727abb17866b1dcd1ecfdb07b901cd  data/handwriting/images/hand-NC15-4.png
be80d7e6b2445f9eafcc1cb73a8588823df70085f873b22b59603ba7f6e21c1f  data/handwriting/truth.json
c1a3d24f749b5af6f47d8af983ff90f74838c601ea02d25223b6c4a700efff55  data/handwriting/typed/all.csv
1ace7dac9ec1c4786f2d43f426acbcc6ee1f816fb6a952ac6164e997d2138b82  hand/blank_sheets.pdf
f0e196619ed0e77f366c24e9018f01aa8022be6d99f7c152fd82e288f2fefbcf  hand/digits_used.json
89491d1b77a2cee3caaada34dc0dc1299dd4b55e10f5f98c7acfc03427d47a8e  hand/forms.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  hand/__init__.py
395d3e6cc46a20b0d598fa7a341b831a60b5410f07ce204f8baafd2d5e6c57a7  hand/make_hand.py
0d15910aaeeb8c9de029badd40a5acd22d1f0b0669a13bf6bc9d98dcf38db4bb  hand/photos.py
f50669b2193698309d051b7ee125816529eeb1812c68f919486e2598eee65bee  make/build.py
4931a2ba0f0a1b764350abfcca444c9377f1bdbd871f0792f067b6ae2df04d03  make/conditions.py
37f183696f74604b2730178ca995319a38197dc515a0891a6752ebe4d3c4aa6b  make/consistency.py
7def7c917bf9d6d30f4ca7a1643a0348a942272f28f9d5c2365f0b8a5a0d4a7c  make/documents.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  make/__init__.py
d44dac62bef00d24b894ed445249bc189910231ae066fb6e46436d87820237e5  make/layouts.py
903fe48fbc974cd14bb24aacc09085ae65ee6d287ed4a23a5cfcdb16a9339227  make/matcher.py
2efb7ac6ec71dca93137825c8c5846539a8dbce4baddb03ae791d9d180315e96  make/names.py
37f0078bea17ccebe51e72c8918668aefe65facc2c975085af53af60b2774636  make/page.py
6e18436465d620022c511d6565a1a5caa7cdd35595a1f158a7500440e397b42b  make/wording.py
1e36fd12e8ef08ad62f8d3a6363b5466d556975398776f3ea64615d8713c21df  measure.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  scorer/__init__.py
32da8cb9b817379bcd301c81aa54d558236a04caaeb7827a7cf8d5b2e6de1504  scorer/labels.py
e73cfd8b74ec84388d628c517bc813e6be948b5a7b8111a948872918b016693e  scorer/matcher.py
e50c5085d8751a02e05e1502e22ffe965753ab90f400f5b1520065aa3439cbfa  scorer/scoring.py
56a9e66993069bab016e4a7c0e9b124cabe06c808c29d6dcb5280ea9d6f64e55  setup_copy.py
```
