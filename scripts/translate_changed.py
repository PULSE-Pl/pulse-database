import re
import subprocess
import sys
from pathlib import Path

DEFAULT_LANGS = ["ru", "ja", "ko", "zh", "ar", "de", "fr", "es", "pt"]

TRANSLATED_PATTERN = re.compile(r"\.(ru|ja|ko|zh|ar|de|fr|es|pt)\.md$", re.IGNORECASE)


def get_changed_md_files() -> list[Path]:
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )

    files: list[Path] = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        rel_path = line[3:].strip().strip('"')
        if " -> " in rel_path:
            rel_path = rel_path.split(" -> ", 1)[1].strip('"')

        path = Path(rel_path)
        if (
            path.suffix.lower() == ".md"
            and path.exists()
            and not TRANSLATED_PATTERN.search(path.name)
        ):
            files.append(path)

    return files


def main():
    langs = sys.argv[1:] if len(sys.argv) > 1 else DEFAULT_LANGS
    changed = get_changed_md_files()

    if not changed:
        print("[INFO] New or changed .md-files not found.")
        return

    print(f"[INFO] Files for translation found: {len(changed)}")
    for f in changed:
        print(f"  - {f}")

    for f in changed:
        print(f"\n[RUN] Translation {f} -> {', '.join(langs)}")
        subprocess.run(
            [sys.executable, "scripts/translate.py", str(f), "--langs", *langs],
            check=True,
        )


if __name__ == "__main__":
    main()