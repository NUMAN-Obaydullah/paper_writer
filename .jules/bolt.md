## 2023-10-27 - HnswIndex for pgvector
**Learning:** The default `models.Index` is not optimal for `pgvector` in Django. HNSW is vastly superior to IVF for production RAG pipelines and vector-specific indexing should use `pgvector.django.HnswIndex` (or `IvfflatIndex`).
**Action:** When configuring vector indexes for pgvector in Django models, explicitly use `HnswIndex`.
