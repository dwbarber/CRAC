"""Fixed-point precision model for the CRAC RT unit (branch 14): slab test + Moller-Trumbore.

Not a bit-exact golden model yet; it fixes the formats the golden model and RTL will use.

Units: scene on an s16 integer grid (rt_bvh.quantize, |coord| <= G <= 16383), so e1 = v1 - v0
and e2 = v2 - v0 fit in s16. Ray origin O has OF fraction bits (OF = 0: s16 grid), direction D is
unit length in Q1.DF (s16 for DF = 14). t is measured in grid units along unit D.

Moller-Trumbore, integer form, two-sided:
    T = O - (v0 << OF)                      s(17+OF)
    P = D x e2   (exact, then >> sP)        MW bits      sP = DF + 17 - MW
    Q = T x e1   (exact, then >> sQ)        MW bits      sQ = 32 + OF - MW
    det = e1.P'   u_n = T.P'   v_n = D.Q'   t_n = e2.Q'
    if det < 0: negate det, u_n, v_n, t_n
    hit:  u_n >= 0, v_n >= 0, u_n + (v_n << (sQ - sP)) <= det << OF,
          t = t_n * 2^kt / det in (t_min, t_best), kt = DF - sP + sQ - OF
The divide is deferred: a candidate is compared as t_n << (kt + TF) < t_best_q * det (one
multiply), and t_best_q = floor(t * 2^TF) is recomputed by the divider only when a closer hit
is accepted. u, v (Q0.16) are divided once, for the final hit.

Slab test: inv = 1/D per component held float-like (IM-bit mantissa, exponent; d == 0 flagged)
or saturating fixed (s16 with IF fraction bits). t_near is rounded down and t_far up, then
widened by |t| >> (IM - 2) + 1 so mantissa rounding can never drop a box (conservative).
"""
from dataclasses import dataclass, replace
import math

import numpy as np

from . import rt_bvh


@dataclass(frozen=True)
class Fmt:
    DF: int = 14            # direction fraction bits (Q1.DF)
    OF: int = 0             # origin fraction bits
    MW: object = 24         # width of P', Q' after truncation (None = exact)
    TF: int = 4             # t_best fraction bits (grid / 2^TF)
    IM: int = 16            # 1/dir mantissa bits (float-like)
    INV: str = "float"      # "float" or "sat"
    IF: int = 7             # fraction bits of saturating s16 1/dir
    SL: object = None       # slab widening shift (None: IM - 2 for float, IF - 1 for sat)

    def shifts(self):
        if self.MW is None:
            return 0, 0
        return max(0, self.DF + 17 - self.MW), max(0, 32 + self.OF - self.MW)


# ----------------------------------------------------------------------------- ray quantization
def quant_rays(O, D, fmt, G_scale=1.0):
    """Float rays (world units * G_scale = grid) -> (O_int with OF bits, D_int Q1.DF)."""
    Oi = np.rint(O * G_scale * (1 << fmt.OF)).astype(np.int64)
    lim = (1 << 15) - 1 if fmt.DF <= 14 else (1 << (fmt.DF + 1)) - 1
    Di = np.clip(np.rint(D * (1 << fmt.DF)), -lim, lim).astype(np.int64)
    return Oi, Di


# ----------------------------------------------------------------------------- float reference
def mt_float(O, D, tris, t_min=1e-9, t_max=np.inf, chunk=256):
    """Closest hit, float64 two-sided MT, brute force. Returns tri (-1 miss), t, u, v."""
    v0 = tris[:, 0].astype(float); e1 = tris[:, 1] - v0; e2 = tris[:, 2] - v0
    n = len(O)
    tri = np.full(n, -1); tt = np.full(n, np.inf); uu = np.zeros(n); vv = np.zeros(n)
    tmax = np.broadcast_to(np.asarray(t_max, float), (n,))
    for a in range(0, n, chunk):
        o, d = O[a:a + chunk, None, :], D[a:a + chunk, None, :]
        P = np.cross(d, e2[None])
        det = (e1[None] * P).sum(-1)
        T = o - v0[None]
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / det
            u = (T * P).sum(-1) * inv
            Q = np.cross(T, e1[None])
            v = (d * Q).sum(-1) * inv
            t = (e2[None] * Q).sum(-1) * inv
        ok = (det != 0) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > t_min) & (t < tmax[a:a + chunk, None])
        t = np.where(ok, t, np.inf)
        k = t.argmin(1)
        r = np.arange(len(k))
        hit = np.isfinite(t[r, k])
        tri[a:a + chunk] = np.where(hit, k, -1)
        tt[a:a + chunk] = t[r, k]
        uu[a:a + chunk] = np.where(hit, u[r, k], 0)
        vv[a:a + chunk] = np.where(hit, v[r, k], 0)
    return tri, tt, uu, vv


