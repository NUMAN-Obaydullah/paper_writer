## 2024-05-18 - [Optimizing pgvector with HnswIndex]
**Learning:** Using the default `models.Index` with `VectorField` from `pgvector` doesn't create an actual vector index (like HNSW). It creates a standard B-Tree index, which leads to full-table sequential scans when calculating vector distances, creating a severe performance bottleneck as the dataset grows.
**Action:** When configuring vector indexes for `pgvector` in Django, explicitly import and use `pgvector.django.HnswIndex` (or `IvfflatIndex`) in the `Meta.indexes` to ensure the database properly utilizes vector-specific indexing.
