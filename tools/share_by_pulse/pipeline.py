from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

TARGET_LANGS = ["ru", "ja", "ko", "zh", "ar", "de", "fr", "es", "pt"]
EXCLUDED_DIRS = {
    ".git",
    ".github",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "overrides",
    "site",
    "tools",
}
LANG_SUFFIXES = tuple(f".{lang}.md" for lang in TARGET_LANGS)

LogCallback = Callable[[str], None]


class PipelineError(RuntimeError):
    pass


class SharePulsePipeline:
    def __init__(self, repo_root: Path, log: LogCallback) -> None:
        self.repo_root = repo_root.resolve()
        self.log = log
        self.cache_path = self.repo_root / "tools" / "share_by_pulse" / ".cache_sha256.json"
        self.glossary_path = self.repo_root / "scripts" / "glossary.json"
        self.translate_script = self.repo_root / "scripts" / "translate.py"

    def _python_cmd(self) -> list[str]:
        if not getattr(sys, "frozen", False):
            return [sys.executable]

        candidates = [
            self.repo_root / ".venv" / "Scripts" / "python.exe",
            self.repo_root / "venv" / "Scripts" / "python.exe",
            Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python315" / "python.exe",
            Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python314" / "python.exe",
            Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python313" / "python.exe",
            Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python312" / "python.exe",
            Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python311" / "python.exe",
        ]
        for candidate in candidates:
            if candidate.exists():
                return [str(candidate)]

        for cmd_name in ("python", "python3", "py"):
            found = shutil.which(cmd_name)
            if found:
                if cmd_name == "py":
                    return [found, "-3"]
                return [found]

        raise PipelineError("Python executable not found for running scripts/translate.py.")

    def _run(self, args: list[str], stop_event=None) -> str:
        self.log(f"$ {' '.join(args)}")
        proc = subprocess.Popen(
            args,
            cwd=self.repo_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            clean = line.rstrip("\r\n")
            lines.append(clean)
            self.log(clean)
            if stop_event is not None and stop_event.is_set():
                proc.terminate()
                proc.wait(timeout=5)
                raise PipelineError("Operation stopped by user.")
        rc = proc.wait()
        if rc != 0:
            raise PipelineError(f"Command exited with code {rc}: {' '.join(args)}")
        return "\n".join(lines)

    def _sha256_file(self, path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def _load_cache(self) -> dict[str, str]:
        if not self.cache_path.exists():
            return {}
        return json.loads(self.cache_path.read_text(encoding="utf-8"))

    def _save_cache(self, cache: dict[str, str]) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(cache, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def discover_source_md(self) -> list[Path]:
        sources: list[Path] = []
        for path in self.repo_root.rglob("*.md"):
            rel_parts = set(path.relative_to(self.repo_root).parts[:-1])
            if rel_parts & EXCLUDED_DIRS:
                continue
            name_lower = path.name.lower()
            if any(name_lower.endswith(suf) for suf in LANG_SUFFIXES):
                continue
            sources.append(path)
        return sorted(sources)

    def download(self, stop_event=None) -> None:
        self.log("[DOWNLOAD] Checking working tree...")
        status = self._run(["git", "status", "--porcelain"], stop_event)
        if status.strip():
            raise PipelineError(
                "Working tree has uncommitted changes. Run Upload or clean the tree first."
            )
        self._run(["git", "fetch", "origin"], stop_event)
        self._run(["git", "pull", "--ff-only"], stop_event)
        self.log("[DOWNLOAD] Synchronization complete.")

    def translate(self, stop_event=None) -> list[Path]:
        if not self.translate_script.exists():
            raise PipelineError(f"Translation script not found: {self.translate_script}")

        python_cmd = self._python_cmd()
        glossary_hash = (
            self._sha256_file(self.glossary_path) if self.glossary_path.exists() else "none"
        )
        cache = self._load_cache()
        sources = self.discover_source_md()
        self.log(f"[TRANSLATE] Found source .md files: {len(sources)}")

        updated_files: list[Path] = []
        for src in sources:
            if stop_event is not None and stop_event.is_set():
                raise PipelineError("Operation stopped by user.")

            rel = src.relative_to(self.repo_root).as_posix()
            digest = f"{self._sha256_file(src)}:{glossary_hash}"

            missing_langs = [
                lang
                for lang in TARGET_LANGS
                if not src.with_name(f"{src.stem}.{lang}.md").exists()
            ]
            needs_translate = cache.get(rel) != digest or bool(missing_langs)

            if not needs_translate:
                self.log(f"[SKIP] {rel} — up to date for all 9 target languages.")
                continue

            langs_to_run = TARGET_LANGS if cache.get(rel) != digest else missing_langs
            self.log(f"[RUN] {rel} -> {', '.join(langs_to_run)}")
            self._run(
                [
                    *python_cmd,
                    str(self.translate_script),
                    str(src),
                    "--langs",
                    *langs_to_run,
                ],
                stop_event,
            )

            for lang in langs_to_run:
                out_file = src.with_name(f"{src.stem}.{lang}.md")
                if not out_file.exists() or out_file.stat().st_size == 0:
                    raise PipelineError(f"Translation missing or empty: {out_file}")
                updated_files.append(out_file)

            cache[rel] = digest
            self._save_cache(cache)

        self.log(f"[TRANSLATE] Done. Updated translations: {len(updated_files)}")
        return updated_files

    def upload(self, stop_event=None) -> None:
        self.log("[UPLOAD] Staging translated files...")
        patterns = [f"*{suf}" for suf in LANG_SUFFIXES]
        self._run(["git", "add", "--", *patterns], stop_event)

        staged = self._run(["git", "diff", "--cached", "--name-only"], stop_event)
        if not staged.strip():
            self.log("[UPLOAD] No new or modified translations to upload.")
            return

        self._run(
            ["git", "commit", "-m", "chore(i18n): sync translations via Share by P.U.L.S.E."],
            stop_event,
        )
        self._run(["git", "push"], stop_event)
        self.log("[UPLOAD] Pushed to GitHub. Check the Actions tab.")