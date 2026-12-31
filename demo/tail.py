import csv
import io


def export_csv(rows):
    """Return the customer's inventory CSV as bytes."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(("sku", "name", "qty"))
    for row in rows:
        writer.writerow((row["sku"], row["name"], row["qty"]))
    return output.getvalue().encode("utf-8")
