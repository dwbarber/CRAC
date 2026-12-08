"""RT frame unit tests (rt_unit with RT_FRAME_EN) on crac_core + qspi_fake, bit-exact vs cracmodel.rt_unit.

Two simulations, each built and run once per session (module fixtures):
  fx1: crac_core #(.RT_EN(1), .COMPUTE_EN(1), .RT_FRAME_EN(1))
  fx0: the same bench with RT_FRAME_EN=0 (must behave as the parent rt_unit)
Each test checks its own part of the results. Randomized cases use fixed seeds.
"""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from cracmodel import rt_unit as rt  # noqa: E402
from rtfx import CSR_RT_CAM_BASE, CSR_RT_SPAN, RAMA, Script, check_go, first_diff, simulate  # noqa: E402
import rtfx_scenes as sc  # noqa: E402

T_MIN = 8
SEED = 0x16B
N_RND_CAMS = 3

# Hit windows (chip A offsets)
H_RG, H_CL, H_AH, H_CB, H_AHCB = 0x9_1000, 0x9_1400, 0x9_1800, 0x9_1C00, 0x9_2000
H_SH, H_SC, H_EMPTY = 0x9_2400, 0x9_2800, 0x9_2C00
H_RND = 0x9_3000            # + 0x100 * k
H_FP0, H_FP1, H_FPX, H_MX = 0x9_4000, 0x9_4100, 0x9_4200, 0x9_4300
H_OVF, H_OVF2 = 0x9_4400, 0x9_4500
H_TM1, H_TM0, H_HI, H_FP2 = 0x9_4600, 0x9_4700, 0x9_4800, 0x9_4900
H_N0, H_SAT, H_EDGE = 0x9_4A00, 0x9_4B00, 0x9_4C00
GUARD_END = 0x9_5000
T_MIN_BIG = 1000            # skips scene A's z=900 plane for rays from z=0
TM_RAYS = 4                 # legacy ray 0 hits the z=900 plane at t_min 8, the z=3200 one at 1000
GUARD = 16                  # bytes after each window that must stay untouched
SPAN_BYTES = 8 * 64 + GUARD


def ctrl(mode=0, **kw):
    return rt.ctrl_word(mode, t_min=T_MIN, **kw)


def base_mem():
    mem = bytearray(1 << 20)
    sc.build_scene_a(mem)
    sc.build_scene_f(mem)
    sc.build_scene_comb(mem)
    sc.put(mem, sc.LEG_RAY, b"".join(sc.legacy_rays()))
    sc.put(mem, sc.SF_RAY, b"".join(sc.from_prim_rays()))
    sc.put(mem, sc.SC_RAY, b"".join(sc.comb_rays()))
    sc.put(mem, sc.RND_RAY, b"".join(sc.random_rays(random.Random(SEED))))
    sc.build_scene_a(mem, sc.SA2_BVH, sc.SA2_TRI, sc.HI_IDS)
    sc.build_scene_f2(mem)
    sc.put(mem, sc.SF2_RAY, b"".join(sc.from_prim_hi_rays()))
    # Guard pattern over every hit window: shows bytes the unit must not touch
    for off in range(0x9_0000, GUARD_END):
        mem[off] = 0xA5
    sc.put(mem, H_SAT, sc.sat_records())        # host-written hit records for the P saturation pass
    for off in range(H_EMPTY, H_EMPTY + SPAN_BYTES):
        mem[off] = 0x5A
    return mem


def legacy_prefix(s: Script):
    """Identical first steps in both builds: the 16-ray batch from tb/rt/test_rt.py (scanout off)."""
    s.w("IRQ_EXT_EN", 0x14)
    s.rt_regs(bvh=sc.SA_BVH, tri=sc.SA_TRI, ray=sc.LEG_RAY, hit=sc.LEG_HIT, count=16)
    s.go_rt((T_MIN << 16) | 1, "leg")
    s.dump(sc.LEG_HIT, 16 * 8 + GUARD, "leg_hits")


