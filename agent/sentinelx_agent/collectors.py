from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import psutil

from .config import HealthCheck, Settings
from .redaction import redact


@dataclass(frozen=True)
class Event:
    level: str
    source: str
    message: str


class LogCollector:
    def __init__(self, paths: tuple[Path, ...], max_bytes_per_file: int = 256 * 1024, sources: dict[Path, str] | None = None):
        self.paths = paths
        self.max_bytes_per_file = max_bytes_per_file
        self.offsets: dict[Path, int] = {}
        self.sources = sources or {}
        self._level = re.compile(r"\b(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL|FATAL)\b", re.I)

    def collect(self) -> list[Event]:
        events: list[Event] = []
        for path in self.paths:
            try:
                size = path.stat().st_size
                offset = self.offsets.get(path, max(0, size - self.max_bytes_per_file))
                if size < offset:
                    offset = 0
                with path.open("r", encoding="utf-8", errors="replace") as stream:
                    stream.seek(offset)
                    chunk = stream.read(self.max_bytes_per_file)
                    self.offsets[path] = stream.tell()
                for line in chunk.splitlines()[-100:]:
                    if not line.strip():
                        continue
                    match = self._level.search(line)
                    level = match.group(1).upper() if match else "INFO"
                    level = {"WARN": "WARNING", "FATAL": "CRITICAL"}.get(level, level)
                    events.append(Event(level, self.sources.get(path, path.name[:200] or "application"), redact(line)[:65536]))
            except FileNotFoundError:
                continue
            except OSError:
                events.append(Event("WARNING", "agent", f"Unable to read configured log file: {path.name}"))
        return events


class HealthCollector:
    def __init__(self, checks: tuple[HealthCheck, ...]):
        self.checks = checks
        self.client = httpx.Client(follow_redirects=False)

    def close(self) -> None:
        self.client.close()

    def collect(self) -> list[Event]:
        events = []
        for check in self.checks:
            started = time.monotonic()
            try:
                response = self.client.get(check.url, timeout=check.timeout_seconds)
                elapsed_ms = round((time.monotonic() - started) * 1000)
                if response.status_code >= 500:
                    message = f"Health check {check.name} returned HTTP {response.status_code}; latency {elapsed_ms}ms"
                    try:
                        detail = response.json().get("detail")
                        failed_checks = detail.get("failed_checks", []) if isinstance(detail, dict) else []
                        if isinstance(failed_checks, list):
                            for failed in failed_checks[:3]:
                                if isinstance(failed, dict) and isinstance(failed.get("evidence"), str):
                                    message += f"; {redact(failed['evidence'])[:300]}"
                    except (ValueError, AttributeError):
                        pass
                    events.append(Event("ERROR", check.source, message))
                elif response.status_code >= 400:
                    events.append(Event("WARNING", check.source, f"Health check {check.name} returned HTTP {response.status_code}; latency {elapsed_ms}ms"))
                else:
                    events.append(Event("INFO", check.source, f"Health check {check.name} passed with HTTP {response.status_code}; latency {elapsed_ms}ms"))
            except httpx.TimeoutException:
                events.append(Event("ERROR", check.source, f"Health check {check.name} timeout"))
            except httpx.RequestError as error:
                events.append(Event("ERROR", check.source, f"Health check {check.name} unavailable: {type(error).__name__}"))
        return events


class MetricsCollector:
    def __init__(self, cpu_warning_percent: float, memory_warning_percent: float):
        self.cpu_warning_percent = cpu_warning_percent
        self.memory_warning_percent = memory_warning_percent

    def collect(self) -> list[Event]:
        cpu = psutil.cpu_percent(interval=0.1)
        memory = psutil.virtual_memory().percent
        level = "WARNING" if cpu >= self.cpu_warning_percent or memory >= self.memory_warning_percent else "INFO"
        return [Event(level, "system", f"System metrics: cpu_percent={cpu:.1f} memory_percent={memory:.1f}")]


class Collector:
    def __init__(self, settings: Settings):
        self.logs = LogCollector(settings.log_files, sources=dict(settings.log_sources))
        self.health = HealthCollector(settings.health_checks)
        self.metrics = MetricsCollector(settings.cpu_warning_percent, settings.memory_warning_percent)
        self.metrics_enabled = settings.metrics_enabled

    def collect(self) -> list[Event]:
        events = self.logs.collect()
        events.extend(self.health.collect())
        if self.metrics_enabled:
            events.extend(self.metrics.collect())
        return events

    def close(self) -> None:
        self.health.close()

