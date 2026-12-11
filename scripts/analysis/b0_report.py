#!/usr/bin/env python3
"""B0 performance & UV-trace modeling report for CRAC Stage B Checkpoint 1.

Runs completely locally on Python golden models:
  1. Clock-accurate arbiter simulation (`arbiter.sim_stage_b`) at 25 and 50 MHz SCK with 0%/50%/100% texel traffic.
  2. Real UV-trace texture cache simulation (`raster.Renderer` + `shader.STAGE_B_SHADERS`) on a 512-tri
     textured torus (~76.8k covered pixels) for 4 bpp vs 2 bpp with no cache, 16-entry per-span cache,
     and 16-entry persistent cache.
  3. Reference scene (`500` tris, `76,800` fragments) fps matrix for Checkpoint 1 (25 vs 50 MHz SCK,
     0%/50%/100% textured, 2 bpp vs 4 bpp, uncached vs 16-entry per-span cache), checking Gate GB4.
  4. Model triangle UV storage comparison (32 B Stage A vs packed 32 B vs 48 B vs 64 B).
"""
import math
import sys
from pathlib import Path
import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "model"))

from cracmodel import arbiter, fixed, geom, raster, record, shader  # noqa: E402


def build_textured_torus_records(nu=32, nv=8, scale=1.55, dist=3.2):
    """Build ~512 textured screen-space triangles filling ~76.8k pixels with wrapped UVs 0..255."""
    verts, norms, uvs = [], [], []
    R, r = 1.0, 0.45
    for i in range(nu):
        u_ang = 2 * math.pi * i / nu
        for j in range(nv):
            v_ang = 2 * math.pi * j / nv
            c = np.array([math.cos(u_ang), math.sin(u_ang), 0.0])
            n = np.array([math.cos(v_ang) * c[0], math.cos(v_ang) * c[1], math.sin(v_ang)])
            verts.append((R * c + r * n) * scale)
            norms.append(n)
            # Tile texture cleanly across the torus without hitting exact 256 overflow at vertices
            uu = ((i * 255) // nu) * 256
            vv = ((j * 255) // nv) * 256
            uvs.append((uu, vv))
    verts = np.array(verts)
    norms = np.array(norms)

    cx, sx = math.cos(0.6), math.sin(0.6)
    cy, sy = math.cos(0.4), math.sin(0.4)
    rot = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    p = verts @ rot.T + np.array([0.0, 0.0, dist])
    nrm = norms @ rot.T
    L = np.array([-0.5, 0.6, -0.65]); L /= np.linalg.norm(L)
    px = 160.0 + 260.0 * p[:, 0] / p[:, 2]
    py = 120.0 - 260.0 * p[:, 1] / p[:, 2]
    pz = np.clip((p[:, 2] - 1.5) / 5.0, 0.0, 1.0)

    recs = []
    tid = 0
    for i in range(nu):
        for j in range(nv):
            i1 = (i + 1) % nu
            j1 = (j + 1) % nv
            a, b, c_i, d = i * nv + j, i1 * nv + j, i1 * nv + j1, i * nv + j1
            for tri in ((a, b, c_i), (a, c_i, d)):
                fn = np.cross(p[tri[1]] - p[tri[0]], p[tri[2]] - p[tri[0]])
                fn_len = np.linalg.norm(fn)
                if fn_len < 1e-12:
                    continue
                fn /= fn_len
                centroid = (p[tri[0]] + p[tri[1]] + p[tri[2]]) / 3.0
                if np.dot(fn, -centroid) <= 0:
                    continue
                idx = list(tri)
                vs = []
                for k_v in idx:
                    inten = 0.18 + 0.82 * max(0.0, float(np.dot(nrm[k_v], L)))
                    vs.append(
                        record.Vertex(
                            fixed.s11_4(px[k_v]),
                            fixed.s11_4(py[k_v]),
                            fixed.u0_16(pz[k_v]),
                            fixed.u0_8(min(inten, 0.999)),
                            u=uvs[k_v][0] & 0xFFFF,
                            v=uvs[k_v][1] & 0xFFFF,
                        )
                    )
                xs = [fixed.from_fixed(v.x, 4, 16, True) for v in vs]
                ys = [fixed.from_fixed(v.y, 4, 16, True) for v in vs]
                area2 = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (ys[1] - ys[0]) * (xs[2] - xs[0])
                if area2 < 0:
                    vs[1], vs[2] = vs[2], vs[1]
                h = record.Header(
                    pal_base=0,
                    ramp_log2=1,
                    has_uv=True,
                    gouraud=True,
                    z_test=True,
                    z_write=True,
                    dither=True,
                    shader=True,
                    cull_back=True,
                    tri_id=tid & 0xFFF,
                )
                recs.append((h, vs))
                tid += 1
    return recs


def make_checker_texture(bpp=4):
    """Create a 256x256 indexed checkerboard/gradient texture packed at 4 bpp or 2 bpp."""
    yy, xx = np.mgrid[0:256, 0:256]
    if bpp == 4:
        texel = (((xx >> 4) ^ (yy >> 4)) & 3) * 4 + ((xx >> 5) & 3)
        even = texel[:, 0::2] & 0xF
        odd = texel[:, 1::2] & 0xF
        return ((odd << 4) | even).astype(np.uint8).tobytes()
    texel = ((xx >> 4) ^ (yy >> 4)) & 3
    p0 = texel[:, 0::4] & 3
    p1 = texel[:, 1::4] & 3
    p2 = texel[:, 2::4] & 3
    p3 = texel[:, 3::4] & 3
    return ((p3 << 6) | (p2 << 4) | (p1 << 2) | p0).astype(np.uint8).tobytes()


def measure_uv_cache_miss_rates():
    """Run real raster UV traces to measure miss rates with/without a 16-entry byte cache."""
    recs = build_textured_torus_records()
    results = {}
    for bpp, sh_prog in ((4, shader.TEX_4BPP_SHADE), (2, shader.TEX_2BPP_SHADE)):
        tex_mem = make_checker_texture(bpp=bpp)
        ref_img = None
        for cache_sz, scope, label in (
            (0, "span", "uncached"),
            (1, "span", "1-byte"),
            (16, "span", "16-span"),
            (16, "frame", "16-frame"),
        ):
            stats = {}
            rnd = raster.Renderer(
                prog=sh_prog, plen=len(sh_prog), uv_en=True,
                tex_mem=tex_mem, tex_bpp=bpp, tex_cache=cache_sz,
                cache_scope=scope, tex_stats=stats,
            )
            img, frags = rnd.frame(recs)
            if ref_img is None:
                ref_img = img
            else:
                assert np.array_equal(img, ref_img), f"cache changed pixels for bpp={bpp} {label}"
            px = max(stats.get("tex_pixels", 0), 1)
            misses = stats.get("tex_misses", 0)
            results[(bpp, label)] = dict(
                tris=len(recs), frags=frags, zpass_px=px, misses=misses, miss_rate=misses / px
            )
    return results


def main():
    print("=== 1. Clock-Accurate Arbiter Link Simulation (sim_stage_b) ===")
    for sck, chunk, wm, cap in ((25, 16, 48, 32), (50, 32, 40, 64)):
        for frac in (0.0, 0.5, 1.0):
            res = arbiter.sim_stage_b(sck, chunk, wm, cap, tex_frac=frac)
            print(
                f"SCK={sck:2d}MHz cap={cap:2d}B tex={int(frac*100):3d}% -> "
                f"min_lvl={res['min_level']:4.0f}B underruns={res['underruns']} "
                f"so_share={res['so_share']:.3f} gpu_share={res['gpu_share']:.3f} "
                f"max_cs={res['max_cs_us']:.2f}us"
            )

    print("\n=== 2. Real UV-Trace Cache Hit/Miss Rates (512-tri Textured Torus) ===")
    uv_stats = measure_uv_cache_miss_rates()
    for (bpp, label), st in uv_stats.items():
        hit_pct = (1.0 - st["miss_rate"]) * 100.0
        print(
            f"{bpp} bpp  {label:8s}: tris={st['tris']} zpass_px={st['zpass_px']:6d} "
            f"misses={st['misses']:6d}  miss_rate={st['miss_rate']:.3f} (hit {hit_pct:4.1f}%)"
        )

    print("\n=== 3. Reference Scene FPS Matrix (500 tris, 76,800 frags, 48 B tri, 16 objs) ===")
    print(f"{'SCK':>5s} {'BPP':>4s} {'Cache':>11s} {'Tex%':>5s} {'Miss%':>6s} {'MClk':>6s} {'FPS (lo..hi)':>14s} {'GB4':>5s}")
    for sck, cap in ((25, 32), (50, 64)):
        for bpp in (4, 2):
            for cache_label, miss_r in (
                ("none (0)", 1.0),
                ("16-span", uv_stats[(bpp, "16-span")]["miss_rate"]),
            ):
                for frac in (0.0, 0.5, 1.0):
                    eff_miss = miss_r if frac > 0 else 0.0
                    m = arbiter.frame_stage_b(
                        ntri=500, frags=76800, cap=cap, tex_frac=frac,
                        bpp=bpp, miss_rate=eff_miss, tri_bytes=48, n_objs=16, sck_mhz=sck,
                    )
                    gb4 = "PASS" if (sck == 50 and m["fps_lo"] >= 10.0) else ("n/a" if sck == 25 else "FAIL")
                    print(
                        f"{sck:3d}M  {bpp:2d}b  {cache_label:11s} {int(frac*100):4d}% "
                        f"{eff_miss*100:5.1f}% {m['total_clks']/1e6:6.2f} "
                        f"{m['fps_lo']:5.1f}..{m['fps_hi']:4.1f}  {gb4:>5s}"
                    )

    print("\n=== 4. Model Triangle Storage Options (500 tris, 18 B+ overhead) ===")
    for name, tb in (
        ("Stage A baseline (no UV)", 32),
        ("Packed 32 B (narrow/shared)", 32),
        ("48 B (Stage A + u8.8/v8.8 UV + pad)", 48),
        ("64 B (48 B + future tangents/RGBA)", 64),
    ):
        c25 = arbiter.tri_fetch_clks(tb, cap=32)
        c50 = arbiter.tri_fetch_clks(tb, cap=64)
        base50 = arbiter.tri_fetch_clks(32, cap=64)
        print(
            f"{name:36s}: {tb:2d} B | @25M(cap32)={c25:3d} clk | "
            f"@50M(cap64)={c50:3d} clk (+{c50-base50:2d} clk/tri = +{(c50-base50)*500/1e3:.1f}k clk/frame)"
        )


if __name__ == "__main__":
    main()
