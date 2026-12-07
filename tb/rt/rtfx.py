"""Shared harness for tb_rt_fx.sv: chip A memory image + CSR plan -> one Icarus run -> results.

Used by tb/rt/test_rt_frame_unit.py (test-fast) and tb/rt_frame/test_rt_frame.py (test-rt-frame).
Model memory and the bench use chip A byte offsets; CSRs hold RAMA + offset.

Script keeps the CSR plan and the golden model in lockstep: every go is applied to the model
memory when it is queued, and every dump records the model bytes at that point as the expectation.
"""
import json
from pathlib import Path
from common.run import REPO, run
from cracmodel import rt_unit as rt
from cracmodel.csr import CSR

HERE = Path(__file__).parent
RAMA = 0x100_0000
AW = 20
IRQ_COMP = 2   # IRQ_EXT_STATUS bit: compute done
IRQ_RT = 4     # IRQ_EXT_STATUS bit: RT done
CSR_RT_CAM_BASE = CSR.get("RT_CAM_BASE", 0x398)
CSR_RT_SPAN = CSR.get("RT_SPAN", 0x39C)


def rtl_sources():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name not in ("pkg", "chip")
    )
    return [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_rt_fx.sv"]


def _addr(a):
    return CSR[a] if isinstance(a, str) else a


class Script:
    """CSR step list for cocotb_rt_fx.rt_fx_plan plus the matching golden-model run.

    frame_en=False models the parent rt_unit: CTRL[15:3] and ray flags[15:2] are ignored.
    """

    def __init__(self, mem: bytearray, frame_en=True):
        self.mem = mem                  # model memory (chip A offsets); also the initial image
        self.init = bytes(mem)
        self.frame_en = frame_en
        self.steps = []
        self.exp = {}                   # tag -> expected dump bytes / ovf_cnt
        self.regs = dict(bvh=0, tri=0, ray=0, hit=0, count=0, cam=0, span=0)
        self.t_min = rt.T_MIN_RESET     # held CTRL[31:16]; a written 0 keeps the old value

    def freeze_image(self):
        """Call after the initial memory is built and before the first go."""
        self.init = bytes(self.mem)

    # ---- raw CSR ----
    def w(self, a, data):
        self.steps.append(["w", _addr(a), data & 0xFFFFFFFF])
        if _addr(a) == CSR["RT_CTRL"]:      # plan writes happen while the unit is idle
            self.t_min = rt.effective_t_min(data, self.t_min)

    def r(self, a, tag):
        self.steps.append(["r", _addr(a), tag])

    # ---- RT registers (offsets are chip A offsets) ----
    def rt_regs(self, bvh=None, tri=None, ray=None, hit=None, count=None, cam=None, span=None):
        for key, csr, val in (("bvh", "RT_BVH_BASE", bvh), ("tri", "RT_TRI_BASE", tri),
                              ("ray", "RT_RAY_BASE", ray), ("hit", "RT_HIT_BASE", hit)):
            if val is not None:
                self.regs[key] = val
                self.w(csr, RAMA + val)
        if count is not None:
            self.regs["count"] = count
            self.w("RT_COUNT", count)
        if cam is not None:
            self.regs["cam"] = cam
            self.w(CSR_RT_CAM_BASE, RAMA + cam)
        if span is not None:
            word = span if isinstance(span, int) else rt.pack_span(span.x0, span.y0, span.w, span.h)
            self.regs["span"] = word
            self.w(CSR_RT_SPAN, word)

    def go_rt(self, ctrl, tag, during=(), timeout_us=20000):
        """CTRL write with go; the model applies the same go now. exp[tag] = expected ovf_cnt."""
        t_prev = self.t_min
        t_min = self.t_min = rt.effective_t_min(ctrl, t_prev)
        self.steps.append(["go", CSR["RT_CTRL"], ctrl, IRQ_RT, tag, timeout_us,
                           [[_addr(a), v & 0xFFFFFFFF] for a, v in during], (t_min << 16) | 0x4])
        g = self.regs
        if self.frame_en:
            ovf = rt.run_go(self.mem, ctrl, g["bvh"], g["tri"], g["ray"], g["hit"], g["count"],
                            g["cam"], g["span"], t_min_prev=t_prev)
        else:
            rt.trace_batch(self.mem, g["bvh"], g["tri"], g["ray"], g["hit"], g["count"], t_min=t_min)
            ovf = 0
        self.exp[tag] = ovf

    def go_comp(self, tag, timeout_us=20000):
        self.steps.append(["go", CSR["COMP_CTRL"], 0x1, IRQ_COMP, tag, timeout_us, [], 0x4])

    def dump(self, off, nbytes, tag):
        self.steps.append(["dump", off, off + nbytes - 1, tag])
        self.exp[tag] = bytes(self.mem[off:off + nbytes])

    def underrun(self, tag):
        self.steps.append(["underrun", tag])


def write_memh(path: Path, mem: bytes):
    """Sparse $readmemh image: only 256 B blocks with a non-zero byte."""
    lines = []
    for blk in range(0, len(mem), 256):
        chunk = mem[blk:blk + 256]
        if any(chunk):
            lines.append(f"@{blk:x}")
            lines.extend(chunk.hex(" ").split())
    path.write_text("\n".join(lines) + "\n")


def simulate(name, script: Script, rt_frame_en=1, env=None):
    """Run the script on a fresh tb_rt_fx build. Returns (results, sim dir); dumps decoded to bytes."""
    assert len(script.init) <= 1 << AW

    def prep(b: Path):
        write_memh(b / "mem_a.mem", script.init)
        (b / "plan.json").write_text(json.dumps(script.steps))
        (b / "results.json").unlink(missing_ok=True)

    sim_dir = run(name, rtl_sources(), "tb_rt_fx", "cocotb_rt_fx", test_dir=HERE,
                  parameters=dict(RT_FRAME_EN=rt_frame_en), prepare=prep, env=env)
    rpath = sim_dir / "results.json"
    res = json.loads(rpath.read_text()) if rpath.exists() else {}
    for s in script.steps:
        if s[0] == "dump" and s[3] in res:
            res[s[3]] = bytes.fromhex(res[s[3]])
    return res, sim_dir


def check_go(res, tag):
    """The go completed: no timeout, RT/compute done flag set, not busy."""
    assert tag in res, f"{tag}: step never ran (simulation stopped earlier)"
    g = res[tag]
    assert not g["timeout"], f"{tag}: no done IRQ ({g})"
    assert g["ctrl"] & 0x2 == 0, f"{tag}: still busy after IRQ (CTRL={g['ctrl']:#x})"
    assert g["ctrl"] & 0x4, f"{tag}: done bit not set (CTRL={g['ctrl']:#x})"
    return g


def first_diff(got: bytes, want: bytes, rec=8):
    """Human-readable first mismatching record."""
    for i in range(0, max(len(got), len(want)), rec):
        a, b = got[i:i + rec], want[i:i + rec]
        if a != b:
            return f"record {i // rec} (byte {i}): RTL {a.hex()} != model {b.hex()}"
    return "equal"
