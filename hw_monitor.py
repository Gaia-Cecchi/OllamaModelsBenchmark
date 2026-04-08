import shutil
import subprocess
import threading
import time
from typing import Callable, Dict, List, Optional


def _read_proc_stat() -> Optional[List[int]]:
    try:
        with open("/proc/stat", "r", encoding="utf-8") as f:
            first = f.readline().strip()
        if not first.startswith("cpu "):
            return None
        parts = first.split()[1:]
        return [int(p) for p in parts]
    except (OSError, ValueError):
        return None


def _cpu_percent(prev: List[int], curr: List[int]) -> Optional[float]:
    if len(prev) < 4 or len(curr) < 4:
        return None
    prev_idle = prev[3] + (prev[4] if len(prev) > 4 else 0)
    curr_idle = curr[3] + (curr[4] if len(curr) > 4 else 0)

    prev_total = sum(prev)
    curr_total = sum(curr)

    total_diff = curr_total - prev_total
    idle_diff = curr_idle - prev_idle
    if total_diff <= 0:
        return None
    usage = (total_diff - idle_diff) / total_diff * 100.0
    return max(0.0, min(100.0, usage))


def _read_meminfo_mb() -> Optional[Dict[str, float]]:
    values: Dict[str, int] = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if ":" not in line:
                    continue
                key, raw = line.split(":", 1)
                num = raw.strip().split()[0]
                values[key] = int(num)
    except (OSError, ValueError):
        return None

    total_kb = values.get("MemTotal")
    avail_kb = values.get("MemAvailable")
    if not total_kb or avail_kb is None:
        return None

    used_kb = max(0, total_kb - avail_kb)
    used_mb = used_kb / 1024.0
    total_mb = total_kb / 1024.0
    percent = (used_kb / total_kb) * 100.0 if total_kb > 0 else 0.0
    return {
        "ram_used_mb": used_mb,
        "ram_total_mb": total_mb,
        "ram_percent": percent,
    }


class HardwareSampler:
    def __init__(self, interval_s: float = 0.5, on_sample: Optional[Callable[[Dict[str, Optional[float]]], None]] = None):
        self.interval_s = max(0.2, interval_s)
        self.on_sample = on_sample
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._samples: List[Dict[str, Optional[float]]] = []
        self._gpu_enabled = shutil.which("nvidia-smi") is not None

    def _gpu_stats(self) -> Dict[str, Optional[float]]:
        if not self._gpu_enabled:
            return {"gpu_percent": None, "gpu_mem_mb": None}
        cmd = [
            "nvidia-smi",
            "--query-gpu=utilization.gpu,memory.used",
            "--format=csv,noheader,nounits",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=1.5)
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            if not lines:
                return {"gpu_percent": None, "gpu_mem_mb": None}

            gpu_vals = []
            mem_vals = []
            for line in lines:
                parts = [p.strip() for p in line.split(",")]
                if len(parts) < 2:
                    continue
                try:
                    gpu_vals.append(float(parts[0]))
                    mem_vals.append(float(parts[1]))
                except ValueError:
                    continue

            if not gpu_vals:
                return {"gpu_percent": None, "gpu_mem_mb": None}

            return {
                "gpu_percent": sum(gpu_vals) / len(gpu_vals),
                "gpu_mem_mb": sum(mem_vals),
            }
        except (subprocess.SubprocessError, FileNotFoundError):
            self._gpu_enabled = False
            return {"gpu_percent": None, "gpu_mem_mb": None}

    def _sample_once(self, prev_cpu: Optional[List[int]]) -> Optional[List[int]]:
        now_cpu = _read_proc_stat()
        cpu_pct = _cpu_percent(prev_cpu, now_cpu) if prev_cpu and now_cpu else None
        mem = _read_meminfo_mb() or {}
        gpu = self._gpu_stats()

        sample: Dict[str, Optional[float]] = {
            "cpu_percent": cpu_pct,
            "ram_used_mb": mem.get("ram_used_mb"),
            "ram_percent": mem.get("ram_percent"),
            "gpu_percent": gpu.get("gpu_percent"),
            "gpu_mem_mb": gpu.get("gpu_mem_mb"),
        }
        self._samples.append(sample)
        if self.on_sample:
            self.on_sample(sample)
        return now_cpu

    def _run(self) -> None:
        prev_cpu = _read_proc_stat()
        while not self._stop_event.is_set():
            prev_cpu = self._sample_once(prev_cpu)
            self._stop_event.wait(self.interval_s)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._samples.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> Dict[str, Optional[float]]:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)

        def values(key: str) -> List[float]:
            out = []
            for s in self._samples:
                value = s.get(key)
                if value is not None:
                    out.append(float(value))
            return out

        cpu_vals = values("cpu_percent")
        ram_vals = values("ram_used_mb")
        gpu_vals = values("gpu_percent")
        gpu_mem_vals = values("gpu_mem_mb")

        return {
            "avg_cpu_percent": sum(cpu_vals) / len(cpu_vals) if cpu_vals else None,
            "peak_ram_mb": max(ram_vals) if ram_vals else None,
            "avg_ram_mb": sum(ram_vals) / len(ram_vals) if ram_vals else None,
            "peak_gpu_percent": max(gpu_vals) if gpu_vals else None,
            "avg_gpu_percent": sum(gpu_vals) / len(gpu_vals) if gpu_vals else None,
            "peak_gpu_mem_mb": max(gpu_mem_vals) if gpu_mem_vals else None,
            "samples_count": float(len(self._samples)),
        }