# ----------------------------------------------------------------------------- fixed MT
WIDTHS = {}


def _note(name, x):
    if x.size:
        b = int(np.abs(x).max()).bit_length() + 1
        WIDTHS[name] = max(WIDTHS.get(name, 0), b)


def mt_fixed_terms(Oi, Di, tris, fmt):
    """Integer MT terms for every (ray, tri) pair. Oi, Di: (R,3); tris: (N,3,3) int grid."""
    sP, sQ = fmt.shifts()
    v0 = tris[:, 0]; e1 = tris[:, 1] - v0; e2 = tris[:, 2] - v0
    o, d = Oi[:, None, :], Di[:, None, :]
    T = o - (v0[None] << fmt.OF)
    P = np.cross(d, e2[None]) >> sP
    Q = np.cross(T, e1[None]) >> sQ
    det = (e1[None] * P).sum(-1)
    u_n = (T * P).sum(-1)
    v_n = (d * Q).sum(-1)
    t_n = (e2[None] * Q).sum(-1)
    _note("T", T); _note("P'", P); _note("Q'", Q); _note("det", det)
    _note("u_n", u_n); _note("v_n", v_n); _note("t_n", t_n)
    s = np.where(det < 0, -1, 1)
    return det * s, u_n * s, v_n * s, t_n * s, sP, sQ


def mt_fixed(Oi, Di, tris, fmt, t_min=0.0, t_max=None, chunk=128):
    """Closest hit with fixed-point MT (brute force). t_min/t_max in grid units.
    Returns tri (-1 miss), tq (t * 2^TF, floor), u16, v16 (Q0.16 floor)."""
    n = len(Oi)
    tri = np.full(n, -1); tq = np.full(n, -1, dtype=np.int64)
    u16 = np.zeros(n, np.int64); v16 = np.zeros(n, np.int64)
    if t_max is None:
        t_max = np.full(n, 1 << 17, np.int64)
    t_max = np.broadcast_to(np.asarray(t_max), (n,))
    for a in range(0, n, chunk):
        det, u_n, v_n, t_n, sP, sQ = mt_fixed_terms(Oi[a:a + chunk], Di[a:a + chunk], tris, fmt)
        kt = fmt.DF - sP + sQ - fmt.OF
        sv = sQ - sP
        lhs = u_n + (v_n << sv if sv >= 0 else v_n) if sv >= 0 else (u_n << -sv) + v_n
        rhs = det << fmt.OF if sv >= 0 else det << (fmt.OF - sv)
        ok = (det > 0) & (u_n >= 0) & (v_n >= 0) & (lhs <= rhs)
        # t in grid units as exact rational t_n * 2^kt / det; rank with long double
        with np.errstate(divide="ignore", invalid="ignore"):
            tl = t_n.astype(np.longdouble) * np.longdouble(2.0) ** kt / det.astype(np.longdouble)
        tm = t_max[a:a + chunk, None]
        ok &= (tl > t_min) & (tl < tm)
        tqa = np.where(ok, np.floor(tl * (1 << fmt.TF)), np.inf)
        k = tqa.argmin(1)
        r = np.arange(len(k))
        hit = np.isfinite(tqa[r, k])
        tri[a:a + chunk] = np.where(hit, k, -1)
        tq[a:a + chunk] = np.where(hit, tqa[r, k], -1).astype(np.int64)
        with np.errstate(divide="ignore", invalid="ignore"):
            dd = (det[r, k] << fmt.OF).astype(np.longdouble)
            uf = u_n[r, k] / dd
            vf = (v_n[r, k].astype(np.longdouble) * np.longdouble(2.0) ** sv) / dd
        u16[a:a + chunk] = np.where(hit, np.floor(uf * 65536), 0).astype(np.int64)
        v16[a:a + chunk] = np.where(hit, np.floor(vf * 65536), 0).astype(np.int64)
    return tri, tq, u16, v16