def t_min_case(s: Script):
    """CTRL t_min = 0 with go keeps the held t_min (1000 from the previous go), then restore T_MIN."""
    s.rt_regs(bvh=sc.SA_BVH, tri=sc.SA_TRI, ray=sc.LEG_RAY, hit=H_TM1, count=TM_RAYS)
    s.go_rt(rt.ctrl_word(rt.MODE_RAYBUF, t_min=T_MIN_BIG), "tm1")
    s.dump(H_TM1, TM_RAYS * 8 + GUARD, "tm1_hits")
    s.rt_regs(hit=H_TM0)
    s.go_rt(rt.ctrl_word(rt.MODE_RAYBUF, t_min=0), "tm0")
    s.dump(H_TM0, TM_RAYS * 8 + GUARD, "tm0_hits")
    s.w("RT_CTRL", T_MIN << 16)
    assert s.t_min == T_MIN


def build_fx1():
    mem = base_mem()
    cams = [sc.CAM_A, sc.CAM_CLAMP]
    r = random.Random(SEED)
    rnd = [sc.random_camera(r) for _ in range(N_RND_CAMS)]
    cams += [c for c, _ in rnd]
    cam_n0, span_n0 = sc.camera_light_at_p(mem)
    cams += [cam_n0, sc.CAM_SAT, sc.CAM_EDGE]                  # 5, 6, 7
    for k, c in enumerate(cams):
        sc.put(mem, sc.CAM_BASE + 32 * k, c.pack())
    cam_off = lambda k: sc.CAM_BASE + 32 * k  # noqa: E731
    s = Script(mem, frame_en=True)
    legacy_prefix(s)

    # Raygen 8x8 at (100, 60); register writes while busy must be ignored
    s.rt_regs(cam=cam_off(0), span=sc.SPAN_A, hit=H_RG)
    s.go_rt(ctrl(rt.MODE_RAYGEN), "rg", during=[
        (CSR_RT_SPAN, 0), (CSR_RT_CAM_BASE, 0), ("RT_HIT_BASE", RAMA + 0x9_8000),
        ("RT_BVH_BASE", RAMA), ("RT_CTRL", (T_MIN << 16) | (3 << 3))])
    s.r(CSR_RT_SPAN, "rg_span_rb")
    s.r(CSR_RT_CAM_BASE, "rg_cam_rb")
    s.r("RT_HIT_BASE", "rg_hit_rb")
    s.r("RT_BVH_BASE", "rg_bvh_rb")
    s.dump(H_RG, SPAN_BYTES, "rg_hits")
    s.dump(0x9_8000, 64, "rg_stray")             # the HIT_BASE written while busy: untouched
    # Clamping camera
    s.rt_regs(cam=cam_off(1), hit=H_CL)
    s.go_rt(ctrl(rt.MODE_RAYGEN), "cl")
    s.dump(H_CL, SPAN_BYTES, "cl_hits")
    # any_hit / cull_back variants
    s.rt_regs(cam=cam_off(0))
    for tag, hb, kw in (("ah", H_AH, dict(rg_any_hit=True)), ("cb", H_CB, dict(rg_cull_back=True)),
                        ("ahcb", H_AHCB, dict(rg_any_hit=True, rg_cull_back=True))):
        s.rt_regs(hit=hb)
        s.go_rt(ctrl(rt.MODE_RAYGEN, **kw), tag)
        s.dump(hb, SPAN_BYTES, f"{tag}_hits")
    # Shadow pass: raygen, shadow, shadow again (idempotent)
    s.rt_regs(hit=H_SH)
    s.go_rt(ctrl(rt.MODE_RAYGEN), "sh_rg")
    s.dump(H_SH, SPAN_BYTES, "sh_rg_hits")
    s.go_rt(ctrl(rt.MODE_SHADOW), "sh1")
    s.dump(H_SH, SPAN_BYTES, "sh1_hits")
    s.go_rt(ctrl(rt.MODE_SHADOW), "sh2")
    s.dump(H_SH, SPAN_BYTES, "sh2_hits")
    # Seeded random cameras: raygen + shadow on 4x4 spans
    for k, (_, sp) in enumerate(rnd):
        hb = H_RND + 0x100 * k
        s.rt_regs(cam=cam_off(2 + k), span=sp, hit=hb)
        s.go_rt(ctrl(rt.MODE_RAYGEN), f"rnd{k}_rg")
        s.dump(hb, 16 * 8 + GUARD, f"rnd{k}_rg_hits")
        s.go_rt(ctrl(rt.MODE_SHADOW), f"rnd{k}_sh")
        s.dump(hb, 16 * 8 + GUARD, f"rnd{k}_sh_hits")
    # from_prim in mode 0, fp_en 0 and 1
    s.rt_regs(bvh=sc.SF_BVH, tri=sc.SF_TRI, ray=sc.SF_RAY, count=8, hit=H_FP0)
    s.go_rt(ctrl(rt.MODE_RAYBUF), "fp0")
    s.dump(H_FP0, 64 + GUARD, "fp0_hits")
    s.rt_regs(hit=H_FP1)
    s.go_rt(ctrl(rt.MODE_RAYBUF, fp_en=True), "fp1")
    s.dump(H_FP1, 64 + GUARD, "fp1_hits")
    # Seeded random mode-0 rays with any_hit/cull/from_prim flags, fp_en=1
    s.rt_regs(bvh=sc.SA_BVH, tri=sc.SA_TRI, ray=sc.RND_RAY, count=16, hit=sc.RND_HIT)
    s.go_rt(ctrl(rt.MODE_RAYBUF, fp_en=True), "rr")
    s.dump(sc.RND_HIT, 16 * 8 + GUARD, "rr_hits")
    # Stack overflow: comb BVH, then a go without overflow clears the count
    s.rt_regs(bvh=sc.SC_BVH, tri=sc.SC_TRI, ray=sc.SC_RAY, count=4, hit=H_OVF)
    s.go_rt(ctrl(rt.MODE_RAYBUF), "ovf")
    s.r("RT_CTRL", "ovf_after_w1c")
    s.dump(H_OVF, 32 + GUARD, "ovf_hits")
    s.rt_regs(ray=sc.SC_RAY + 16, count=1, hit=H_OVF2)
    s.go_rt(ctrl(rt.MODE_RAYBUF), "ovf_clr")
    s.dump(H_OVF2, 8 + GUARD, "ovf_clr_hits")
    # High tri ids (bits [14:8], up to 0x7FFE): raygen + shadow twice on scene A2
    s.rt_regs(bvh=sc.SA2_BVH, tri=sc.SA2_TRI, cam=cam_off(0), span=sc.SPAN_HI, hit=H_HI)
    s.go_rt(ctrl(rt.MODE_RAYGEN), "hi_rg")
    s.dump(H_HI, 24 * 8 + GUARD, "hi_rg_hits")
    s.go_rt(ctrl(rt.MODE_SHADOW), "hi_sh")
    s.dump(H_HI, 24 * 8 + GUARD, "hi_sh_hits")
    s.go_rt(ctrl(rt.MODE_SHADOW), "hi_sh2")
    s.dump(H_HI, 24 * 8 + GUARD, "hi_sh2_hits")
    # Shadow on host-written records with P saturating to s16 (scene A2, ids 0x7FFE/0x00FE/0x01FE)
    s.rt_regs(cam=cam_off(6), span=sc.SPAN_SAT, hit=H_SAT)
    s.go_rt(ctrl(rt.MODE_SHADOW), "sat_sh")
    s.dump(H_SAT, 32 + GUARD, "sat_hits")
    # from_prim with ids >= 256 in mode 0 (fp_en=1), up to the max 0x3FFE
    s.rt_regs(bvh=sc.SF2_BVH, tri=sc.SF2_TRI, ray=sc.SF2_RAY, count=8, hit=H_FP2)
    s.go_rt(ctrl(rt.MODE_RAYBUF, fp_en=True), "fp2")
    s.dump(H_FP2, 64 + GUARD, "fp2_hits")
    # Shadow with the light exactly at P for one pixel (n == 0)
    s.rt_regs(bvh=sc.SA_BVH, tri=sc.SA_TRI, cam=cam_off(5), span=span_n0, hit=H_N0)
    s.go_rt(ctrl(rt.MODE_RAYGEN), "n0_rg")
    s.go_rt(ctrl(rt.MODE_SHADOW), "n0_sh")
    s.dump(H_N0, 32 + GUARD, "n0_hits")
    # Span ending at x = 319, y = 239
    s.rt_regs(cam=cam_off(7), span=sc.SPAN_EDGE, hit=H_EDGE)
    s.go_rt(ctrl(rt.MODE_RAYGEN), "edge_rg")
    s.dump(H_EDGE, 16 * 8 + GUARD, "edge_rg_hits")
    s.go_rt(ctrl(rt.MODE_SHADOW), "edge_sh")
    s.dump(H_EDGE, 16 * 8 + GUARD, "edge_sh_hits")
    t_min_case(s)
    # Empty spans and reserved mode 3: done, no memory traffic, window untouched
    s.rt_regs(bvh=sc.SA_BVH, tri=sc.SA_TRI, cam=cam_off(0), hit=H_EMPTY, span=rt.Span(100, 60, 0, 8))
    s.go_rt(ctrl(rt.MODE_RAYGEN), "e_w0_rg")
    s.go_rt(ctrl(rt.MODE_SHADOW), "e_w0_sh")
    s.rt_regs(span=rt.Span(100, 60, 8, 0))
    s.go_rt(ctrl(rt.MODE_RAYGEN), "e_h0_rg")
    s.go_rt(ctrl(rt.MODE_SHADOW), "e_h0_sh")
    s.rt_regs(span=sc.SPAN_A)
    s.go_rt(ctrl(rt.MODE_RESERVED), "e_m3")
    s.dump(H_EMPTY, SPAN_BYTES, "e_hits")
    # CSR readback
    s.w(CSR_RT_CAM_BASE, 0xFFFF_FFFF)
    s.r(CSR_RT_CAM_BASE, "rb_cam")
    s.w(CSR_RT_SPAN, 0xDEAD_BEEF)
    s.r(CSR_RT_SPAN, "rb_span")
    s.w("RT_CTRL", (T_MIN << 16) | 0xF8)        # mode 3 + fp_en + rg flags, no go
    s.r("RT_CTRL", "rb_ctrl_f8")
    s.w("RT_CTRL", (T_MIN << 16) | 0x08)        # mode 1, no go
    s.r("RT_CTRL", "rb_ctrl_08")
    # Raygen under active VGA scanout: same hits, zero underruns
    s.rt_regs(cam=cam_off(0), span=sc.SPAN_A, hit=H_SC)
    s.w("CTRL", 1 << 2)
    s.go_rt(ctrl(rt.MODE_RAYGEN), "scan_rg")
    s.dump(H_SC, SPAN_BYTES, "scan_hits")
    s.underrun("scan_ur")
    return s


