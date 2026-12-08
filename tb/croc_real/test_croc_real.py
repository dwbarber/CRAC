"""Real-Croc OBI integration cross-check (pulp-platform/croc + crac_croc_top under Verilator).

Gracefully skips when pulp-platform/croc is not cloned locally (CROC_DIR or third_party/croc).
Verifies:
  1. obi_probe: JTAG SBA CRAC_ID read, .bss zero-init, back-to-back CSR bursts across async CDC,
     sub-word write -> obi_err -> CVE2 Store Access Fault (mcause=7), out-of-window reads ->
     Load Access Fault (mcause=5), sub-word reads OK, GPU fence IRQ -> CVE2 fast IRQ 20.
  2. boot_ring: sw/fw/boot_ring.c compiled for real Croc SRAM -> JTAG boot -> cmd_proc ring ->
     golden 2-triangle frame bit-exact with cracmodel (and tb/croc).
  3. rt_scene: sw/demos/rt_scene.c + libcrac compiled for real Croc SRAM -> JTAG boot ->
     progressive RT + overlay frame bit-exact with cracmodel.rt_frame & overlay (and tb/fw_rt).
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from common.run import REPO
from common.tb_unpack import unpack_fb
from cracmodel import fixed, overlay as ov, raster, record, rt_frame as rf

HERE = Path(__file__).parent
sys.path.insert(0, str(REPO / "tb/libcrac"))
sys.path.insert(0, str(REPO / "tb/rt"))
from libcrac_host import demo_cfg  # noqa: E402
from rtfx import write_memh  # noqa: E402

RISCV_PREFIX = os.environ.get("RISCV_PREFIX", "/opt/riscv/bin/riscv32-unknown-elf-")


def find_croc_dir() -> Path | None:
    env_dir = os.environ.get("CROC_DIR")
    if env_dir:
        p = Path(env_dir)
        return p if (p / "Bender.yml").is_file() else None
    candidates = [REPO / "third_party/croc"]
    # When running inside a git worktree, also check the main checkout third_party/croc.
    try:
        common = subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "--git-common-dir"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        common_p = (REPO / common).resolve()
        candidates.append(common_p.parent / "third_party/croc")
    except Exception:
        pass
    for c in candidates:
        if (c / "Bender.yml").is_file():
            return c
    return None


def require_tools():
    croc = find_croc_dir()
    if croc is None:
        pytest.skip("pulp-platform/croc not found (set CROC_DIR or clone into third_party/croc)")
    if not shutil.which("verilator"):
        pytest.skip("verilator not found")
    if not shutil.which("bender"):
        pytest.skip("bender not found")
    if not shutil.which(RISCV_PREFIX + "gcc"):
        pytest.skip(f"{RISCV_PREFIX}gcc not found")
    return croc


def croc_flist(croc: Path, out_flist: Path) -> Path:
    """Generate Croc RTL filelist via bender, excluding Croc's standalone tops & default user_domain."""
    raw = subprocess.run(
        [
            "bender", "script", "flist-plus",
            "-t", "rtl", "-t", "verilator", "-t", "synthesis",
            "-D", "VERILATOR=1", "-D", "COMMON_CELLS_ASSERTS_OFF=1",
        ],
        cwd=croc, check=True, capture_output=True, text=True,
    ).stdout
    drop = {"tb_croc_soc.sv", "croc_chip.sv", "croc_soc.sv", "user_domain.sv"}
    lines = []
    for ln in raw.splitlines():
        s = ln.strip()
        if not s:
            continue
        if Path(s).name in drop:
            continue
        lines.append(s)
    out_flist.write_text("\n".join(lines) + "\n")
    return out_flist


_SIM_CACHE: dict[tuple[str, bool, int], Path] = {}


