# Schema notes (v1 → v1.1 → v1.2)

- **v1**: Original early schema (e.g., IDs like `CK-R01`). Kept for reference/back-compat.
- **v1.1**: Expanded schema used for the 276-combo dataset (package mapping, source_sku, favourites/best_seller, etc.).
- **v1.2 (unified)**: Recommended schema going forward. It merges v1 + v1.1 and adds compatibility for both ID patterns.

**Current recommendation:** Validate and build against `recipe_metadata_v1_2.schema.json`.
