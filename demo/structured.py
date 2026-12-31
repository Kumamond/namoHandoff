import csv
import io


def export_csv(rows):
    """Return the customer's inventory CSV as UTF-8 bytes with a BOM."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=",", lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(("sku", "name", "qty"))
    for row in rows:
        writer.writerow((row["sku"], row["name"], row["qty"]))
    return output.getvalue().encode("utf-8-sig")
