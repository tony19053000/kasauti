# Public test: CORD v2 receipts

Real shop and restaurant receipts from Indonesia, published by NAVER Clova with correct answers.

- Source: https://huggingface.co/datasets/naver-clova-ix/cord-v2 (revision `7f0115a4b758a71d6473b8d085751692da2fef98`)
- Original project: https://github.com/clovaai/cord
- Licence: Creative Commons Attribution 4.0 (CC BY 4.0)
- File: `data/test-00000-of-00001-9c204eb3f4e11791.parquet`, 100 receipts, 234 MB
- SHA-256: `51c65f1788faff392abe2a0b55b023eb23e9be551c509138eaa3a832514224e7`

We use the first 20 receipts for development and the other 80 for the final test. We chose this split before Patram read any of them. Images are not changed.

The large file is not part of the repository. `./results.sh` downloads it into `cord_v2/`, checks it and unpacks the images.