# ----------------------------------------------------------------------------- slab test
def inv_dir(d_int, fmt):
    """1/d_real (t per grid unit) for d_real = d_int / 2^DF. Returns (mant, exp): inv ~ mant * 2^exp.
    d == 0 returns None: the slab test then only checks lo <= O <= hi on that axis."""
    if d_int == 0:
        return None
    d = d_int
    if fmt.INV == "sat":
        lim = (1 << 15) - 1
        m = max(-lim, min(lim, round((1 << fmt.DF) * (1 << fmt.IF) / d)))
        return m, -fmt.IF
    x = (1 << fmt.DF) / d
    e = math.frexp(abs(x))[1] - fmt.IM                     # mant in [2^(IM-1), 2^IM)
    m = round(abs(x) / 2.0 ** e)
    if m >= (1 << fmt.IM):
        m >>= 1; e += 1
    return (m if x > 0 else -m), e


def ray_inv(Di, fmt):
    return [inv_dir(int(c), fmt) for c in Di]


def slab(box, Oi, inv, fmt, t_best_q):
    """Conservative slab test. box: 6 ints (min xyz, max xyz). Returns (hit, t_near_q)."""
    TF, OF = fmt.TF, fmt.OF
    slack = fmt.SL if fmt.SL is not None else ((fmt.IM - 2) if fmt.INV == "float" else fmt.IF - 1)
    near, far = -(1 << 40), 1 << 40
    for a in range(3):
        if inv[a] is None:                                 # axis-parallel: inside the slab or miss
            if not ((box[a] << OF) <= Oi[a] <= (box[a + 3] << OF)):
                return False, near
            continue
        m, e = inv[a]
        sh = e + TF - OF
        t0 = ((box[a] << OF) - Oi[a]) * m
        t1 = ((box[a + 3] << OF) - Oi[a]) * m
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        if sh >= 0:
            lo <<= sh; hi <<= sh
        else:
            lo = lo >> -sh                                  # floor
            hi = -((-hi) >> -sh)                            # ceil
        lo -= (abs(lo) >> slack) + 1
        hi += (abs(hi) >> slack) + 1
        near = max(near, lo); far = min(far, hi)
    near = max(near, 0)
    return near <= min(far, t_best_q), near


def trace_bvh(bvh, Oi, Di, fmt, t_min=0.0, t_max_q=None, any_hit=False, stack_tnear=True, tri_bytes=32):
    """Fixed-point traversal of one ray. Returns dict(tri, tq, nodes, tris, depth)."""
    inv = ray_inv(Di, fmt)
    tbq = (1 << 17 << fmt.TF) if t_max_q is None else int(t_max_q)
    best = -1
    stack = [(0, 0)]
    nodes = tris_tested = depth = 0
    O1, D1 = Oi[None], Di[None]
    while stack:
        idx, tn = stack.pop()
        if stack_tnear and tn > tbq:
            continue
        nodes += 1
        b0, b1, r0, r1 = bvh.nodes[idx]
        h0, n0 = slab(b0, Oi, inv, fmt, tbq)
        h1, n1 = slab(b1, Oi, inv, fmt, tbq)
        kids = [(n0, r0)] if h0 else []
        if h1:
            kids.append((n1, r1))
        kids.sort(key=lambda k: k[0])                     # nearest child first
        inner = []
        for tn_k, r in kids:
            if r[0] == "N":
                inner.append((r[1], tn_k))
                continue
            first, cnt = r[1], r[2]
            if cnt == 0:
                continue
            tris_tested += cnt
            tri, tq, _, _ = mt_fixed(O1, D1, bvh.tris[first:first + cnt], fmt, t_min=t_min,
                                     t_max=np.array([tbq / (1 << fmt.TF)]))
            if tri[0] >= 0 and tq[0] < tbq:
                tbq, best = int(tq[0]), first + int(tri[0])
                if any_hit:
                    return dict(tri=best, tq=tbq, nodes=nodes, tris=tris_tested, depth=depth)
        stack.extend(reversed(inner))                     # far pushed first, near popped next
        depth = max(depth, len(stack))
    return dict(tri=best, tq=tbq if best >= 0 else -1, nodes=nodes, tris=tris_tested, depth=depth)


