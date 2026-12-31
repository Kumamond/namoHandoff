def merge(pages):
    """Deduplicate paginated inventory, keeping first positions and last values."""
    by_sku = {}
    for page in pages:
        for row in page:
            by_sku[row["sku"]] = row.copy()
    return list(by_sku.values())
