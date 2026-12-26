"""Packs the till inbox function into infra/build/till_inbox.zip for AWS Lambda.

The same code always gives exactly the same file, so Terraform only updates the function
when something in it really changed.
"""

import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

TOP = Path(__file__).resolve().parents[1]
CODE = TOP / "ingestion" / "src"
OUTPUT = TOP / "infra" / "build" / "till_inbox.zip"
# boto3 is left out because Lambda has its own. tzdata makes sure UK time is known.
PACKAGES = ["pydantic", "tzdata"]
# Everything the function imports from our own code. "make test-lambda" fails if one is missing.
FILES = [
    "__init__.py",
    "alerts.py",
    "core/__init__.py",
    "core/checking.py",
    "core/logs.py",
    "core/manifest.py",
    "core/raw_writer.py",
    "core/windows.py",
    "lambdas/__init__.py",
    "lambdas/till_inbox.py",
    "sources/__init__.py",
    "sources/epos.py",
]


def install_packages(folder: Path) -> None:
    """Use the exact versions in uv.lock, built for Lambda's version of Linux."""
    export = ["uv", "export", "--frozen", "--no-hashes", "--no-emit-workspace", "--quiet"]
    versions = subprocess.run(export, cwd=TOP, check=True, capture_output=True, text=True).stdout
    limits = folder / "versions.txt"
    limits.write_text(versions)
    install = ["uv", "pip", "install", "--quiet", "--target", str(folder / "code")]
    install += ["--python-platform", "x86_64-manylinux_2_28", "--python-version", "3.12"]
    install += ["--only-binary", ":all:", "--constraint", str(limits), *PACKAGES]
    subprocess.run(install, cwd=folder, check=True)


def main() -> None:
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        install_packages(folder)
        code = folder / "code"
        for file in FILES:
            target = code / "acme_ingestion" / file
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(CODE / "acme_ingestion" / file, target)
        OUTPUT.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as package:
            for path in sorted(code.rglob("*")):
                relative = path.relative_to(code)
                # These record when and where they were installed, so they always differ.
                unwanted = {"__pycache__", "bin"} & set(relative.parts)
                if path.is_dir() or unwanted or path.name in {"RECORD", "INSTALLER", ".lock"}:
                    continue
                entry = zipfile.ZipInfo(relative.as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
                entry.external_attr = 0o644 << 16
                entry.compress_type = zipfile.ZIP_DEFLATED
                package.writestr(entry, path.read_bytes())
    print(f"{OUTPUT.relative_to(TOP)}: {OUTPUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
