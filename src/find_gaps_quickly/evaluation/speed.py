"""Measures how long a scan takes. Uses a temporary map, never the saved one."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from find_gaps_quickly import engine
from find_gaps_quickly.evaluation.features import BenchmarkError


def measure_scan(folder: Path, runs: int = 5) -> str:
    """Time the first scan of a project, and a scan when nothing changed.

    Shows the middle result, because one slow run should not change the answer.
    """
    if runs < 1:
        raise BenchmarkError("Use at least one run")
    first, repeat = [], []
    with TemporaryDirectory() as temporary:
        for run in range(runs):
            map_path = Path(temporary) / f"{run}.db"
            with engine.open_map_to_update(folder, map_path) as code_map:
                for times in (first, repeat):
                    start = perf_counter()
                    engine.update_map(folder, code_map)
                    times.append(perf_counter() - start)
                files = code_map.count_files()
    return (
        f"Files        {files}\n"
        f"First scan   {median(first):.2f} s  ({_range(first)})\n"
        f"No changes   {median(repeat):.2f} s  ({_range(repeat)})\n"
        f"Runs         {runs} of each"
    )


def _range(times: list[float]) -> str:
    return f"{min(times):.2f} to {max(times):.2f}"