def build_sim(croc: Path, name: str, full_features: bool = False, stage: int = 0) -> Path:
    key = (name, bool(full_features), int(stage))
    if key in _SIM_CACHE and _SIM_CACHE[key].is_file():
        return _SIM_CACHE[key]
    build = REPO / "build" / f"croc_real_{name}"
    build.mkdir(parents=True, exist_ok=True)
    exe = build / "Vtb_croc_real"
    flist = croc_flist(croc, build / "croc.f")

    crac_rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [
        *crac_rtl,
        REPO / "sim/verilator/qspi_fake.sv",
        HERE / "crac_user_domain.sv",
        HERE / "tb_croc_real.sv",
    ]
    jobs = os.environ.get("VERILATOR_JOBS", "0")
    cmd = [
        "verilator",
        "--binary", "--timing",
        "-j", jobs, "-O3",
        "-Wno-fatal", "-Wno-lint", "-Wno-style",
        "-Wno-BLKANDNBLK", "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC",
        "-Wno-WIDTHCONCAT", "-Wno-ASCRANGE", "-Wno-MULTIDRIVEN",
        "--x-assign", "fast", "--x-initial", "fast",
        "--top-module", "tb_croc_real",
        "--Mdir", str(build),
        f"-GFULL_FEATURES={int(full_features)}",
        f"-GSTAGE={int(stage)}",
        "-f", str(flist),
        *map(str, srcs),
        "-o", str(exe),
    ]
    res = subprocess.run(cmd, cwd=build, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"verilator build failed:\n{res.stderr[-4000:]}\n{res.stdout[-4000:]}")
    _SIM_CACHE[key] = exe
    return exe


def build_fw(out_dir: Path, stem: str, c_srcs: list[Path], inc_dirs: list[Path], extra_cflags=()) -> Path:
    """Compile C firmware with crt0_croc.S + link_croc.ld and emit Verilog hex for jtag_load_hex."""
    out_dir.mkdir(parents=True, exist_ok=True)
    elf = out_dir / f"{stem}.elf"
    hex_path = out_dir / f"{stem}.hex"
    cc = RISCV_PREFIX + "gcc"
    objcopy = RISCV_PREFIX + "objcopy"
    size_bin = RISCV_PREFIX + "size"
    cmd = [
        cc,
        "-march=rv32i_zicsr", "-mabi=ilp32", "-Os",
        "-ffreestanding", "-nostdlib",
        "-ffunction-sections", "-fdata-sections",
        "-Wall", "-Wextra",
        *[f"-I{d}" for d in inc_dirs],
        *extra_cflags,
        str(HERE / "crt0_croc.S"),
        *map(str, c_srcs),
        "-T", str(HERE / "link_croc.ld"),
        "-Wl,--gc-sections", "-Wl,--no-warn-rwx-segments",
        "-lgcc",
        "-o", str(elf),
    ]
    subprocess.run(cmd, check=True)
    sz = subprocess.run([size_bin, str(elf)], check=True, capture_output=True, text=True).stdout.strip()
    print(f"[croc_real] built {stem}:\n{sz}")
    subprocess.run([objcopy, "-O", "verilog", str(elf), str(hex_path)], check=True)
    return hex_path


def run_sim(exe: Path, run_dir: Path, args: list[str], timeout_s: int = 300) -> dict:
    run_dir.mkdir(parents=True, exist_ok=True)
    res_json = run_dir / "results.json"
    res_json.unlink(missing_ok=True)
    t0 = time.time()
    proc = subprocess.run(
        [str(exe), *args],
        cwd=run_dir, capture_output=True, text=True, timeout=timeout_s,
    )
    dt = time.time() - t0
    if proc.returncode != 0 or not res_json.exists():
        raise AssertionError(
            f"sim failed (rc={proc.returncode}, {dt:.1f}s):\n"
            f"STDOUT:\n{proc.stdout[-3000:]}\nSTDERR:\n{proc.stderr[-2000:]}"
        )
    data = json.loads(res_json.read_text())
    data["wall_s"] = round(dt, 2)
    return data


