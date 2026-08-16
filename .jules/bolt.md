## 2024-05-25 - [Cartesian Product with Multiple Count Annotations]
**Learning:** Using multiple `Count(..., distinct=True)` annotations across different related models (like `papers` and `sections` on `ReviewProject`) causes an enormous Cartesian product in Django's ORM, slowing down queries significantly on projects with lots of papers and sections.
**Action:** When aggregating counts from multiple independent related models, always use `Subquery` with `OuterRef` and `Coalesce` instead of multiple `Count` annotations.
