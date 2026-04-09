import csv
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

from benchmark_runner import BenchmarkConfig, BenchmarkRunner
from ollama_client import OllamaClient, OllamaClientError

FALLBACK_OLLAMA_ENDPOINT = "http://100.91.161.122:11434"
LOCAL_OLLAMA_ENDPOINTS = {
    "http://localhost:11434",
    "https://localhost:11434",
    "http://127.0.0.1:11434",
    "https://127.0.0.1:11434",
}


class BenchmarkApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Ollama Model Benchmark")
        self.geometry("1200x760")
        self.minsize(980, 640)

        self.events: "queue.Queue[Dict]" = queue.Queue()
        self.worker_thread: Optional[threading.Thread] = None
        self.cancel_event = threading.Event()
        self.last_result_data: Optional[Dict] = None

        self._build_ui()
        self.after(150, self._drain_events)

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=10)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Ollama endpoint").grid(row=0, column=0, sticky="w")
        self.endpoint_var = tk.StringVar(value="http://localhost:11434")
        self.endpoint_entry = ttk.Entry(top, textvariable=self.endpoint_var, width=38)
        self.endpoint_entry.grid(row=0, column=1, padx=8, sticky="we")

        self.refresh_btn = ttk.Button(top, text="Refresh models", command=self.refresh_models)
        self.refresh_btn.grid(row=0, column=2, padx=6)

        self.start_btn = ttk.Button(top, text="Start benchmark", command=self.start_benchmark)
        self.start_btn.grid(row=0, column=3, padx=6)

        self.stop_btn = ttk.Button(top, text="Stop", command=self.stop_benchmark, state=tk.DISABLED)
        self.stop_btn.grid(row=0, column=4, padx=6)

        self.export_btn = ttk.Button(top, text="Export CSV", command=self.export_csv, state=tk.DISABLED)
        self.export_btn.grid(row=0, column=5, padx=6)

        top.columnconfigure(1, weight=1)

        body = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        left = ttk.Frame(body, padding=8)
        right = ttk.Frame(body, padding=8)
        body.add(left, weight=1)
        body.add(right, weight=3)

        ttk.Label(left, text="Models (multi-select)").pack(anchor="w")
        model_frame = ttk.Frame(left)
        model_frame.pack(fill=tk.BOTH, expand=True, pady=(4, 10))

        self.model_listbox = tk.Listbox(model_frame, selectmode=tk.EXTENDED, exportselection=False)
        self.model_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        model_scroll = ttk.Scrollbar(model_frame, orient=tk.VERTICAL, command=self.model_listbox.yview)
        model_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.model_listbox.config(yscrollcommand=model_scroll.set)

        ttk.Label(left, text="Prompt").pack(anchor="w")
        self.prompt_text = tk.Text(left, height=7, wrap="word")
        self.prompt_text.insert("1.0", "Explain in simple words what makes a language model fast.")
        self.prompt_text.pack(fill=tk.X, pady=(4, 10))

        cfg = ttk.LabelFrame(left, text="Benchmark settings", padding=8)
        cfg.pack(fill=tk.X)

        self.runs_var = tk.StringVar(value="3")
        self.num_predict_var = tk.StringVar(value="120")
        self.seed_var = tk.StringVar(value="42")
        self.timeout_var = tk.StringVar(value="180")
        self.hw_interval_var = tk.StringVar(value="0.5")
        self.collect_hw_var = tk.BooleanVar(value=True)

        self._row_entry(cfg, 0, "Runs/model", self.runs_var)
        self._row_entry(cfg, 1, "num_predict", self.num_predict_var)
        self._row_entry(cfg, 2, "Seed", self.seed_var)
        self._row_entry(cfg, 3, "HTTP timeout (s)", self.timeout_var)
        self._row_entry(cfg, 4, "HW poll (s)", self.hw_interval_var)

        ttk.Checkbutton(cfg, text="Collect hardware metrics (CPU/RAM/GPU)", variable=self.collect_hw_var).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(6, 0)
        )

        ttk.Label(right, text="Results").pack(anchor="w")
        columns = (
            "rank",
            "model",
            "runs_ok",
            "runs_failed",
            "avg_tps",
            "avg_cpu",
            "peak_ram",
            "peak_gpu",
            "std_tps",
            "avg_total",
            "avg_load",
            "avg_gpu",
        )
        style = ttk.Style(self)
        style.configure("Benchmark.Treeview", rowheight=32)

        self.tree = ttk.Treeview(right, style="Benchmark.Treeview", columns=columns, show="headings", height=20)
        headings = {
            "rank": "#",
            "model": "Model",
            "runs_ok": "OK",
            "runs_failed": "Fail",
            "avg_tps": "Avg tok/s",
            "avg_cpu": "Avg CPU %",
            "peak_ram": "Peak RAM MB",
            "peak_gpu": "Peak GPU %",
            "std_tps": "Std tok/s",
            "avg_total": "Avg total s",
            "avg_load": "Avg load s",
            "avg_gpu": "Avg GPU %",
        }
        widths = {
            "rank": 40,
            "model": 170,
            "runs_ok": 45,
            "runs_failed": 45,
            "avg_tps": 85,
            "avg_cpu": 85,
            "peak_ram": 95,
            "peak_gpu": 85,
            "std_tps": 85,
            "avg_total": 90,
            "avg_load": 90,
            "avg_gpu": 85,
        }
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="center")

        self.tree.tag_configure("perf_fast", background="#d6f5d6")
        self.tree.tag_configure("perf_medium", background="#fff4cc")
        self.tree.tag_configure("perf_slow", background="#ffe0cc")
        self.tree.tag_configure("perf_fail", background="#ffd6d6")

        tree_scroll_x = ttk.Scrollbar(right, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(xscrollcommand=tree_scroll_x.set)

        self.tree.pack(fill=tk.BOTH, expand=True, pady=(4, 2))
        tree_scroll_x.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(right, text="Quick chart (Avg tok/s)").pack(anchor="w")
        self.chart_canvas = tk.Canvas(right, height=170, highlightthickness=1, highlightbackground="#bcbcbc")
        self.chart_canvas.pack(fill=tk.X, pady=(0, 8))

        self.status_var = tk.StringVar(value="Ready")
        self.hw_var = tk.StringVar(value="HW: idle")
        ttk.Label(right, textvariable=self.status_var).pack(anchor="w")
        ttk.Label(right, textvariable=self.hw_var).pack(anchor="w")

    def _row_entry(self, parent: ttk.LabelFrame, row: int, label: str, var: tk.StringVar) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
        ttk.Entry(parent, textvariable=var, width=12).grid(row=row, column=1, sticky="e", pady=2)

    def _is_local_endpoint(self, endpoint: str) -> bool:
        return endpoint.lower().rstrip("/") in LOCAL_OLLAMA_ENDPOINTS

    def _fetch_models(self, endpoint: str, timeout: float) -> tuple[List[str], str]:
        client = OllamaClient(endpoint, timeout=timeout)
        try:
            models = client.list_models()
        except OllamaClientError:
            models = []

        if models:
            return models, endpoint

        if self._is_local_endpoint(endpoint):
            fallback = FALLBACK_OLLAMA_ENDPOINT
            try:
                models = OllamaClient(fallback, timeout=timeout).list_models()
            except OllamaClientError:
                models = []
            if models:
                self.status_var.set(f"Using fallback endpoint {fallback}")
                self.endpoint_var.set(fallback)
                return models, fallback

        return models, endpoint

    def _resolve_endpoint(self, endpoint: str, timeout: float) -> str:
        if not self._is_local_endpoint(endpoint):
            return endpoint

        try:
            OllamaClient(endpoint, timeout=timeout).list_models()
            return endpoint
        except OllamaClientError:
            fallback = FALLBACK_OLLAMA_ENDPOINT
            try:
                OllamaClient(fallback, timeout=timeout).list_models()
            except OllamaClientError:
                return endpoint

            self.status_var.set(f"Using fallback endpoint {fallback}")
            self.endpoint_var.set(fallback)
            return fallback

    def _set_running(self, running: bool) -> None:
        self.start_btn.config(state=tk.DISABLED if running else tk.NORMAL)
        self.stop_btn.config(state=tk.NORMAL if running else tk.DISABLED)
        self.refresh_btn.config(state=tk.DISABLED if running else tk.NORMAL)
        self.endpoint_entry.config(state=tk.DISABLED if running else tk.NORMAL)
        if running:
            self.export_btn.config(state=tk.DISABLED)
        elif self.last_result_data and self.last_result_data.get("summaries"):
            self.export_btn.config(state=tk.NORMAL)

    def refresh_models(self) -> None:
        endpoint = self.endpoint_var.get().strip()
        if not endpoint:
            messagebox.showerror("Missing endpoint", "Please insert endpoint, e.g. http://localhost:11434")
            return

        models, used_endpoint = self._fetch_models(endpoint, timeout=30)
        if not models:
            messagebox.showerror("Connection error", f"Could not list models from {endpoint} or fallback endpoint.")
            return

        self.model_listbox.delete(0, tk.END)
        for model in models:
            self.model_listbox.insert(tk.END, model)
        self.status_var.set(f"Loaded {len(models)} models from {used_endpoint}")

    def _read_config(self) -> BenchmarkConfig:
        return BenchmarkConfig(
            prompt=self.prompt_text.get("1.0", tk.END).strip(),
            runs_per_model=int(self.runs_var.get().strip()),
            seed=int(self.seed_var.get().strip()),
            num_predict=int(self.num_predict_var.get().strip()),
            collect_hw=bool(self.collect_hw_var.get()),
            hw_interval_s=float(self.hw_interval_var.get().strip()),
        )

    def start_benchmark(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return

        endpoint = self.endpoint_var.get().strip()
        if not endpoint:
            messagebox.showerror("Missing endpoint", "Please insert endpoint URL")
            return

        selected = [self.model_listbox.get(i) for i in self.model_listbox.curselection()]
        if not selected:
            messagebox.showerror("No models selected", "Select at least one model")
            return

        try:
            config = self._read_config()
            timeout = float(self.timeout_var.get().strip())
            if config.runs_per_model <= 0 or config.num_predict <= 0:
                raise ValueError("Runs/model and num_predict must be > 0")
        except ValueError as exc:
            messagebox.showerror("Invalid settings", str(exc))
            return

        self._set_running(True)
        self.cancel_event.clear()
        self.last_result_data = None
        self.status_var.set("Benchmark started...")
        self.hw_var.set("HW: waiting samples")

        for row in self.tree.get_children():
            self.tree.delete(row)
        self._draw_quick_chart([])

        endpoint = self._resolve_endpoint(endpoint, timeout)

        def worker() -> None:
            client = OllamaClient(endpoint, timeout=timeout)
            runner = BenchmarkRunner(client)

            def on_progress(text: str) -> None:
                self.events.put({"type": "progress", "text": text})

            def on_hw(sample: Dict[str, Optional[float]]) -> None:
                self.events.put({"type": "hw", "sample": sample})

            try:
                data = runner.run(
                    models=selected,
                    config=config,
                    on_progress=on_progress,
                    on_hw_sample=on_hw,
                    should_cancel=self.cancel_event.is_set,
                )
                self.events.put({"type": "done", "data": data, "collect_hw": config.collect_hw})
            except Exception as exc:  # noqa: BLE001
                self.events.put({"type": "error", "error": str(exc)})

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()

    def export_csv(self) -> None:
        if not self.last_result_data:
            messagebox.showerror("No data", "Run a benchmark first")
            return

        summaries = self.last_result_data.get("summaries", [])
        runs = self.last_result_data.get("runs", [])
        if not summaries:
            messagebox.showerror("No data", "No benchmark summary available")
            return

        summary_path = filedialog.asksaveasfilename(
            title="Save benchmark summary CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile="ollama_benchmark_summary.csv",
        )
        if not summary_path:
            return

        base, ext = os.path.splitext(summary_path)
        if not ext:
            summary_path = summary_path + ".csv"
            base = summary_path[:-4]
        runs_path = f"{base}_runs.csv"

        try:
            with open(summary_path, "w", newline="", encoding="utf-8") as fsum:
                writer = csv.writer(fsum)
                writer.writerow(
                    [
                        "rank",
                        "model",
                        "runs_ok",
                        "runs_failed",
                        "avg_tokens_per_second",
                        "std_tokens_per_second",
                        "avg_total_duration_s",
                        "avg_load_duration_s",
                        "avg_cpu_percent",
                        "peak_ram_mb",
                        "avg_ram_mb",
                        "peak_gpu_percent",
                        "avg_gpu_percent",
                        "peak_gpu_mem_mb",
                    ]
                )
                for idx, s in enumerate(summaries, start=1):
                    writer.writerow(
                        [
                            idx,
                            s.model,
                            s.runs_ok,
                            s.runs_failed,
                            s.avg_tokens_per_second,
                            s.std_tokens_per_second,
                            s.avg_total_duration_s,
                            s.avg_load_duration_s,
                            s.avg_cpu_percent,
                            s.peak_ram_mb,
                            s.avg_ram_mb,
                            s.peak_gpu_percent,
                            s.avg_gpu_percent,
                            s.peak_gpu_mem_mb,
                        ]
                    )

            with open(runs_path, "w", newline="", encoding="utf-8") as fruns:
                writer = csv.writer(fruns)
                writer.writerow(
                    [
                        "model",
                        "run_index",
                        "error",
                        "tokens_per_second",
                        "total_duration_s",
                        "load_duration_s",
                        "prompt_eval_duration_s",
                        "eval_duration_s",
                        "prompt_eval_count",
                        "eval_count",
                        "avg_cpu_percent",
                        "peak_ram_mb",
                        "avg_ram_mb",
                        "peak_gpu_percent",
                        "avg_gpu_percent",
                        "peak_gpu_mem_mb",
                        "response_preview",
                    ]
                )
                for r in runs:
                    writer.writerow(
                        [
                            r.model,
                            r.run_index,
                            r.error,
                            r.tokens_per_second,
                            r.total_duration_s,
                            r.load_duration_s,
                            r.prompt_eval_duration_s,
                            r.eval_duration_s,
                            r.prompt_eval_count,
                            r.eval_count,
                            r.avg_cpu_percent,
                            r.peak_ram_mb,
                            r.avg_ram_mb,
                            r.peak_gpu_percent,
                            r.avg_gpu_percent,
                            r.peak_gpu_mem_mb,
                            r.response_preview,
                        ]
                    )
        except OSError as exc:
            messagebox.showerror("Export error", str(exc))
            return

        self.status_var.set(f"CSV exported: {os.path.basename(summary_path)} and {os.path.basename(runs_path)}")

    def stop_benchmark(self) -> None:
        if not self.worker_thread or not self.worker_thread.is_alive():
            return
        self.cancel_event.set()
        self.status_var.set("Stopping after current request...")

    def _fmt(self, value: Optional[float], digits: int = 2) -> str:
        if value is None:
            return "N/A"
        return f"{value:.{digits}f}"

    def _row_tag(self, avg_tps: float, best_tps: float, runs_failed: int) -> str:
        if runs_failed > 0:
            return "perf_fail"
        if best_tps <= 0:
            return "perf_medium"
        ratio = avg_tps / best_tps
        if ratio >= 0.8:
            return "perf_fast"
        if ratio >= 0.45:
            return "perf_medium"
        return "perf_slow"

    def _bar_color(self, ratio: float) -> str:
        ratio = max(0.0, min(1.0, ratio))
        r_start, g_start, b_start = (245, 133, 84)
        r_end, g_end, b_end = (56, 176, 0)
        r = int(r_start + (r_end - r_start) * ratio)
        g = int(g_start + (g_end - g_start) * ratio)
        b = int(b_start + (b_end - b_start) * ratio)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _draw_quick_chart(self, summaries: List) -> None:
        self.chart_canvas.delete("all")
        if not summaries:
            self.chart_canvas.create_text(12, 85, anchor="w", text="No chart data yet")
            return

        items = summaries[:8]
        self.chart_canvas.update_idletasks()
        width = max(500, self.chart_canvas.winfo_width())
        left_margin = 170
        top_margin = 18
        row_h = 26
        gap = 8
        canvas_height = max(170, top_margin * 2 + len(items) * (row_h + gap))
        self.chart_canvas.config(height=canvas_height)

        bar_max = max(100, width - left_margin - 120)
        max_tps = max(1.0, max(s.avg_tokens_per_second for s in items))

        for i, s in enumerate(items):
            y0 = top_margin + i * (row_h + gap)
            y1 = y0 + row_h
            ratio = s.avg_tokens_per_second / max_tps if max_tps > 0 else 0.0
            bar_w = int(bar_max * ratio)
            bar_color = self._bar_color(ratio)

            self.chart_canvas.create_text(8, y0 + row_h / 2, anchor="w", text=f"{i + 1}. {s.model}")
            self.chart_canvas.create_rectangle(left_margin, y0, left_margin + bar_w, y1, fill=bar_color, width=0)
            self.chart_canvas.create_text(
                left_margin + bar_w + 6,
                y0 + row_h / 2,
                anchor="w",
                text=f"{s.avg_tokens_per_second:.2f} tok/s",
            )

    def _drain_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event.get("type")
                if kind == "progress":
                    self.status_var.set(event.get("text", ""))
                elif kind == "hw":
                    sample = event.get("sample", {})
                    cpu = sample.get("cpu_percent")
                    ram = sample.get("ram_used_mb")
                    gpu = sample.get("gpu_percent")
                    self.hw_var.set(
                        f"HW: CPU {self._fmt(cpu, 1)}% | RAM {self._fmt(ram, 0)} MB | GPU {self._fmt(gpu, 0)}%"
                    )
                elif kind == "done":
                    self._set_running(False)
                    data = event.get("data", {})
                    self.last_result_data = data
                    summaries = data.get("summaries", [])
                    best_tps = max((s.avg_tokens_per_second for s in summaries), default=0.0)
                    for idx, s in enumerate(summaries, start=1):
                        tag = self._row_tag(s.avg_tokens_per_second, best_tps, s.runs_failed)
                        self.tree.insert(
                            "",
                            tk.END,
                            values=(
                                idx,
                                s.model,
                                s.runs_ok,
                                s.runs_failed,
                                self._fmt(s.avg_tokens_per_second),
                                self._fmt(s.avg_cpu_percent),
                                self._fmt(s.peak_ram_mb),
                                self._fmt(s.peak_gpu_percent),
                                self._fmt(s.std_tokens_per_second),
                                self._fmt(s.avg_total_duration_s),
                                self._fmt(s.avg_load_duration_s),
                                self._fmt(s.avg_gpu_percent),
                            ),
                            tags=(tag,),
                        )
                    self._draw_quick_chart(summaries)
                    self.status_var.set(f"Benchmark completed: {len(summaries)} models")
                    if summaries:
                        self.export_btn.config(state=tk.NORMAL)
                elif kind == "error":
                    self._set_running(False)
                    self._draw_quick_chart([])
                    messagebox.showerror("Benchmark error", event.get("error", "Unknown error"))
                    self.status_var.set("Error")
        except queue.Empty:
            pass
        finally:
            self.after(150, self._drain_events)