def read_memh_bytes(path: Path) -> bytes:
    out = bytearray()
    for tok in path.read_text().split():
        if tok.startswith("//") or tok.startswith("@"):
            continue
        out.append(int(tok, 16))
    return bytes(out)


@pytest.mark.parametrize("stage", [0, 4, 5])
def test_croc_real_obi_probe(stage):
    croc = require_tools()
    sim_name = "base" if stage == 0 else f"stage{stage}"
    exe = build_sim(croc, sim_name, full_features=False, stage=stage)
    run_dir = REPO / "build" / f"croc_real_run_obi_probe_s{stage}"
    hex_path = build_fw(run_dir, "obi_probe", [HERE / "obi_probe.c"], [REPO / "sw/fw"])
    res = run_sim(
        exe, run_dir,
        [f"+binary={hex_path}", "+jtag_sba_check=1", "+jtag_sba_stress=1", "+max_us=10000"],
    )
    print(f"[croc_real] obi_probe (STAGE={stage}): {res}")
    assert res["jtag_crac_id"] == 0x43524143, f"JTAG SBA CRAC_ID={res['jtag_crac_id']:#010x}"
    assert res["jtag_stress_bad"] == 0, f"concurrent JTAG SBA errors: {res['jtag_stress_bad']}"
    assert res["jtag_stress_ok"] >= 1, "expected >=1 concurrent JTAG SBA read during CVE2 burst"
    assert res["exit_code"] == 0, f"EOC exit_code={res['exit_code']} (fw0={res['fw0']:#x})"
    assert res["sentinel"] == 0x600DF00D, f"sentinel={res['sentinel']:#010x} fw0={res['fw0']:#x}"
    assert res["fw0"] == 0x1FF, f"obi_probe pass mask={res['fw0']:#x} != 0x1ff"
    assert res["fw3"] == 0xCAFEBABE, f"fence={res['fw3']:#010x}"
    assert res["obi_proto_errs"] == 0, f"OBI protocol monitor errors: {res['obi_proto_errs']}"
    assert res["obi_errs"] == 3, f"expected 3 obi_to_csr errors (sh, sb, 0x2000_2000), got {res['obi_errs']}"
    assert res["irq_rises"] >= 1, "expected at least 1 cpu_irq rising edge"


@pytest.mark.parametrize("stage", [0, 4, 5])
def test_croc_real_boot_ring(stage):
    croc = require_tools()
    sim_name = "base" if stage == 0 else f"stage{stage}"
    exe = build_sim(croc, sim_name, full_features=False, stage=stage)
    run_dir = REPO / "build" / f"croc_real_run_boot_ring_s{stage}"
    hex_path = build_fw(run_dir, "boot_ring", [REPO / "sw/fw/boot_ring.c"], [REPO / "sw/fw"])
    res = run_sim(exe, run_dir, [f"+binary={hex_path}", "+dump_fb=1", "+max_us=30000"])
    print(f"[croc_real] boot_ring (STAGE={stage}): {res}")
    assert res["exit_code"] == 0, f"EOC exit_code={res['exit_code']}"
    assert res["sentinel"] == 0x600DF00D, f"sentinel={res['sentinel']:#010x}"
    assert res["obi_proto_errs"] == 0, f"OBI protocol monitor errors: {res['obi_proto_errs']}"
    assert res["obi_errs"] == 0, f"unexpected OBI errors: {res['obi_errs']}"
    assert res["frame_cnt"] >= 1, "expected frame_done pulse"

    # Compare bit-exact with cracmodel (exact same scene as tb/croc/test_croc.py)
    t1_h = record.Header(pal_base=5, z_test=False, z_write=False, tri_id=0)
    t1_v = [
        record.Vertex(fixed.s11_4(20), fixed.s11_4(20), 0, 0),
        record.Vertex(fixed.s11_4(90), fixed.s11_4(20), 0, 0),
        record.Vertex(fixed.s11_4(20), fixed.s11_4(80), 0, 0),
    ]
    t2_h = record.Header(pal_base=11, z_test=False, z_write=False, tri_id=1)
    t2_v = [
        record.Vertex(fixed.s11_4(50), fixed.s11_4(30), 0, 0),
        record.Vertex(fixed.s11_4(140), fixed.s11_4(60), 0, 0),
        record.Vertex(fixed.s11_4(40), fixed.s11_4(110), 0, 0),
    ]
    want, _ = raster.Renderer(clear_color=1, clear_color_en=True, clear_z_en=False).frame([(t1_h, t1_v), (t2_h, t2_v)])
    got = unpack_fb(run_dir / "frame_0.mem")
    assert (got == want).all(), f"Real-Croc boot_ring frame mismatch: {(got != want).sum()} px differ"


