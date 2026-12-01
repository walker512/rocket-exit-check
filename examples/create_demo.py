"""Write two intentionally synthetic authorized-export lookalikes."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import argparse

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("output", type=Path)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)

for name, incomplete in (("demo-clean.zip", False), ("demo-review.zip", True)):
    files = {
        "site/package.json": '{"name":"synthetic-site","scripts":{"build":"vite build"}}',
        "site/.env.example": "PUBLIC_API_BASE=placeholder\n",
        "site/src/index.js": "const endpoint = process.env.PUBLIC_API_BASE;\n",
    }
    if incomplete:
        files["site/src/index.js"] += "const mailbox = process.env.CONTACT_MAILBOX;\n"
        files["site/.env.local"] = "INTERNAL_PLACEHOLDER=synthetic-not-a-real-secret\n"
    else:
        files["site/package-lock.json"] = '{"name":"synthetic-site","lockfileVersion":3,"packages":{}}'
    with ZipFile(args.output / name, "x", compression=ZIP_DEFLATED) as z:
        for path, body in files.items():
            z.writestr(path, body)
