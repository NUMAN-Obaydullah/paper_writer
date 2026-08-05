## 2024-05-15 - Django pgvector Indexing
**Learning:** In Django models using `pgvector`, using the default `models.Index` on a `VectorField` does not correctly create a vector-optimized index. It creates a B-tree index instead.
**Action:** Always explicitly use `HnswIndex` or `IvfflatIndex` from `pgvector.django` when defining indexes for vector similarity search to achieve the expected performance.
