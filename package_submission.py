"""Create output.zip with exactly the 50 graded JSON files."""

import os
import zipfile

from main import BASE_DIR, CASE_IDS, OUTPUT_DIR
from validate_submission import validate_submission


def main():
    validate_submission(require_zip=False)
    destination = BASE_DIR / "output.zip"
    temporary = BASE_DIR / "output.zip.tmp"

    with zipfile.ZipFile(
        str(temporary), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for case_id in CASE_IDS:
            filename = "{}.json".format(case_id)
            archive.write(str(OUTPUT_DIR / filename), arcname="output/{}".format(filename))

    os.replace(str(temporary), str(destination))
    validate_submission(require_zip=True)
    print("Created {} with exactly 50 JSON files".format(destination))
    print("Upload this exact ZIP; do not manually compress the output/ folder.")


if __name__ == "__main__":
    main()
