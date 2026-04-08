from dataclasses import dataclass
from typing import Optional


@dataclass
class RunResult:
    model: str
    run_index: int
    total_duration_s: float
    load_duration_s: float
    prompt_eval_duration_s: float
    eval_duration_s: float
    prompt_eval_count: int
    eval_count: int
    tokens_per_second: float
    response_preview: str
    error: Optional[str] = None
    avg_cpu_percent: Optional[float] = None
    peak_ram_mb: Optional[float] = None
    avg_ram_mb: Optional[float] = None
    peak_gpu_percent: Optional[float] = None
    avg_gpu_percent: Optional[float] = None
    peak_gpu_mem_mb: Optional[float] = None


@dataclass
class ModelSummary:
    model: str
    runs_ok: int
    runs_failed: int
    avg_tokens_per_second: float
    std_tokens_per_second: float
    avg_total_duration_s: float
    avg_load_duration_s: float
    avg_cpu_percent: Optional[float] = None
    peak_ram_mb: Optional[float] = None
    avg_ram_mb: Optional[float] = None
    peak_gpu_percent: Optional[float] = None
    avg_gpu_percent: Optional[float] = None
    peak_gpu_mem_mb: Optional[float] = None
