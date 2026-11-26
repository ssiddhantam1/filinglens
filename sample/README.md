# Sample corpus

Pages of Entergy Corporation annual reports, already ingested, so a fresh install has Filings to ask about. Loaded by `python -m app.sample`; `python -m app.sample export NAME...` rewrites it from ingested Filings.

Source: the FinQA part of [T2-RAGBench](https://huggingface.co/datasets/G4KMU/t2-ragbench) (arXiv 2506.12071), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The PDFs are unchanged; `manifest.json` holds the text and tables Docling extracted from them, with their bge-m3 vectors. These pages answer the Eval questions in `backend/evals/`.
