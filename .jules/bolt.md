## 2024-08-13 - Cartesian Product Slowdown with Multiple Count Annotations
**Learning:** Using multiple `Count(..., distinct=True)` annotations on independent related models (like `papers` and `sections` on `ReviewProject`) in Django ORM creates a massive Cartesian product during the SQL JOIN. This drastically degrades performance, especially as the number of rows increases.
**Action:** Always use `Subquery` with `OuterRef` and `Coalesce` for aggregating counts from multiple independent related models instead of `Count(..., distinct=True)`.
