"""RT frame system test: crac_core (RT_EN, COMPUTE_EN, RT_FRAME_EN) renders an 80x60 region of the model
demo scene: raygen -> shadow pass -> shade kernel, with VGA scanout active. FB0 bytes and the hit records
must equal the golden model; zero scanout underruns. Writes build/rt_frame/rt_frame_80x60.png
(RTL | model | diff). RT_FRAME_SPAN=WxH (e.g. 16x12) runs a smaller region at the same origin.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rt"))
from rtfx_flow import run_flow  # noqa: E402

X0, Y0 = 120, 90


def test_rt_frame_80x60_bit_exact():
    w, h = (int(v) for v in os.environ.get("RT_FRAME_SPAN", "80x60").lower().split("x"))
    st = run_flow(f"rt_frame_{w}x{h}", X0, Y0, w, h)
    print(f"rt_frame {w}x{h} [sim]: {st}")
    assert st["lit"] > 0 and st["shadow"] > 0 and st["colours"] >= 3


def test_rt_ovf_cnt_saturates_at_255():
    """CTRL[15:8] ovf_cnt saturates: 256 identical any_hit raygen rays down the comb BVH each drop a
    stack push (a wrapping 8-bit counter would read 0). ~1 M core clk, so it lives here, not in tb/rt."""
    import rtfx_scenes as sc
    from cracmodel import rt_unit as rt
    from rtfx import Script, check_go, first_diff, simulate

    mem = bytearray(1 << 20)
    sc.build_scene_comb(mem)
    sc.put(mem, sc.CAM_BASE, sc.CAM_COMB.pack())
    hit = 0x9_0000
    mem[hit:hit + 256 * 8 + 16] = b"\xa5" * (256 * 8 + 16)
    s = Script(mem, frame_en=True)
    s.w("IRQ_EXT_EN", 0x14)
    s.rt_regs(bvh=sc.SC_BVH, tri=sc.SC_TRI, cam=sc.CAM_BASE, span=sc.SPAN_OVF, hit=hit)
    s.go_rt(rt.ctrl_word(rt.MODE_RAYGEN, rg_any_hit=True), "ovs", timeout_us=200000)
    s.dump(hit, 256 * 8 + 16, "ovs_hits")
    assert s.exp["ovs"] == 255, "model: 256 overflowing rays must saturate"
    res, _ = simulate("rt_ovf_sat", s, rt_frame_en=1)
    g = check_go(res, "ovs")
    assert res["ovs_hits"] == s.exp["ovs_hits"], first_diff(res["ovs_hits"], s.exp["ovs_hits"])
    print(f"ovf saturation [sim]: {g['cycles']} clk, ctrl={g['ctrl']:#x}")
    assert (g["ctrl"] >> 8) & 0xFF == 255, f"ovf_cnt RTL {(g['ctrl'] >> 8) & 0xFF} (wraps?)"
