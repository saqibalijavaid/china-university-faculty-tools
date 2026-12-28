import requests
from bs4 import BeautifulSoup, ParserRejectedMarkup
import json
import os
import re
import shutil
import sys
import tempfile
import time

# CJK Unified Ideographs, used to tell a real Chinese name from an English page title
CHINESE_CHARACTERS = re.compile(r"[一-鿿]")

USAGE = "Usage: python extractor.py <ids_file> [output_file] [--refresh]"

# ZJU's robots.txt disallows crawling this profile, even on refresh.
DISALLOWED_IDS = {"0091227"}

flags = [arg for arg in sys.argv[1:] if arg.startswith("--")]
positional = [arg for arg in sys.argv[1:] if not arg.startswith("--")]

unknown = [flag for flag in flags if flag != "--refresh"]

if unknown or len(positional) not in (1, 2):
    if unknown:
        print(f"Unknown option: {unknown[0]}", file=sys.stderr)
    print(USAGE, file=sys.stderr)
    sys.exit(2)

# Re-scrape professors already saved, instead of skipping them
refresh = "--refresh" in flags

ids_file = positional[0]

output_file = positional[1] if len(positional) == 2 else "results.json"

# Reading the umask requires setting it, so put it straight back
current_umask = os.umask(0)
os.umask(current_umask)


# -------------------------
# Load what is already saved
# -------------------------

results = []

if os.path.exists(output_file):
    try:
        with open(output_file, "r", encoding="utf-8") as f:
            loaded = json.load(f)
    except (json.JSONDecodeError, OSError) as error:
        loaded = None
        print(f"Could not read {output_file}: {error}")

    if isinstance(loaded, list):
        results = loaded
        print(f"Loaded {len(results)} existing record(s) from {output_file}")

    elif os.path.getsize(output_file) == 0:
        # Nothing to preserve, and a backup of an empty file helps no one
        print(f"{output_file} is empty; starting a new file")

    else:
        # Never silently overwrite a file we could not understand
        backup_file = output_file + ".bak"

        if os.path.exists(backup_file) and os.path.getsize(backup_file) > 0:
            print(
                f"{output_file} is unreadable, and {backup_file} already holds "
                f"an earlier copy. Move {backup_file} aside first so it is not lost."
            )
            exit(1)

        shutil.copyfile(output_file, backup_file)
        print(f"{output_file} is not a JSON list; backed it up to {backup_file}")

# Collapse any duplicate IDs left by older runs, keeping the newest copy
deduped = []
index_by_id = {}

for item in results:
    if not isinstance(item, dict) or "id" not in item:
        continue

    position = index_by_id.get(item["id"])

    if position is None:
        index_by_id[item["id"]] = len(deduped)
        deduped.append(item)
    else:
        deduped[position] = item

if len(deduped) != len(results):
    print(f"Removed {len(results) - len(deduped)} duplicate record(s)")

results = deduped


def save_results():
    """Write everything collected so far, so a crash never loses the batch.

    Written to a temporary file first and then moved into place. Opening the
    real file with "w" would empty it before the new contents were written,
    and a crash in that window would destroy every record collected so far.
    os.replace is atomic, so the file on disk is always a complete copy of
    either the previous save or this one.
    """
    directory = os.path.dirname(os.path.abspath(output_file))

    handle, temporary_file = tempfile.mkstemp(
        dir=directory,
        prefix=os.path.basename(output_file) + ".",
        suffix=".tmp",
    )

    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
            f.flush()

            # Push it out of the OS buffer, so a power loss cannot leave the
            # renamed file empty
            os.fsync(f.fileno())

        # mkstemp creates the file readable only by its owner, so carry over
        # the permissions the results file already had
        if os.path.exists(output_file):
            os.chmod(temporary_file, os.stat(output_file).st_mode & 0o777)
        else:
            os.chmod(temporary_file, 0o666 & ~current_umask)

        os.replace(temporary_file, output_file)
    except BaseException:
        if os.path.exists(temporary_file):
            os.remove(temporary_file)
        raise


def store(record):
    """Save the latest result, preserving a successful profile on failure."""
    position = index_by_id.get(record["id"])

    if position is None:
        index_by_id[record["id"]] = len(results)
        results.append(record)
    elif "error" in record and "error" not in results[position]:
        print("Keeping the saved profile.")
        return
    else:
        results[position] = record

    save_results()


with open(ids_file, "r", encoding="utf-8") as f:
    professor_ids = [
        line.strip()
        for line in f
        if line.strip()
    ]

skipped_saved = 0
skipped_excluded = 0
fetched = 0
failed_attempts = 0