def burst_clk(nbytes, cap=32):
    """PSRAM read cost in 50 MHz core clocks: (32 + 4 N) per CE# burst of N <= cap bytes."""
    full, rest = divmod(nbytes, cap)
    return full * (32 + 4 * cap) + ((32 + 4 * rest) if rest else 0)


# ----------------------------------------------------------------------------- comparisons
def compare(ref, fix, fmt):
    """ref = mt_float output, fix = mt_fixed output (same tri indexing)."""
    rt, rtt, ru, rv = ref
    ft, ftq, fu, fv = fix
    hr, hf = rt >= 0, ft >= 0
    both = hr & hf
    same = both & (rt == ft)
    t_f = ftq / (1 << fmt.TF)
    rel = np.abs(t_f[same] - rtt[same]) / np.maximum(rtt[same], 1e-9)
    # wrong tri but same depth within 1 grid unit = coincident/edge tie (benign)
    wrong = both & (rt != ft)
    tie = wrong & (np.abs(t_f - np.where(both, rtt, 0)) <= 1.0)
    return dict(
        rays=len(rt), hits=int(hr.sum()),
        hitmiss=int((hr != hf).sum()),
        false_miss=int((hr & ~hf).sum()), false_hit=int((~hr & hf).sum()),
        wrong_tri=int(wrong.sum()), wrong_nontie=int((wrong & ~tie).sum()),
        t_rel_max=float(rel.max()) if rel.size else 0.0,
        t_rel_mean=float(rel.mean()) if rel.size else 0.0,
        uv_err_max=float(max(np.abs(fu[same] / 65536 - ru[same]).max(initial=0),
                             np.abs(fv[same] / 65536 - rv[same]).max(initial=0))),
    )


def crack_rays(qtris, eye, per_edge=5, seed=1):
    """Rays from eye to points on interior shared edges whose two faces both face the eye.
    A closed mesh must be hit by every such ray (direction quantization keeps it interior)."""
    rng = np.random.default_rng(seed)
    v0 = qtris[:, 0].astype(float)
    n = np.cross(qtris[:, 1] - v0, qtris[:, 2] - v0)
    cen = qtris.mean(1)
    edges = {}
    for t, tri in enumerate(qtris):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            k = tuple(sorted((tuple(tri[a]), tuple(tri[b]))))
            edges.setdefault(k, []).append(t)
    P = []
    for (pa, pb), ts in edges.items():
        if len(ts) != 2:
            continue
        pa, pb = np.array(pa, float), np.array(pb, float)
        mid = 0.5 * (pa + pb)
        d = mid - eye
        f = [np.dot(n[t], d) for t in ts]
        if not (f[0] * f[1] > 0):                          # both front or both back: interior
            continue
        if min(abs(f[0]), abs(f[1])) < 1e-3 * np.linalg.norm(n[ts[0]]) * np.linalg.norm(d):
            continue
        for s in np.concatenate([[0.01, 0.99], 0.02 + 0.96 * rng.random(per_edge - 2)]):
            P.append(pa + s * (pb - pa) * 1.0)
    P = np.array(P)
    D = P - eye
    D /= np.linalg.norm(D, axis=1, keepdims=True)
    return np.broadcast_to(eye, D.shape).copy(), D
