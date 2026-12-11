#!/usr/bin/env python3
"""simframe Step 7: one scene from RTL to PASS/FAIL (used by the Makefile targets).

usage: simframe.py sim|golden|check <scene.txt> [--mode backdoor|scanout|both] [--sim auto|icarus|verilator]
                   [--frames N] [--corner max|min] [--out sim/frames]
       simframe.py check-all [--scenes assets/scenes] [same options]

  sim     build (cached) + simulate, convert PPM -> PNG          -> fb_000.png / frame_000.png
  golden  scripts/ref_raster.py                                    -> golden.png, golden_fb.png
  check   sim + golden + scripts/framediff.py                      -> diff.png (+ diff_fb.png), PASS/FAIL
  check-all  check every assets/scenes/*.txt, then a summary table (exit 1 if any FAIL)

Simulators, --sim auto:
  backdoor -> Icarus 12 + APS6404L timing model (tb_simframe -DTIMING_MODEL), corner max /
              DELAY_MODE 0 (setup side) or --corner min / DELAY_MODE 1 (hold side)
  scanout  -> Verilator 5.020 + zero-delay qspi_fake (Verilator can't run the timing model)
  both     -> both runs above; diff.png = scanout vs golden.png, diff_fb.png = backdoor vs golden_fb.png
Output: <out>/<scene>/{fb_000.png, frame_000.png, golden*.png, diff*.png, sim_*.log}.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "build" / "simframe"
TB = REPO / "tb" / "simframe"
PSRAM = REPO / "third_party" / "psram_model"
PY = sys.executable


def rtl_sources():
    pkg = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"]
    rest = sorted(p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name != "pkg" and "chip" not in p.parts)
    return pkg + rest


def tb_sources():
    return [TB / "vga_capture.sv", TB / "tb_simframe.sv"]


def stale(target: Path, deps) -> bool:
    if not target.exists():
        return True
    t = target.stat().st_mtime
    return any(Path(d).stat().st_mtime > t for d in deps)


def run(cmd, log, cwd=None, timeout=None):
    with open(log, "a") as f:
        f.write("$ " + " ".join(map(str, cmd)) + "\n")
        f.flush()
        r = subprocess.run(list(map(str, cmd)), cwd=cwd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
    return r.returncode


def build_icarus(corner: str, log: Path) -> Path:
    out = BUILD / f"iv_{corner}" / "sim.vvp"
    srcs = [PSRAM / "rtl/aps6404l.v", PSRAM / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
            *rtl_sources(), *tb_sources()]
    deps = srcs + [TB / "fb_dump.svh"]
    if not stale(out, deps):
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    params = subprocess.run([PY, "-I", str(PSRAM / "tools/qspi_timing.py"), "--corner", corner],
                            check=True, capture_output=True, text=True).stdout.split()
    pflags = [f"-Ptb_simframe.{kv}" for kv in params] + [f"-Ptb_simframe.DELAY_MODE={0 if corner == 'max' else 1}"]
    rc = run(["iverilog", "-g2012", "-DTIMING_MODEL", f"-I{TB}", f"-I{PSRAM / 'rtl'}", "-s", "tb_simframe",
              *pflags, "-o", out, *srcs], log)
    if rc:
        raise RuntimeError(f"iverilog failed (see {log})")
    return out


def build_verilator(log: Path) -> Path:
    mdir = BUILD / "vl"
    out = mdir / "vsim"
    srcs = [*rtl_sources(), REPO / "sim/verilator/qspi_fake.sv", *tb_sources()]
    if not stale(out, srcs + [TB / "fb_dump.svh"]):
        return out
    rc = run(["verilator", "--binary", "--timing", "-j", "0", "-Wno-fatal", "-Wno-lint", "-Wno-style",
              f"-I{TB}", "--Mdir", mdir, "--top-module", "tb_simframe", *srcs, "-o", "vsim"], log)
    if rc:
        raise RuntimeError(f"verilator failed (see {log})")
    return out


SUMMARY_RE = re.compile(r"^SIMFRAME (DONE|FAIL)(.*)$", re.M)


def simulate(scene: Path, outdir: Path, mode: str, sim: str, frames: int, corner: str) -> dict:
    """One simulator run. mode here is backdoor, scanout or both (inside one simulator)."""
    log = outdir / f"sim_{mode}.log"
    log.write_text("")
    t0 = time.time()
    if sim == "icarus":
        exe = build_icarus(corner, log)
        cmd = ["vvp", "-n", exe]
    else:
        exe = build_verilator(log)
        cmd = [exe]
    tb = time.time()
    cmd += [f"+SCENE={scene.resolve()}", f"+MODE={mode}", f"+FRAMES={frames}", f"+OUT={outdir.resolve()}"]
    rc = run(cmd, log, cwd=outdir, timeout=3600)
    t1 = time.time()
    text = log.read_text(errors="replace")
    m = SUMMARY_RE.findall(text)
    ok = rc == 0 and bool(m) and m[-1][0] == "DONE"
    info = {"sim": sim, "mode": mode, "ok": ok, "build_s": tb - t0, "run_s": t1 - tb,
            "summary": ("SIMFRAME " + " ".join(m[-1]).strip()) if m else f"no SIMFRAME line (rc {rc}), see {log}"}
    rn = re.search(r"render_ns=(\d+)", text)
    info["render_ms"] = int(rn.group(1)) / 1e6 if rn else None
    subprocess.run([PY, str(REPO / "scripts/ppm2png.py"), str(outdir)], stdout=open(log, "a"), stderr=subprocess.STDOUT)
    return info


def plan(mode: str, sim: str):
    """-> list of (simulator, tb mode) runs."""
    if sim != "auto":
        return [(sim, mode)]
    return {"backdoor": [("icarus", "backdoor")], "scanout": [("verilator", "scanout")],
            "both": [("icarus", "backdoor"), ("verilator", "scanout")]}[mode]


def golden(scene: Path, outdir: Path) -> bool:
    r = subprocess.run([PY, str(REPO / "scripts/ref_raster.py"), str(scene), str(outdir)], capture_output=True, text=True)
    print(r.stdout.strip() or r.stderr.strip())
    return r.returncode == 0


def diff(sim_png: Path, gold_png: Path, out_png: Path) -> tuple:
    if not sim_png.exists():
        return False, f"FAIL: {sim_png.name} missing"
    r = subprocess.run([PY, str(REPO / "scripts/framediff.py"), str(sim_png), str(gold_png), "--out", str(out_png)],
                       capture_output=True, text=True)
    return r.returncode == 0, r.stdout.strip()


def check(scene: Path, a) -> dict:
    outdir = Path(a.out) / scene.stem
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    res = {"scene": scene.stem, "runs": [], "diffs": [], "ok": True}
    if not golden(scene, outdir):
        res["ok"] = False
        return res
    runs = plan(a.mode, a.sim)
    for sim, mode in runs:
        info = simulate(scene, outdir, mode, sim, a.frames, a.corner)
        print(f"  [{sim}/{mode}] {info['summary']}  (build {info['build_s']:.1f} s, run {info['run_s']:.1f} s)")
        res["runs"].append(info)
        res["ok"] &= info["ok"]
    both = len({m for _, m in runs}) > 1 or a.mode == "both"
    for sim, mode in runs:
        if mode in ("scanout", "both"):
            ok, msg = diff(outdir / "frame_000.png", outdir / "golden.png", outdir / "diff.png")
            res["diffs"].append(("scanout", ok, msg)); res["ok"] &= ok; print("  " + msg)
        if mode in ("backdoor", "both"):
            name = "diff_fb.png" if both else "diff.png"
            ok, msg = diff(outdir / "fb_000.png", outdir / "golden_fb.png", outdir / name)
            res["diffs"].append(("backdoor", ok, msg)); res["ok"] &= ok; print("  " + msg)
    print(f"{'PASS' if res['ok'] else 'FAIL'}: {scene.stem}  -> {outdir}")
    return res


def table(results) -> str:
    rows = ["| scene | result | backdoor (Icarus+timing model) | scanout (Verilator) | render [sim] |",
            "|---|---|---|---|---|"]
    for r in results:
        cells = {}
        for i in r["runs"]:
            d = [ok for kind, ok, _ in r["diffs"] if kind == ("scanout" if i["mode"] == "scanout" else "backdoor")]
            st = "PASS" if i["ok"] and d and all(d) else "FAIL"
            cells[i["mode"]] = f"{st}, {i['run_s']:.1f} s"
        rend = next((f"{i['render_ms']:.2f} ms" for i in r["runs"] if i.get("render_ms")), "-")
        rows.append(f"| {r['scene']} | {'PASS' if r['ok'] else 'FAIL'} | {cells.get('backdoor', '-')} | "
                    f"{cells.get('scanout', '-')} | {rend} |")
    return "\n".join(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["sim", "golden", "check", "check-all"])
    ap.add_argument("scene", nargs="?")
    ap.add_argument("--mode", default="both", choices=["backdoor", "scanout", "both"])
    ap.add_argument("--sim", default="auto", choices=["auto", "icarus", "verilator"])
    ap.add_argument("--frames", type=int, default=1)
    ap.add_argument("--corner", default="max", choices=["max", "min"])
    ap.add_argument("--out", default=str(REPO / "sim" / "frames"))
    ap.add_argument("--scenes", default=str(REPO / "assets" / "scenes"))
    a = ap.parse_args(argv)
    if a.cmd == "check-all":
        scenes = sorted(Path(a.scenes).glob("*.txt"))
        t0 = time.time()
        results = [check(s, a) for s in scenes]
        print("\n" + table(results))
        npass = sum(r["ok"] for r in results)
        print(f"\nframecheck-all: {npass}/{len(results)} PASS in {time.time() - t0:.0f} s")
        (Path(a.out) / "summary.md").write_text(table(results) + "\n")
        return 0 if npass == len(results) else 1
    if not a.scene:
        ap.error("scene required")
    scene = Path(a.scene)
    if not scene.exists():
        print(f"no such scene: {scene}")
        return 2
    outdir = Path(a.out) / scene.stem
    if a.cmd == "golden":
        outdir.mkdir(parents=True, exist_ok=True)
        return 0 if golden(scene, outdir) else 1
    if a.cmd == "sim":
        outdir.mkdir(parents=True, exist_ok=True)
        ok = True
        for sim, mode in plan(a.mode, a.sim):
            info = simulate(scene, outdir, mode, sim, a.frames, a.corner)
            print(f"[{sim}/{mode}] {info['summary']}  (build {info['build_s']:.1f} s, run {info['run_s']:.1f} s)")
            ok &= info["ok"]
        return 0 if ok else 1
    return 0 if check(scene, a)["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
