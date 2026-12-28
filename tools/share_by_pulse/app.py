from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext

from pipeline import PipelineError, SharePulsePipeline


def default_repo_root() -> Path:
    here = Path(__file__).resolve()
    candidate = here.parents[2]
    if (candidate / ".git").exists():
        return candidate
    return Path.cwd()


class ShareByPulseApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Share by P.U.L.S.E.")
        self.geometry("860x560")
        self.minsize(720, 440)

        self.repo_var = tk.StringVar(value=str(default_repo_root()))
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.translated_done = False

        self._build_ui()
        self.after(100, self._flush_logs)

    def _build_ui(self) -> None:
        top = tk.Frame(self, padx=12, pady=10)
        top.pack(fill=tk.X)

        tk.Label(top, text="Repository:").pack(side=tk.LEFT)
        tk.Entry(top, textvariable=self.repo_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        tk.Button(top, text="Browse...", command=self._pick_repo).pack(side=tk.LEFT)

        controls = tk.Frame(self, padx=12, pady=6)
        controls.pack(fill=tk.X)

        self.btn_download = tk.Button(
            controls, text="1. Download", width=18, height=2, command=lambda: self._start("download")
        )
        self.btn_translate = tk.Button(
            controls, text="2. Translate", width=18, height=2, command=lambda: self._start("translate")
        )
        self.btn_upload = tk.Button(
            controls, text="3. Upload", width=18, height=2, command=lambda: self._start("upload")
        )
        self.btn_stop = tk.Button(
            controls, text="Stop", width=12, height=2, state=tk.DISABLED, command=self._stop
        )

        self.btn_download.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_translate.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_upload.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_stop.pack(side=tk.RIGHT)

        self.status_var = tk.StringVar(value="Ready to run pipeline (10 languages).")
        tk.Label(self, textvariable=self.status_var, anchor="w", padx=12, pady=4).pack(fill=tk.X)

        self.log_box = scrolledtext.ScrolledText(self, state=tk.DISABLED, font=("Consolas", 10))
        self.log_box.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))

    def _pick_repo(self) -> None:
        selected = filedialog.askdirectory(initialdir=self.repo_var.get() or "D:\\")
        if selected:
            self.repo_var.set(selected)

    def _log(self, msg: str) -> None:
        self.log_queue.put(msg)

    def _flush_logs(self) -> None:
        while not self.log_queue.empty():
            msg = self.log_queue.get_nowait()
            self.log_box.configure(state=tk.NORMAL)
            self.log_box.insert(tk.END, msg + "\n")
            self.log_box.see(tk.END)
            self.log_box.configure(state=tk.DISABLED)
        self.after(100, self._flush_logs)

    def _set_busy(self, busy: bool) -> None:
        state = tk.DISABLED if busy else tk.NORMAL
        self.btn_download.configure(state=state)
        self.btn_translate.configure(state=state)
        self.btn_upload.configure(state=state)
        self.btn_stop.configure(state=tk.NORMAL if busy else tk.DISABLED)

    def _stop(self) -> None:
        self.stop_event.set()
        self.status_var.set("Stopping process...")

    def _start(self, step: str) -> None:
        repo = Path(self.repo_var.get()).expanduser()
        if not (repo / ".git").exists():
            messagebox.showerror("Error", "Selected folder is not a Git repository.")
            return

        if step == "upload" and not self.translated_done:
            ok = messagebox.askyesno(
                "Strict Pipeline",
                "Translate has not run in this session. Upload existing translations anyway?",
            )
            if not ok:
                return

        self.stop_event.clear()
        self._set_busy(True)
        self.status_var.set(f"Running step: {step.upper()}...")

        def runner() -> None:
            pipeline = SharePulsePipeline(repo, self._log)
            try:
                if step == "download":
                    pipeline.download(self.stop_event)
                elif step == "translate":
                    pipeline.translate(self.stop_event)
                    self.translated_done = True
                elif step == "upload":
                    pipeline.upload(self.stop_event)
                    self.translated_done = False
                self.after(0, lambda: self.status_var.set(f"Step {step.upper()} completed."))
            except PipelineError as exc:
                self._log(f"[ERROR] {exc}")
                self.after(0, lambda: self.status_var.set("Stopped with error."))
                self.after(0, lambda e=str(exc): messagebox.showerror("Share by P.U.L.S.E.", e))
            finally:
                self.after(0, lambda: self._set_busy(False))

        self.worker = threading.Thread(target=runner, daemon=True)
        self.worker.start()


if __name__ == "__main__":
    ShareByPulseApp().mainloop()