def build_fx0():
    mem = base_mem()
    s = Script(mem, frame_en=False)
    legacy_prefix(s)
    # fp_en and mode bits must be ignored: from_prim rays trace as plain rays, mode 1 runs mode 0
    s.rt_regs(bvh=sc.SF_BVH, tri=sc.SF_TRI, ray=sc.SF_RAY, count=8, hit=H_FPX)
    s.go_rt(ctrl(rt.MODE_RAYBUF, fp_en=True), "fpx")
    s.dump(H_FPX, 64 + GUARD, "fpx_hits")
    s.rt_regs(hit=H_MX)
    s.go_rt(ctrl(rt.MODE_RAYGEN, rg_any_hit=True), "mx")
    s.dump(H_MX, 64 + GUARD, "mx_hits")
    t_min_case(s)
    s.w(CSR_RT_CAM_BASE, 0x1AB_CDEF)
    s.r(CSR_RT_CAM_BASE, "rb_cam")
    s.w(CSR_RT_SPAN, 0xDEAD_BEEF)
    s.r(CSR_RT_SPAN, "rb_span")
    s.w("RT_CTRL", (T_MIN << 16) | 0xF8)
    s.r("RT_CTRL", "rb_ctrl_f8")
    return s


@pytest.fixture(scope="module")
def fx1():
    s = build_fx1()
    res, _ = simulate("rt_frame_unit_fx1", s, rt_frame_en=1)
    return s, res


