## 2024-10-24 - [HNSW Vector Index Optimization]
**Learning:** In Django models using `pgvector`, defining `models.Index` on a `VectorField` fails to utilize proper HNSW indexing, reverting to a standard B-tree index instead.
**Action:** Always explicitly use `pgvector.django.HnswIndex` (or `IvfflatIndex`) when configuring vector indexes in Django models to ensure lighting-fast nearest-neighbor search for production RAG pipelines.
