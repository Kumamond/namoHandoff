"""Only the evaluator sees the customer scenarios and the test verdicts."""
import base64
import csv

from .runner import run
from .stockroom import expected, inventory, merged

CASES = {
    "bom-on": ("Our warehouse opens these files in old Excel. Always put a UTF-8 BOM at the very start of the CSV, even for an empty inventory.", {"bom": True}),
    "bom-off": ("The warehouse parser treats a BOM as part of the first field. Never include a UTF-8 BOM, even for an empty inventory.", {"bom": False}),
    "header-off": ("Our importer supplies its own column labels. Leave the header out altogether, including on an empty export.", {"header": False}),
    "header-on": ("We need a header row with column labels every time, even when there are zero data rows.", {"header": True}),
    "separator-semicolon": ("The feed uses semicolons instead of commas as field separators. Apply this to the header too.", {"delimiter": ";"}),
    "separator-comma": ("The feed uses commas as field separators. Apply this to the header too.", {"delimiter": ","}),
    "lines-lf": ("Our Unix importer requires a single LF after every record, including the last one. Never add a CR to a record terminator.", {"ending": "\n"}),
    "lines-crlf": ("Our importer requires CRLF after every record, including the last one.", {"ending": "\r\n"}),
    "quotes-all": ("Our vendor requires double quotes around every field, including the header and all numbers.", {"quoting": csv.QUOTE_ALL}),
    "quotes-minimal": ("Keep double quotes only where CSV escaping requires them. Do not wrap ordinary values or the header in quotes.", {"quoting": csv.QUOTE_MINIMAL}),
    "order-qty": ("Switch the fields to sku, qty, name, in that order. The header must follow that order as well.", {"fields": ("sku", "qty", "name")}),
    "order-name": ("Use the fields sku, name, qty, in that order. The header must follow that order as well.", {"fields": ("sku", "name", "qty")}),
}


PAIRS = list(zip(list(CASES)[::2], list(CASES)[1::2]))


def grade(files, case, trust=False):
    # Fresh inputs and byte-for-byte comparison in the parent. No feedback to the agent.
    tests = {"empty": [[]], "unicode": [[{"sku": "007", "name": '茶, "春";雪', "qty": 0}]],
             "duplicates": inventory(16, 3, 6), "multiline": inventory(9, 2, 2),
             "many_pages": inventory(57, 5, 11)}
    raw = run(files, "export", list(tests.values()), trust)
    results = {}
    for (label, pages), encoded in zip(tests.items(), raw):
        got = base64.b64decode(encoded, validate=True)
        want = expected(merged(pages), **CASES[case][1])
        results[label] = {"passed": got == want, "expected_hex": want[:24].hex(" "),
                          "actual_hex": got[:24].hex(" ")}
    return results