@pytest.fixture(scope="module")
def fx0():
    s = build_fx0()
    res, _ = simulate("rt_frame_unit_fx0", s, rt_frame_en=0)
    return s, res


def _cmp(s, res, tag):
    assert tag in res, f"{tag}: not dumped (simulation stopped early?)"
    got, want = res[tag], s.exp[tag]
    assert got == want, f"{tag}: {first_diff(got, want)}"


def _ovf(res, tag):
    return (res[tag]["ctrl"] >> 8) & 0xFF


# ---------------------------------------------------------------------------------------------

def test_legacy_mode_with_frame_en(fx1, fx0):
    s1, r1 = fx1
    s0, r0 = fx0
    check_go(r1, "leg")
    check_go(r0, "leg")
    _cmp(s1, r1, "leg_hits")
    _cmp(s0, r0, "leg_hits")
    assert r1["leg_hits"] == r0["leg_hits"]
    assert r1["leg"]["cycles"] > 1000
    assert r1["leg"]["cycles"] == r0["leg"]["cycles"], \
        f"go->IRQ cycles differ: RT_FRAME_EN=1 {r1['leg']['cycles']} vs 0 {r0['leg']['cycles']}"
    assert _ovf(r1, "leg") == 0


def test_raygen_span_bit_exact(fx1):
    s, r = fx1
    for tag in ("rg", "cl"):
        check_go(r, tag)
        assert _ovf(r, tag) == s.exp[tag]
    _cmp(s, r, "rg_hits")
    _cmp(s, r, "cl_hits")
    # Writes while busy were ignored
    assert r["rg_span_rb"] == sc.SPAN_A.pack()
    assert r["rg_cam_rb"] & 0x1FF_FFFF == RAMA + sc.CAM_BASE
    assert r["rg_hit_rb"] & 0x1FF_FFFF == RAMA + H_RG
    assert r["rg_bvh_rb"] & 0x1FF_FFFF == RAMA + sc.SA_BVH
    assert (r["rg"]["ctrl"] >> 3) & 3 == rt.MODE_RAYGEN, "CTRL mode written while busy"
    _cmp(s, r, "rg_stray")
    # The test exercises what it claims: a mix of hits/misses and at least one clamped direction
    tris = {h[1] for h in sc.hits(s.exp["rg_hits"][:512])}
    assert len(tris) >= 3, tris
    dirs = [rt.raygen_dir(sc.CAM_CLAMP, x, y) for _, x, y in rt.span_pixels(sc.SPAN_A)]
    assert any(abs(c) == 16384 for d in dirs for c in d) and any(abs(d[0]) < 16384 for d in dirs)


