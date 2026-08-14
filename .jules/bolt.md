## 2024-06-15 - Django ORM Cartesian Product with Multiple Counts
**Learning:** When using `Count(..., distinct=True)` multiple times on independent related models in Django ORM, it creates massive internal joins that result in a Cartesian product explosion, severely degrading database query performance as related data sizes grow.
**Action:** Always use `Subquery` with `OuterRef` and `Coalesce` to annotate counts of multiple independent related models instead of multiple `Count` annotations.
