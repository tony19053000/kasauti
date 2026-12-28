# The PDF library and its licences

Used by `pdf/worker.py`. Read from the installed package on December 24, 2026. The other libraries are in `kasauti/THIRD_PARTY.md`.

| Package | Version | Licence | Used for |
|---|---|---|---|
| pypdfium2 | 5.16.0 | BSD-3-Clause or Apache-2.0 | Python interface to PDFium |
| PDFium, inside that package | 161.0.8216.0 | BSD-3-Clause and Apache-2.0. The libraries built into it, such as FreeType, libjpeg-turbo and OpenJPEG, have their own permissive licences | draws the pages |

The package holds all licence texts in its folder `licenses/`. We do not ship these files ourselves; `pip` installs them. This build of PDFium has no JavaScript engine.