def test_raygen_any_hit_cull(fx1):
    s, r = fx1
    for tag in ("ah", "cb", "ahcb"):
        check_go(r, tag)
        _cmp(s, r, f"{tag}_hits")
    assert s.exp["ah_hits"] != s.exp["rg_hits"] and s.exp["cb_hits"] != s.exp["rg_hits"]


def test_raygen_random_cameras(fx1):
    s, r = fx1
    for k in range(N_RND_CAMS):
        check_go(r, f"rnd{k}_rg")
        check_go(r, f"rnd{k}_sh")
        _cmp(s, r, f"rnd{k}_rg_hits")
        _cmp(s, r, f"rnd{k}_sh_hits")


def test_from_prim_skip(fx1):
    s, r = fx1
    check_go(r, "fp0")
    check_go(r, "fp1")
    _cmp(s, r, "fp0_hits")
    _cmp(s, r, "fp1_hits")
    t0 = [h[1] for h in sc.hits(s.exp["fp0_hits"][:64])]
    t1 = [h[1] for h in sc.hits(s.exp["fp1_hits"][:64])]
    assert t0[1] == 7 and t1[1] == 9, "from_prim=7 must skip tri 7 only with fp_en"
    assert t1[5] == rt.MISS


def test_random_rays_from_prim(fx1):
    s, r = fx1
    check_go(r, "rr")
    _cmp(s, r, "rr_hits")