def test_croc_real_rt_scene():
    croc = require_tools()
    exe = build_sim(croc, "full", full_features=True)
    run_dir = REPO / "build" / "croc_real_run_rt_scene"
    hex_path = build_fw(
        run_dir,
        "rt_scene",
        [REPO / "sw/demos/rt_scene.c", REPO / "sw/libcrac/crac.c"],
        [REPO / "sw/libcrac", REPO / "sw/demos"],
        extra_cflags=["-DDEMO_SRAM_BYTES=4096u"],
    )

    c = demo_cfg()
    scene = rf.demo_scene()
    mem = bytearray(rf.MEM_BYTES)
    rf.load_scene(mem, scene)
    font = ov.font_image(2)
    mem[ov.OVL_FONT_OFF:ov.OVL_FONT_OFF + len(font)] = font
    mem_a = run_dir / "mem_a.mem"
    write_memh(mem_a, mem)

    res = run_sim(
        exe,
        run_dir,
        [f"+binary={hex_path}", f"+mem_a={mem_a}", "+dump_rt=1", "+max_us=250000"],
        timeout_s=300,
    )
    nspans = -(-c["H"] // c["SPAN_ROWS"])
    print(f"[croc_real] rt_scene: {c['W']}x{c['H']} in {nspans} spans, {res}")

    assert res["exit_code"] == 0, f"EOC exit_code={res['exit_code']}"
    assert res["sentinel"] == 0x600DF00D, f"sentinel={res['sentinel']:#010x}"
    assert (res["fw0"] & 0x8) == 0, f"cmd_proc err (CP_CTRL={res['fw0']:#x})"
    assert res["fw3"] == nspans + 1, f"CP_FENCE {res['fw3']} != {nspans + 1}"
    assert res["fw1"] == ov.OverlayCfg(enable=True).ctrl_word(), f"OVL_CTRL {res['fw1']:#x}"
    assert res["underrun"] == 0, "scanout underrun"
    assert res["obi_proto_errs"] == 0, f"OBI protocol monitor errors: {res['obi_proto_errs']}"
    assert res["obi_errs"] == 0, f"unexpected OBI errors: {res['obi_errs']}"

    ref = rf.render_rt_frame(scene, c["X0"], c["Y0"], c["W"], c["H"])
    got_fb = read_memh_bytes(run_dir / "fb0.mem")
    got, want = rf.fb_to_index(got_fb), ref["idx"]
    bad = (got != want).nonzero()
    assert not len(bad[0]), (
        f"{len(bad[0])} pixels differ; first x={bad[1][0]} y={bad[0][0]}: "
        f"RTL {got[bad[0][0], bad[1][0]]} model {want[bad[0][0], bad[1][0]]}"
    )
    assert got_fb == ref["fb"]

    want_ovl = ov.draw_text(ov.new_buffer(), c["CAPTION_COL"], c["CAPTION_ROW"], c["CAPTION"])
    got_ovl = read_memh_bytes(run_dir / "ovl.mem")
    assert got_ovl == bytes(want_ovl), "real-Croc overlay buffer mismatch vs model"
