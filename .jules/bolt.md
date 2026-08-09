## 2026-08-09 - Use HNSW index for vector embeddings in Django models
**Learning:** For RAG pipelines using pgvector with Django, standard `models.Index` defaults to generic B-tree or invalid indexes for vector search. You must explicitly import and use `pgvector.django.HnswIndex` (or `IvfflatIndex`) in `Meta.indexes` to properly utilize vector-specific indexing (like Cosine distance operators).
**Action:** When working with `pgvector.django.VectorField`, always ensure the corresponding indexes use specialized pgvector indexes rather than Django's default `models.Index`.