def test_shadow_pass_bit_exact(fx1):
    s, r = fx1
    for tag in ("sh_rg", "sh1", "sh2"):
        check_go(r, tag)
        assert _ovf(r, tag) == s.exp[tag]
    _cmp(s, r, "sh_rg_hits")
    _cmp(s, r, "sh1_hits")
    _cmp(s, r, "sh2_hits")
    assert r["sh2_hits"] == r["sh1_hits"], "second shadow pass changed the hit records"
    before, after = sc.hits(s.exp["sh_rg_hits"][:512]), sc.hits(s.exp["sh1_hits"][:512])
    assert all(b == a for b, a in zip(before, after) if b[1] == rt.MISS), "miss records rewritten"
    occ = sum(1 for h in after if h[1] != rt.MISS and h[1] & rt.SHADOW_BIT)
    lit = sum(1 for h in after if h[1] != rt.MISS and not h[1] & rt.SHADOW_BIT)
    assert occ > 0 and lit > 0, (occ, lit)


def test_stack_overflow_count(fx1):
    s, r = fx1
    check_go(r, "ovf")
    check_go(r, "ovf_clr")
    _cmp(s, r, "ovf_hits")
    _cmp(s, r, "ovf_clr_hits")
    assert s.exp["ovf"] >= 2
    assert _ovf(r, "ovf") == s.exp["ovf"], f"ovf_cnt RTL {_ovf(r, 'ovf')} != model {s.exp['ovf']}"
    assert (r["ovf_after_w1c"] >> 8) & 0xFF == s.exp["ovf"], "ovf_cnt cleared by a CTRL write without go"
    assert _ovf(r, "ovf_clr") == 0, "ovf_cnt not cleared by the next go"


def test_empty_span_and_reserved_mode(fx1):
    s, r = fx1
    for tag in ("e_w0_rg", "e_w0_sh", "e_h0_rg", "e_h0_sh", "e_m3"):
        g = check_go(r, tag)
        assert g["irq_status"] & 0x10, f"{tag}: no RT IRQ"
        assert g["cs"] == 0, f"{tag}: {g['cs']} chip A transactions, expected none"
        assert _ovf(r, tag) == 0
    _cmp(s, r, "e_hits")


def test_frame_csr_readback(fx1, fx0):
    _, r1 = fx1
    _, r0 = fx0
    assert r1["rb_cam"] == 0x1FF_FFFF
    assert r1["rb_span"] == 0xDEAD_BEEF
    assert r1["rb_ctrl_f8"] & 0xFFFF_00FF == (T_MIN << 16) | 0xF8, f"{r1['rb_ctrl_f8']:#x}"
    assert r1["rb_ctrl_08"] & 0xFFFF_00FF == (T_MIN << 16) | 0x08, f"{r1['rb_ctrl_08']:#x}"
    assert r0["rb_cam"] == 0 and r0["rb_span"] == 0
    assert r0["rb_ctrl_f8"] & 0xFFF8 == 0, f"RT_FRAME_EN=0 CTRL[15:3] = {r0['rb_ctrl_f8']:#x}"
    assert r0["rb_ctrl_f8"] >> 16 == T_MIN


def test_feature_off_ignores_new_bits(fx0):
    s, r = fx0
    for tag in ("fpx", "mx"):
        check_go(r, tag)
        assert r[tag]["ctrl"] & 0xFFF8 == 0
    _cmp(s, r, "fpx_hits")
    _cmp(s, r, "mx_hits")


def test_raygen_under_scanout_no_underrun(fx1):
    s, r = fx1
    check_go(r, "scan_rg")
    _cmp(s, r, "scan_hits")
    assert r["scan_hits"][:512] == s.exp["rg_hits"][:512]
    assert r["scan_ur"]["sticky"] == 0 and r["scan_ur"]["count"] == 0, r["scan_ur"]


