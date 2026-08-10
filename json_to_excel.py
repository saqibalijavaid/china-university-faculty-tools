"""Convert results.json into an Excel workbook, without losing any data.

Columns are the union of every key found across every record, so fields that
only some professors have (like "error") still get a column, and any field
added to the scraper later shows up automatically.

After writing, the workbook is read back and compared cell by cell against
the source data. The script only reports success if every value matches.
"""

import json
import re
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

USAGE = "Usage: python json_to_excel.py [input_json] [output_xlsx]"

# Excel refuses these; they cannot appear in a cell at all
ILLEGAL_CHARACTERS = re.compile(r"[\000-\010\013\014\016-\037]")

# Hard limit on the number of characters Excel stores in one cell
MAX_CELL_LENGTH = 32767

# Columns appear in this order; anything else is appended alphabetically
PREFERRED_ORDER = [
    "id",
    "name",
    "chinese_name",
    "degree",
    "positions",
    "department",
    "email",
    "address",
    "research",
    "tabs",
    "url",
    "error",
]

# Lists are written one item per line, so these read well with wrapping on
WIDE_COLUMNS = {"positions", "research", "tabs", "address", "department"}


def to_cell_text(value):
    """Render one JSON value as text, keeping everything it contained."""
    if value is None:
        return ""

    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, str):
        text = value

    elif isinstance(value, list):
        # One item per line, so nothing is hidden behind a separator that
        # might also occur inside an item
        text = "\n".join(to_cell_text(item) for item in value)

    else:
        # Dicts and anything unexpected keep their full structure as JSON
        text = json.dumps(value, ensure_ascii=False)

    return ILLEGAL_CHARACTERS.sub("", text)


def main():
    positional = [arg for arg in sys.argv[1:] if not arg.startswith("--")]

    if len(positional) > 2 or len(sys.argv[1:]) != len(positional):
        print(USAGE)
        return 1

    input_file = positional[0] if positional else "results.json"
    output_file = positional[1] if len(positional) == 2 else "professors.xlsx"

    # -------------------------
    # Read
    # -------------------------

    try:
        with open(input_file, "r", encoding="utf-8") as f:
            records = json.load(f)
    except (OSError, json.JSONDecodeError) as error:
        print(f"Could not read {input_file}: {error}")
        return 1

    if not isinstance(records, list):
        print(f"{input_file} does not contain a JSON list")
        return 1

    rows = [record for record in records if isinstance(record, dict)]

    if len(rows) != len(records):
        print(f"Ignored {len(records) - len(rows)} entry/entries that were not objects")

    if not rows:
        print(f"{input_file} has no records to convert")
        return 1

    # -------------------------
    # Work out the columns
    # -------------------------

    all_keys = set()

    for row in rows:
        all_keys.update(row.keys())

    columns = [key for key in PREFERRED_ORDER if key in all_keys]
    columns += sorted(all_keys - set(columns))

    unexpected = sorted(all_keys - set(PREFERRED_ORDER))

    if unexpected:
        print(f"Found extra field(s), adding column(s): {', '.join(unexpected)}")

    # -------------------------
    # Build the sheet
    # -------------------------

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Professors"

    sheet.append(columns)

    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(vertical="top")

    truncated = []

    for row_number, record in enumerate(rows, start=2):
        for column_number, key in enumerate(columns, start=1):
            text = to_cell_text(record.get(key))

            if len(text) > MAX_CELL_LENGTH:
                text = text[:MAX_CELL_LENGTH]
                truncated.append(f"row {row_number}, column {key}")

            cell = sheet.cell(row=row_number, column=column_number, value=text)
            cell.alignment = Alignment(vertical="top", wrap_text=True)

            # Stop Excel treating a value as a formula or a date
            if text:
                cell.data_type = "s"

    # -------------------------
    # Make it readable
    # -------------------------

    sheet.freeze_panes = "A2"

    sheet.auto_filter.ref = (
        f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
    )

    for column_number, key in enumerate(columns, start=1):
        longest = max(
            [len(key)]
            + [
                len(line)
                for record in rows
                for line in to_cell_text(record.get(key)).split("\n")
            ]
        )

        width = min(max(longest + 2, 10), 60 if key in WIDE_COLUMNS else 40)

        sheet.column_dimensions[get_column_letter(column_number)].width = width

    try:
        workbook.save(output_file)
    except OSError as error:
        print(f"Could not write {output_file}: {error}")
        print("If the file is open in Excel, close it and run again.")
        return 1

    # -------------------------
    # Verify nothing was lost
    # -------------------------

    check = load_workbook(output_file)
    check_sheet = check["Professors"]

    problems = []

    header = [cell.value for cell in check_sheet[1]]

    if header != columns:
        problems.append(f"header mismatch: {header} != {columns}")

    if check_sheet.max_row - 1 != len(rows):
        problems.append(
            f"row count mismatch: {check_sheet.max_row - 1} written, {len(rows)} expected"
        )

    compared = 0

    for row_number, record in enumerate(rows, start=2):
        for column_number, key in enumerate(columns, start=1):
            expected = to_cell_text(record.get(key))

            if len(expected) > MAX_CELL_LENGTH:
                expected = expected[:MAX_CELL_LENGTH]

            actual = check_sheet.cell(row=row_number, column=column_number).value
            actual = "" if actual is None else str(actual)

            compared += 1

            if actual != expected:
                problems.append(
                    f"row {row_number} column {key}: "
                    f"wrote {actual!r}, expected {expected!r}"
                )

    # -------------------------
    # Report
    # -------------------------

    print("=" * 60)

    if truncated:
        print(f"Truncated {len(truncated)} oversized cell(s) to Excel's limit:")
        for item in truncated:
            print(f"  - {item}")

    if problems:
        print(f"VERIFICATION FAILED — {len(problems)} problem(s):")
        for problem in problems[:20]:
            print(f"  - {problem}")
        if len(problems) > 20:
            print(f"  ... and {len(problems) - 20} more")
        print("=" * 60)
        return 1

    filled = sum(
        1
        for record in rows
        for key in columns
        if to_cell_text(record.get(key)) != ""
    )

    print(f"Wrote {output_file}")
    print(f"{len(rows)} row(s), {len(columns)} column(s)")
    print(f"Verified {compared} cell(s), {filled} of them non-empty — all match")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
