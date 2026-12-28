# Handwriting test

80 made-up mark summaries on 20 photo-like pages, with 1,002 **real handwritten digits**.

## What is real and what is not

- **Real:** the digits. They come from the MNIST test set and were written by US Census Bureau staff and high school students. Source: https://huggingface.co/datasets/ylecun/mnist (listed there as MIT licence).
- **Not real:** the pages. We put them together with a script and added tilt, shadow and blur. Names use a computer font. One sheet mixes digits from many people, unlike a sheet written by one teacher.
- Digits were picked at random with a fixed seed. We did not skip any for being hard to read.

Always call this "real handwritten digits placed on made-up sheets". Never call it real exam sheets or real phone photos.

## Files

| File | What it is |
|---|---|
| `photos/` | The 20 pages |
| `answer_key.json` | What is written on each sheet |
| `typed_results.csv` | Typed results, with 20 typing mistakes added on purpose |
| `photos_source.json` | Which digits were used |
| `make_sheets.py`, `make_photos.py` | Rebuild everything |

12 sheets also have a total that is wrong on purpose.

`1_blank_sheets.pdf` and `2_copy_lists.pdf` can still be printed and filled in by hand if we want fully real sheets later. Keep those photos in a separate folder.