def test_rt_frame_16x8_flow():
    """Reduced tb/rt_frame flow (16x16 took ~30 s): 16x8 region with background, lit and shadowed
    pixels, scanout active."""
    from rtfx_flow import run_flow
    st = run_flow("rt_frame_16x8", 128, 86, 16, 8)
    assert st["miss"] > 0 and st["lit"] > 0 and st["shadow"] > 0, st


def test_shadow_high_tri_ids(fx1):
    s, r = fx1
    for tag in ("hi_rg", "hi_sh", "hi_sh2"):
        check_go(r, tag)
        assert _ovf(r, tag) == s.exp[tag]
        _cmp(s, r, f"{tag}_hits")
    assert r["hi_sh2_hits"] == r["hi_sh_hits"], "second shadow pass changed the hit records"
    after = [h[1] for h in sc.hits(s.exp["hi_sh_hits"][:24 * 8])]
    assert 0xFFFE in after, "expected tri 0x7FFE shadowed (0xFFFE, not a miss)"
    assert any(t != rt.MISS and not t & rt.SHADOW_BIT and t > 0xFF for t in after)
    assert rt.MISS in after


def test_shadow_p_saturation(fx1):
    s, r = fx1
    check_go(r, "sat_sh")
    _cmp(s, r, "sat_hits")
    d = rt.raygen_dir(sc.CAM_SAT, 0, 0)
    P, _, t_max_s, n = rt.shadow_setup(sc.CAM_SAT, 0xFFFF, d)
    assert P[0] == 32767 and P[1] == -32768 and n >= 16 and t_max_s == 0xFFFF
    occ = [h[1] >> 15 for h in sc.hits(s.exp["sat_hits"][:32]) if h[1] != rt.MISS]
    assert 0 in occ and 1 in occ, occ
    assert s.exp["sat_hits"][16:24] == sc.sat_records()[16:24], "miss record must stay untouched"


def test_from_prim_high_ids(fx1):
    s, r = fx1
    check_go(r, "fp2")
    _cmp(s, r, "fp2_hits")
    t = [h[1] for h in sc.hits(s.exp["fp2_hits"][:64])]
    assert t[1] == 0x3FFE and t[2] == 0x3E07 and t[3] == 0x3E07 and t[4] == 0x0007, [hex(v) for v in t]


def test_shadow_light_at_p(fx1):
    s, r = fx1
    check_go(r, "n0_rg")
    check_go(r, "n0_sh")
    _cmp(s, r, "n0_hits")
    cam = rt.CameraRecord.unpack(s.init[sc.CAM_BASE + 32 * 5:sc.CAM_BASE + 32 * 6])
    t0 = sc.hits(s.exp["n0_hits"])[0][0]
    assert rt.shadow_setup(cam, t0, rt.raygen_dir(cam, 100, 60))[3] == 0, "pixel 0 must have n == 0"


def test_span_ends_at_x319(fx1):
    s, r = fx1
    check_go(r, "edge_rg")
    check_go(r, "edge_sh")
    assert sc.SPAN_EDGE.x0 + sc.SPAN_EDGE.w - 1 == 319 and sc.SPAN_EDGE.y0 + sc.SPAN_EDGE.h - 1 == 239
    _cmp(s, r, "edge_rg_hits")
    _cmp(s, r, "edge_sh_hits")
    tris = {h[1] for h in sc.hits(s.exp["edge_sh_hits"][:128])}
    assert rt.MISS in tris and len(tris) >= 3, tris


def test_t_min_zero_keeps_old(fx1, fx0):
    for s, r in (fx1, fx0):
        check_go(r, "tm1")
        check_go(r, "tm0")
        _cmp(s, r, "tm1_hits")
        _cmp(s, r, "tm0_hits")
        assert r["tm0"]["ctrl"] >> 16 == T_MIN_BIG, f"CTRL t_min after a 0 write: {r['tm0']['ctrl'] >> 16}"
        assert s.exp["tm0_hits"][:TM_RAYS * 8] == s.exp["tm1_hits"][:TM_RAYS * 8] != s.exp["leg_hits"][:TM_RAYS * 8]
