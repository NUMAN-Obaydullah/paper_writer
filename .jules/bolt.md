## 2026-08-07 - HNSW Index Optimization in Django with pgvector
**Learning:** When using `pgvector` with Django, standard `models.Index` on a `VectorField` fails to utilize vector-specific HNSW optimizations, falling back to sequential scans or inefficient indexing.
**Action:** Always explicitly use `pgvector.django.HnswIndex` (or `IvfflatIndex`) rather than the default `models.Index` when defining indexes on embedding fields to ensure fast nearest-neighbor RAG searches.