for index, professor_id in enumerate(professor_ids):

    if professor_id in DISALLOWED_IDS:
        print(f"Skipping {professor_id} (robots.txt asks crawlers not to fetch it)")
        skipped_excluded += 1
        continue

    # Already saved and not a failed attempt, so there is nothing to fetch.
    # Failed entries are always retried; --refresh re-fetches everything.
    position = index_by_id.get(professor_id)

    if (
        not refresh
        and position is not None
        and "error" not in results[position]
    ):
        print(f"Skipping {professor_id} (already saved)")
        skipped_saved += 1
        continue

    # Be polite to the server between requests
    if fetched > 0:
        time.sleep(1)

    fetched += 1

    url = f"https://person.zju.edu.cn/en/{professor_id}"

    failure = None
    failure_prefix = ""
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        profile_top = soup.select_one(".personal_top")
        if not profile_top:
            failure = "Profile header not found"
    except requests.RequestException as error:
        failure = str(error)
        failure_prefix = "Failed to fetch: "
    except ParserRejectedMarkup as error:
        failure = f"Failed to parse: {error}"

    if failure is not None:
        failed_attempts += 1
        print("=" * 60)
        print(f"ID: {professor_id}")
        print(f"{failure_prefix}{failure}")
        store({"id": professor_id, "url": url, "error": failure})
        print()
        continue

    # -------------------------
    # Profile header
    # -------------------------

    name_element = profile_top.select_one(".personal_name")

    name_text = (
        name_element.find(string=True, recursive=False)
        if name_element
        else None
    )

    name = name_text.strip() if name_text else None

    # The page title often carries the Chinese name, which the header does not:
    # "宗鑫-Zhejiang University Personal homepage"
    #
    # Plenty of profiles put something else there though — the English name, a lab
    # name, or "Prof. X's homepage" — so only accept it when it actually contains
    # Chinese characters. Otherwise the field would be wrong more often than right.
    chinese_name = None

    if soup.title:
        title_text = soup.title.get_text(strip=True).split("-")[0].strip()

        if CHINESE_CHARACTERS.search(title_text):
            chinese_name = title_text

    degree_element = (
        name_element.select_one("small") if name_element else None
    )

    degree = degree_element.get_text(" ", strip=True) if degree_element else None

    position_element = (
        name_element.select_one(".zc") if name_element else None
    )

    positions = []

    if position_element:
        positions = [
            span.get_text(" ", strip=True)
            for span in position_element.select("span")
            if span.get_text(" ", strip=True) != "|"
        ]

    department_element = profile_top.select_one(".collegeName a")

    department = (
        department_element.get_text(" ", strip=True)
        if department_element
        else None
    )

    # -------------------------
    # Email
    # -------------------------

    email_element = soup.select_one("li.email")

    email = None

    if email_element:
        email_text = email_element.get_text(" ", strip=True)

        # Remove the label
        email_text = email_text.replace("E-mail", "").strip()

        if email_text:
            email = email_text

    # -------------------------
    # Contact information
    # -------------------------

    address_element = soup.select_one("li.address")

    address = None

    if address_element:
        text = address_element.get_text(" ", strip=True)
        address = text.replace("Address", "", 1).strip()

    # -------------------------
    # Research
    # -------------------------

    research = []

    research_section = soup.select_one("li.yjfx")

    if research_section:
        for text in research_section.stripped_strings:
            text = text.strip("·• \t\n")
            if text and text.lower() != "research":
                research.append(text)

    # -------------------------
    # Tabs
    # -------------------------

    tabs = []

    for tab in soup.select("#tab_nav li"):
        tab_name = tab.get_text(" ", strip=True)

        if tab_name:
            tabs.append(tab_name)

    # -------------------------
    # Collect
    # -------------------------

    store({
        "id": professor_id,
        "url": url,
        "name": name,
        "chinese_name": chinese_name,
        "degree": degree,
        "positions": positions,
        "department": department,
        "email": email,
        "address": address,
        "research": research,
        "tabs": tabs,
    })

    # -------------------------
    # Output
    # -------------------------

    print("=" * 60)
    print(f"PROFESSOR {index + 1} of {len(professor_ids)}")
    print("=" * 60)

    print(f"ID: {professor_id}")
    print(f"URL: {url}")
    print(f"Name: {name}")
    print(f"Chinese name: {chinese_name}")
    print(f"Degree: {degree}")
    print(f"Positions: {', '.join(positions)}")
    print(f"Department: {department}")
    print(f"Email: {email}")
    print(f"Address: {address}")

    print("Research:")

    if research:
        for item in research:
            print(f"  - {item}")
    else:
        print("  - None")

    print("Tabs:")

    if tabs:
        for tab in tabs:
            print(f"  - {tab}")
    else:
        print("  - None")

    print()
    print("Tab contents are not included in the extracted HTML.")
    print("Open the URL above and manually review these tabs.")
    print()


# -------------------------
# Summary
# -------------------------

save_results()

succeeded = len([item for item in results if "error" not in item])
failed = len(results) - succeeded

print("=" * 60)
print(
    f"Fetched {fetched}, {failed_attempts} failed this run, "
    f"skipped {skipped_saved} already saved, {skipped_excluded} excluded"
)
print(f"{output_file} now holds {succeeded} professor(s), {failed} failed")
print("=" * 60)
