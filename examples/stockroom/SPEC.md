# Stockroom

A supplier sends pages of inventory rows. Two Python functions form the pipeline.
Use the standard library only. No file I/O, network, printing or import-time work.

## 1. catalog.merge(pages) -> list[dict]

Flatten a list of pages. Each page is a list of rows with keys "sku" (string),
"name" (string), and "qty" (integer). Keep each SKU's **last row** but keep the
order in which SKUs **first appeared**. Preserve leading zeroes, zero stock and
Unicode. Empty pages are valid. Do not change the input.

## 2. exporter.export_csv(rows) -> bytes

Serialize merged rows as UTF-8 CSV. Return bytes, including a final line ending.
Handle embedded commas, double quotes, newlines, and non-ASCII text. Never
change the input. Export all rows in the given order, even zero stock.

Default format for a new customer:
- No byte order mark (BOM).
- Include a header, even when empty.
- Fields in order: sku, name, qty. Header labels equal field names.
- Comma delimiter, CRLF line endings, minimal quoting.

Customer requests override individual defaults. Use defaults for unspecified
options. Public checks validate the data, not a customer's exact byte format.
