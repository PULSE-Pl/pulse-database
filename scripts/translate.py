import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "qwen3.8:27b"  # Replace with the exact name from `ollama list` if different

LANG_NAMES = {
    "ru": "Russian",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Simplified Chinese",
    "ar": "Arabic",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "pt": "Portuguese",
}


def load_glossary(repo_root: Path) -> str:
    path = repo_root / "scripts" / "glossary.json"
    if not path.exists():
        return ""
    data = json.loads(path.read_text(encoding="utf-8"))
    return json.dumps(data, ensure_ascii=False, indent=2)


def translate_markdown(text: str, target_locale: str, glossary_json: str) -> str:
    lang_name = LANG_NAMES[target_locale]
    system_prompt = (
        "You are a senior civil and linear infrastructure engineering translator. "
        f"Translate the Markdown document from English into {lang_name} ({target_locale}). "
        "Rules:\n"
        "1. Preserve ALL Markdown formatting: headings, tables, links, code blocks, emojis, bullet lists.\n"
        "2. Do NOT translate URLs, file paths, or terms listed in do_not_translate.\n"
        "3. Keep engineering tone clear, neutral, and accurate.\n"
        "4. Output ONLY the translated Markdown without commentary or ``` fences around the whole file.\n"
    )
    if glossary_json:
        system_prompt += f"\nTerminology glossary (JSON):\n{glossary_json}\n"

    payload = {
        "model": MODEL_NAME,
        "stream": False,
        "options": {"temperature": 0.2},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
    }

    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Failed to reach Ollama at {OLLAMA_URL}. "
            "Make sure Ollama is running."
        ) from exc

    return body["message"]["content"].strip() + "\n"


def make_output_path(source_path: Path, locale: str) -> Path:
    # Example: README.md -> README.ru.md; index.md -> index.ru.md
    if source_path.name.endswith(".md"):
        stem = source_path.name[:-3]
        return source_path.with_name(f"{stem}.{locale}.md")
    return source_path.with_name(f"{source_path.name}.{locale}.md")


def main() -> int:
    parser = argparse.ArgumentParser(description="Translate Markdown files via local Ollama.")
    parser.add_argument("files", nargs="+", help="Paths to source .md files (e.g. README.md)")
    parser.add_argument(
        "--langs",
        nargs="+",
        default=["ru"],
        choices=list(LANG_NAMES.keys()),
        help="Target language codes",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent

    for raw_file in args.files:
        src = (repo_root / raw_file).resolve()
        if not src.exists():
            print(f"[ERROR] File not found: {src}", file=sys.stderr)
            return 1

        source_text = src.read_text(encoding="utf-8")
        glossary_json = load_glossary(repo_root)

        for locale in args.langs:
            out_path = make_output_path(src, locale)
            print(f"[TRANSLATE] {src.name} -> {out_path.name} ({locale})...")
            translated = translate_markdown(source_text, locale, glossary_json)
            out_path.write_text(translated, encoding="utf-8")
            print(f"[DONE] Saved {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())