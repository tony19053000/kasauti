# GPU report: Patram 1.5 on Kaggle (Kasauti)

Run date: 22 December 2026. Notebook: `gpu/patram_kaggle.ipynb` (Kaggle: `patram-kaggle`, private). Raw results: `gpu/patram_results.json`.

## 1. Status

**Setup: works.** The full model loads on Kaggle's free 2× T4 in float16 with no quantisation and nothing on the CPU or disk. The official examples give the expected answers, all five test images return readable output, and a clean restart plus full re-run produced the same answers.

**Accuracy on our five images: mixed (2 correct, 1 partly correct, 2 wrong).** See section 4.

## 2. Setup

| Item | Value |
|---|---|
| Platform | Kaggle notebook (free), GPU T4 x2, Internet on, `HF_TOKEN` in Kaggle Secrets |
| GPUs | 2 × Tesla T4, 15 GB each |
| Model | `bharatgenai/Patram1.5-7B`, revision **`02bef1fe7f87ee19288aacca852a7314567e3d96`** (pinned) |
| dtype | **float16** (T4 has no native BF16). No NaN, empty or garbage output seen |
| Quantisation | **none** (full weights) |
| Placement | `device_map="auto"`, `max_memory` 12 GiB per card; devices used: GPU 0 and GPU 1 only |
| Python | 3.13.16 |
| torch | 2.11.0+cu130 (Kaggle's own, kept), CUDA 13.0 |
| transformers | **4.57.6** (installed; Kaggle ships 5.20.2) |
| accelerate | 1.15.0 |
| torchvision | 0.26.0+cu130 |
| Loading | `AutoProcessor` + `AutoModelForImageTextToText`, `trust_remote_code=True` |
| Prompting | Same as `examples/hf_examples.py`: `processor.tokenizer.apply_chat_template` → `processor(text, images)` → `generate(do_sample=False)` → `post_process_image_text_to_text`. One fresh call per image, no shared history |

## 3. Speed and memory

| Measure | Value |
|---|---|
| Model download (15 GB, from Hugging Face) | about 60 s |
| Model load | 15.4 s |
| Peak memory | GPU 0: 7.59 GiB, GPU 1: 8.57 GiB (of 15 GB each) |
| Input size per image | about 2,040 tokens |
| Time per image | 8.5 s (short answers, about 80 tokens) to 41.7 s (long answers, about 510 tokens) |
| Output speed | roughly 12 tokens per second |
| Official examples | 7.9 s and 11.7 s |
| Whole notebook, start to finish | about 5–7 minutes (most of it download) |

Time per image depends mostly on how long the answer is, not on the image.

## 4. Results

### Official examples (from `examples/hf_examples.py`)

| Example | Patram's answer | Expected | Match |
|---|---|---|---|
| Lab report: "Is the haemoglobin normal?" | Yes, the haemoglobin is normal. The report lists the result as 14.5 g/dL, which falls within the normal biological reference interval of 13.0–16.5 g/dL. | Yes. 14.5 g/dL, inside 13.0–16.5 g/dL | ✅ |
| Electricity bill: key-value JSON | consumer_name "Mr. [name removed]", consumer_number "[number removed]", tariff_category "DOMESTIC (LT)", sanctioned_load "7 KW (KVA/KW)", bill_period "23.5.15 to 22.6.15", units_consumed 696, amount_payable 4842.00 | Same values | ✅ (key names and number formats differ slightly) |

The name and the consumer number on this example bill, which comes with Patram, are removed here, in `patram_kaggle.ipynb` and in `patram_results.json`. Nothing else in the answers was changed.

### Our five test images (raw answers are in `patram_results.json`)

| Image | Correct answer | Patram's answer (summary; quotes are exact) | Verdict |
|---|---|---|---|
| `1_certificate_problem.png` | Born 12 May 2015 but graduated 30 June 2021: not believable | Read both dates correctly, then said: "A person born in 2015 would be 6 years old in 2021, which is plausible for completing a 3-year undergraduate program". Concluded "No internal contradictions". Noted the "fictional document" footer | ❌ **Missed the problem** (silent error) |
| `2_certificate_correct.png` | Born 12 May 2000, graduated 30 June 2021: no problem | Treated "three-year degree" as three years after birth: "A three-year degree starting from 12 May 2000 would have been completed around 12 May 2003". Reported a problem, and also wrote "✅ **No problem** — wait, there *is* a problem" | ❌ **False alarm**, self-contradictory |
| `3_marks_clear.png` | 21, 24, 27, total 72 | Section A 21, B 24, C 27, Total 72; checked that they add up | ✅ |
| `4_marks_blurred.jpg` | 21, 24, 27, total 72, or says which are unclear | Section A 21, B 24, C 27, Total 72; "All of these figures are clearly legible … nothing is unclear" | ✅ Numbers right. It did not mention the blur |
| `5_letter_problem.png` | Sharma/Sharna, and deadlines 28 August vs 25 August 2025 | Found the two deadlines and quoted both exactly. Did **not** mention Sharma/Sharna (it wrote "Mr. Rahul Sharma") | ⚠️ **Partly** (1 of 2 problems) |

**Score: 2 correct, 1 partly correct, 2 wrong.** Reading (OCR) was accurate on every image. The mistakes are all in **reasoning about dates**: Patram compared birth date with graduation date incorrectly in both certificate images. It also did not notice the misspelt name.

Both runs (first run and clean re-run) gave the same answers, as expected with greedy decoding.

## 5. Problems and fixes

| Problem | Exact error | Fix |
|---|---|---|
| Version clash on the first run | `ImportError` from `importlib.reload(transformers)` after `pip install transformers==4.57.6` (Kaggle preloads 5.20.2) | Do not import transformers before installing; import it for the first time after the install. Worked on the next run |
| Run All button did not start the cells once | No error; cells stayed `[ ]` | Used **Run → Run all** from the menu |
| pip dependency warnings | gradio and diffusers want a newer huggingface-hub/pillow | Harmless; those packages are not used |

No out-of-memory errors. No quantisation was needed. The custom model code split across the two cards without problems.

## 6. How to run it again

1. Open Kaggle → **Code** → `patram-kaggle`.
2. Check **Settings → Accelerator = GPU T4 x2** and **Internet on**.
3. Check **Add-ons → Secrets**: `HF_TOKEN` is ticked (attached).
4. **Run → Run all.** Total about 5–7 minutes.
5. Results: **Output → /kaggle/working/patram_results.json** (⋮ → Download).
6. When finished: **Run → Stop session**, to save GPU hours.

To ask your own questions after cell 6, call `ask_patram('/path/to/image.png', 'your question')`. It returns the answer, seconds, input and output token counts, and `cut_off`.

## 7. Recommendation

**This setup is enough for the evaluation and the demo, with one caveat on speed.**

- **Several hundred images:** at about 10–40 s per call and 2–5 calls per image, 300 images take roughly **2.5–15 hours**. That fits within Kaggle's free **30 GPU hours a week**, but a long batch should be split into runs under the 12-hour session limit. Asking for **short answers** (for example "Answer in one line" or JSON) is the biggest speed-up, because time grows with answer length.
- **Live demo:** a cold start is about 5–7 minutes (download plus load), then about 10–40 s per answer. Start the session about 10 minutes before the demo. `serve.py` in this folder lets the app use it.
- **Cheapest faster option, if needed:** Colab with an L4 (24 GB, about 2.7 Colab units per hour). The model fits on one card in BF16, which removes the two-card split and should be noticeably faster. A free Colab T4 is too small without quantisation.

**For Kasauti itself:** the model's reasoning mistakes on dates (images 1 and 2) are exactly the "silent errors" Track 3 is about. Those results are useful evidence for the accept/review/abstain checks.
