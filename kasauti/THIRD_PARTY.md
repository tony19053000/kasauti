# The outside reader: packages, models and licences

Used by `kasauti/ocr.py`. Read from the installed packages on December 23, 2026. Everything runs on this computer, and nothing is downloaded while Kasauti runs. Kasauti also works without these packages: the outside reader then says "cannot tell".

| Package | Version | Licence | Used for |
|---|---|---|---|
| rapidocr | 3.10.1 | Apache-2.0 | finds and reads printed text |
| onnxruntime | 1.32.0 | MIT | runs the models on the processor |
| numpy | 2.5.5 | BSD-3-Clause, with parts under 0BSD, MIT, Zlib and CC0-1.0 | image data |
| opencv-python-headless | 5.1.0.95 | Apache-2.0; its package also contains FFmpeg (LGPL-2.1) | image preparation inside rapidocr |

rapidocr also installs pyclipper (MIT), shapely (BSD-3-Clause, contains GEOS under LGPL-2.1), omegaconf (BSD), PyYAML (MIT), requests (Apache-2.0), colorlog (MIT), six (MIT) and tqdm (MPL-2.0 and MIT).

## Models inside the rapidocr package

All are PaddleOCR models by Baidu, converted by RapidOCR, under Apache-2.0 (see `MODEL_LICENSES.md` in the rapidocr package).

| File | SHA-256 |
|---|---|
| `PP-OCRv6_det_small.onnx` (finds lines) | `090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f` |
| `PP-OCRv6_rec_small.onnx` (reads them) | `6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884` |
| `ch_ppocr_mobile_v2.0_cls_mobile.onnx` (upside-down lines) | `e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c` |

We do not ship these files ourselves; `pip` installs them. If they are ever copied into the repository, the licence texts and the notice above must go with them.
