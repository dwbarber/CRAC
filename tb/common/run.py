"""Shared cocotb runner helper: every block test calls run() from a pytest function.
Build output goes to <repo>/build/<test>/ (gitignored). Simulator: Icarus 12.
"""
import os, subprocess, sys
from pathlib import Path
from cocotb.runner import get_runner

REPO = Path(__file__).resolve().parents[2]
PSRAM_MODEL = REPO / "third_party" / "psram_model"

def corner(name: str) -> dict:
    """qspi_pmod delay parameters for 'min' / 'max' from the model's own calculator."""
    out = subprocess.run(["python3", "-I", str(PSRAM_MODEL / "tools" / "qspi_timing.py"), "--corner", name],
                         check=True, capture_output=True, text=True).stdout.split()
    return {k: float(v) for k, v in (kv.split("=") for kv in out)}

def run(name, sources, toplevel, test_module, parameters=None, includes=(), test_dir=None,
        timescale=("1ns", "1ps"), env=None, prepare=None, testcase=None, build_name=None):
    """prepare(build_dir) runs before the simulation, e.g. to write $readmemh files."""
    build = REPO / "build" / name
    sim_dir = build if testcase is None else build / testcase
    for p in ([str(test_dir)] if test_dir else []) + [str(REPO / "tb"), str(REPO / "model")]:
        if p not in sys.path:
            sys.path.insert(0, p)
    sim_dir.mkdir(parents=True, exist_ok=True)
    if prepare:
        prepare(sim_dir)
    runner = get_runner("icarus")
    # Icarus needs string parameters quoted (-Pname="x"); bare, they silently become empty
    params = {k: (f'"{v}"' if isinstance(v, str) else v) for k, v in (parameters or {}).items()}
    runner.build(sources=[str(s) for s in sources], hdl_toplevel=toplevel, build_dir=build,
                 includes=[str(i) for i in includes], parameters=params,
                 build_args=["-g2012"], timescale=timescale, always=True)
    runner.test(hdl_toplevel=toplevel, test_module=test_module, build_dir=build,
                # Run in the build dir: cocotb 1.9 under pytest writes "<test>.None" result files
                # into test_dir. The simulator's PYTHONPATH is this process's sys.path (runner.py:146),
                # so the test module's directory goes on sys.path.
                testcase=testcase, test_dir=str(sim_dir), extra_env={k: str(v) for k, v in (env or {}).items()})
    return sim_dir
