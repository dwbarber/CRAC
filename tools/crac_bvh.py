#!/usr/bin/env python3
"""crac_bvh.py: BVH2 builder, quantizer and reference traversal for the planned ray-tracing unit.

The hardware node is 32 bytes and holds two children (2 x 6 x 16-bit box + 2 x 32-bit reference),
so one fetch tests both child boxes. The final bit layout and fixed-point scale are not decided
yet, so the byte layout is a swappable table (Layout): serialize() / deserialize() take one, and
PROVISIONAL is only a placeholder until the RT unit's format is fixed.

  build(verts, tris)            binned SAH top-down build -> Bvh (flat, depth-first)
  fit_grid(verts) / quantize()  conservative integer boxes on a 2^bits grid
  intersect / trace             float reference traversal (closest hit, nearer child first)
  intersect_brute               all-triangle reference
  validate                      structural and containment checks (float and quantized)
  serialize / deserialize       nodes + triangles -> bytes through a Layout table

Node layout: Bvh.nodes[i] = (Child, Child), pre-order depth-first, root = node 0. The root is
always an inner node with two children. Each Child is one of
  inner   node > 0, count == 0      node = index into Bvh.nodes (always > the parent's index;
                                    child 0's inner node, if any, is the parent index + 1)
  leaf    node == 0, count > 0      triangles Bvh.tri_order[first:first + count]
  empty   node == 0, count == 0     box inverted (lo = +inf, hi = -inf; quantized lo = 2^bits-1,
                                    hi = 0). Only the root has empty children (scenes of 0 or 1
                                    triangle). Traversal skips empties by reference, not by box.
Node 0 is never a child, so node == 0 doubles as "not an inner node".

Ray hits are closest t > 0 (and < tmax); equal t resolves to the lower triangle id, in both the
BVH and the brute-force path. Triangles are two-sided; zero-area triangles never hit.

Usage:
  crac_bvh.py MESH.obj [--max-leaf 4] [--bins 16] [--stats] [--res 64]
"""
import argparse, math, sys
from collections import Counter
from typing import NamedTuple
import numpy as np

INF = math.inf


class Child(NamedTuple):
    lo: tuple           # box min (x, y, z), floats
    hi: tuple           # box max
    node: int           # inner: index into Bvh.nodes; 0 otherwise
    first: int          # leaf: first slot in Bvh.tri_order
    count: int          # leaf: triangle count; 0 for inner and empty


EMPTY = Child((INF,) * 3, (-INF,) * 3, 0, 0, 0)


class Bvh(NamedTuple):
    nodes: list               # [(Child, Child)]
    tri_order: np.ndarray     # triangle permutation; leaf ranges index into it


class QBoxes(NamedTuple):
    lo: np.ndarray            # (K, 2, 3) int64, grid coordinates
    hi: np.ndarray
    origin: np.ndarray        # q = (p - origin) * scale
    scale: np.ndarray
    bits: int


def _area(lo, hi):
    d = np.maximum(np.asarray(hi, float) - np.asarray(lo, float), 0.0)
    return 2.0 * (d[..., 0] * d[..., 1] + d[..., 1] * d[..., 2] + d[..., 2] * d[..., 0])


def _split(idx, cen, tlo, thi, bins, sah):
    """Split idx (n >= 2) into two non-empty parts, keeping relative order within each."""
    c = cen[idx]
    cmin = c.min(0)
    ext = c.max(0) - cmin
    if sah and ext.max() > 0:
        best = None
        for a in range(3):
            if ext[a] <= 0:
                continue
            b = np.minimum(((c[:, a] - cmin[a]) / ext[a] * bins).astype(np.int64), bins - 1)
            cnt = np.bincount(b, minlength=bins)
            blo, bhi = np.full((bins, 3), INF), np.full((bins, 3), -INF)
            np.minimum.at(blo, b, tlo[idx])
            np.maximum.at(bhi, b, thi[idx])
            llo, lhi = np.minimum.accumulate(blo), np.maximum.accumulate(bhi)
            rlo, rhi = np.minimum.accumulate(blo[::-1])[::-1], np.maximum.accumulate(bhi[::-1])[::-1]
            nl = np.cumsum(cnt)[:-1]
            nr = len(idx) - nl
            cost = _area(llo[:-1], lhi[:-1]) * nl + _area(rlo[1:], rhi[1:]) * nr
            cost[(nl == 0) | (nr == 0)] = INF
            k = int(np.argmin(cost))
            if best is None or cost[k] < best[0]:
                best = (cost[k], b <= k)
        m = best[1]
        return idx[m], idx[~m]
    # median split on the widest centroid axis (also the fallback when all centroids coincide)
    o = np.argsort(c[:, int(np.argmax(ext))], kind="stable")
    h = len(idx) // 2
    return idx[o[:h]], idx[o[h:]]


def build(verts, tris, max_leaf=4, bins=16, method="sah"):
    """Top-down build. method="sah" (binned SAH) or "median" (for comparison)."""
    assert max_leaf >= 1 and bins >= 2 and method in ("sah", "median")
    verts = np.asarray(verts, float).reshape(-1, 3)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    p = verts[tris]
    tlo, thi = p.min(1), p.max(1)
    cen = (tlo + thi) * 0.5
    order = np.arange(len(tris))
    nodes = []

    def child(first, n, node=0):
        ids = order[first:first + n]
        return Child(tuple(tlo[ids].min(0).tolist()), tuple(thi[ids].max(0).tolist()),
                     node, 0 if node else first, 0 if node else n)

    stack = [(None, 0, 0, len(tris))]           # (parent, slot, first, n) -> becomes an inner node
    while stack:
        parent, slot, first, n = stack.pop()
        me = len(nodes)
        nodes.append([EMPTY, EMPTY])
        if parent is not None:
            nodes[parent][slot] = child(first, n, me)
        if n >= 2:
            l, r = _split(order[first:first + n], cen, tlo, thi, bins, method == "sah")
            order[first:first + n] = np.concatenate([l, r])
            parts = [(first, len(l)), (first + len(l), len(r))]
        else:
            parts = [(first, n)] if n else []
        pending = []
        for s, (f, c) in enumerate(parts):
            if c <= max_leaf:
                nodes[me][s] = child(f, c)
            else:
                pending.append((me, s, f, c))
        stack.extend(reversed(pending))         # child 0 subtree is emitted first
    return Bvh([tuple(n) for n in nodes], order)


def depth(bvh):
    """Inner-node levels on the longest root-to-leaf path (root alone = 1)."""
    d = [1] * len(bvh.nodes)
    for i, n in enumerate(bvh.nodes):
        for c in n:
            if c.node:
                d[c.node] = d[i] + 1
    return max(d)


def sah_cost(bvh, c_node=1.0, c_tri=1.0):
    """c_node for the root fetch, plus each child weighted by area relative to the scene box."""
    lo = np.minimum(*[np.array(c.lo) for c in bvh.nodes[0]])
    hi = np.maximum(*[np.array(c.hi) for c in bvh.nodes[0]])
    a_root = float(_area(lo, hi)) or 1.0
    cost = c_node
    for n in bvh.nodes:
        for c in n:
            if c.node or c.count:
                cost += float(_area(c.lo, c.hi)) / a_root * (c_node if c.node else c.count * c_tri)
    return cost


def fit_grid(verts, bits=16):
    """(origin, scale): uniform scale so the largest scene axis spans 0..2^bits-1 exactly."""
    verts = np.asarray(verts, float).reshape(-1, 3)
    top = (1 << bits) - 1
    if not len(verts):
        return np.zeros(3), 1.0
    origin = verts.min(0)
    ext = float((verts.max(0) - origin).max())
    scale = top / ext if ext > 0 else 1.0
    while ext * scale > top:                    # keep the far corner inside the grid
        scale = math.nextafter(scale, 0.0)
    return origin, scale


def to_grid(p, origin, scale):
    return (np.asarray(p, float) - origin) * scale


def quantize(bvh, origin, scale, bits=16):
    """Conservative integer boxes: lo rounded down, hi rounded up, clamped to 0..2^bits-1."""
    top = (1 << bits) - 1
    origin, scale = np.asarray(origin, float), np.broadcast_to(np.asarray(scale, float), (3,))
    lo = np.array([[c.lo for c in n] for n in bvh.nodes]).reshape(-1, 2, 3)
    hi = np.array([[c.hi for c in n] for n in bvh.nodes]).reshape(-1, 2, 3)
    qlo = np.clip(np.floor(to_grid(lo, origin, scale)), 0, top).astype(np.int64)
    qhi = np.clip(np.ceil(to_grid(hi, origin, scale)), 0, top).astype(np.int64)
    empty = np.array([[c.node == 0 and c.count == 0 for c in n] for n in bvh.nodes]).reshape(-1, 2)
    qlo[empty], qhi[empty] = top, 0
    return QBoxes(qlo, qhi, origin, scale, bits)


def validate(bvh, verts, tris, quant=None, max_leaf=None, max_depth=64):
    """Raise ValueError on the first broken invariant; returns the tree depth."""
    def check(ok, msg):
        if not ok:
            raise ValueError(msg)
    verts = np.asarray(verts, float).reshape(-1, 3)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    m, k = len(tris), len(bvh.nodes)
    check(1 <= k <= max(1, 2 * m), f"{k} nodes for {m} triangles")
    check(np.array_equal(np.sort(bvh.tri_order), np.arange(m)), "tri_order is not a permutation")
    if quant is not None:
        top = (1 << quant.bits) - 1
        check(quant.lo.shape == quant.hi.shape == (k, 2, 3), "quantized box shape")
        qv = to_grid(verts, quant.origin, quant.scale)
        qvlo = np.clip(np.floor(qv), 0, top).astype(np.int64)
        qvhi = np.clip(np.ceil(qv), 0, top).astype(np.int64)
    slots, refs = np.zeros(m, int), np.zeros(k, int)
    for i, n in enumerate(bvh.nodes):
        for s, c in enumerate(n):
            where = f"node {i} child {s}"
            lo, hi = np.array(c.lo), np.array(c.hi)
            if c.node:
                check(i < c.node < k and c.count == 0, f"{where}: bad inner reference {c.node}")
                refs[c.node] += 1
                inner = [(np.array(g.lo), np.array(g.hi)) for g in bvh.nodes[c.node]
                         if g.node or g.count]
                check(all((lo <= a).all() and (b <= hi).all() for a, b in inner),
                      f"{where}: box does not contain node {c.node}")
                if quant is not None:
                    check(all((quant.lo[i, s] <= quant.lo[c.node, t]).all()
                              and (quant.hi[c.node, t] <= quant.hi[i, s]).all()
                              for t, g in enumerate(bvh.nodes[c.node]) if g.node or g.count),
                          f"{where}: quantized box does not contain node {c.node}")
            elif c.count:
                check(c.first + c.count <= m, f"{where}: leaf range out of bounds")
                check(max_leaf is None or c.count <= max_leaf, f"{where}: {c.count} triangles")
                slots[c.first:c.first + c.count] += 1
                vi = tris[bvh.tri_order[c.first:c.first + c.count]].ravel()
                check((lo <= verts[vi]).all() and (verts[vi] <= hi).all(),
                      f"{where}: box does not contain its triangles")
                if quant is not None:
                    check((quant.lo[i, s] <= qvlo[vi]).all() and (qvhi[vi] <= quant.hi[i, s]).all(),
                          f"{where}: quantized box does not contain its triangles")
            else:
                check(i == 0 and c == EMPTY, f"{where}: empty child outside the root or not inverted")
                check(quant is None or ((quant.lo[i, s] == top).all() and (quant.hi[i, s] == 0).all()),
                      f"{where}: quantized empty box not inverted")
            if quant is not None and (c.node or c.count):
                check((0 <= quant.lo[i, s]).all() and (quant.lo[i, s] <= quant.hi[i, s]).all()
                      and (quant.hi[i, s] <= top).all(), f"{where}: quantized box out of range")
    check((slots == 1).all(), "triangle slots not covered exactly once by leaves")
    check(refs[0] == 0 and (refs[1:] == 1).all(), "inner nodes not referenced exactly once")
    d = depth(bvh)
    check(d <= max_depth, f"depth {d} > {max_depth}")
    return d


def _mt(verts, tris, ids, o, d):
    """Moller-Trumbore on triangles ids; returns (t, u, v) arrays, t = inf on a miss."""
    p = verts[tris[ids]]
    v0 = p[:, 0]
    e1, e2 = p[:, 1] - v0, p[:, 2] - v0
    dot = lambda a, b: a[:, 0] * b[:, 0] + a[:, 1] * b[:, 1] + a[:, 2] * b[:, 2]
    pv = np.cross(d, e2)
    det = dot(e1, pv)
    s = o - v0
    q = np.cross(s, e1)
    with np.errstate(divide="ignore", invalid="ignore"):
        inv = 1.0 / det
        u = dot(s, pv) * inv
        v = dot(q, np.broadcast_to(d, q.shape)) * inv
        t = dot(e2, q) * inv
        hit = (det != 0) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0)
    return np.where(hit, t, INF), u, v


def _slab(lo, hi, o, inv, tmax):
    """Entry distance of the ray into box [lo, hi], or None. Near/far planes picked by ray
    sign, so an inverted box always misses. The far side gets a small relative margin so a
    triangle on a box face is never culled by rounding."""
    tn, tf = 0.0, tmax
    for a in range(3):
        if inv[a] is None:
            if not lo[a] <= o[a] <= hi[a]:
                return None
            continue
        n, f = (lo[a], hi[a]) if inv[a] > 0 else (hi[a], lo[a])
        tn = max(tn, (n - o[a]) * inv[a])
        tf = min(tf, (f - o[a]) * inv[a] * (1 + 1e-12))
    return tn if tn <= tf else None


def trace(bvh, verts, tris, orig, dir, tmax=INF):
    """Closest hit plus counters: ((t, tri_id, u, v) or None, nodes visited, triangle tests)."""
    verts = np.asarray(verts, float).reshape(-1, 3)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    o, d = tuple(float(x) for x in orig), tuple(float(x) for x in dir)
    od, dd = np.array(o), np.array(d)
    inv = [1.0 / x if x else None for x in d]
    best, best_t, best_id = None, tmax, -1
    visited = tests = 0
    stack = [(0, 0.0)]
    while stack:
        n, tn = stack.pop()
        if tn > best_t * (1 + 1e-12):
            continue
        visited += 1
        hits = []
        for c in bvh.nodes[n]:
            if c.node or c.count:
                t = _slab(c.lo, c.hi, o, inv, best_t * (1 + 1e-12))
                if t is not None:
                    hits.append((t, c))
        hits.sort(key=lambda h: h[0])
        for _, c in hits:
            if c.count:
                ids = bvh.tri_order[c.first:c.first + c.count]
                ts, us, vs = _mt(verts, tris, ids, od, dd)
                tests += c.count
                for j, tid in enumerate(ids.tolist()):
                    t = float(ts[j])
                    if t < tmax and (t < best_t or (t == best_t and tid < best_id)):
                        best, best_t, best_id = (t, tid, float(us[j]), float(vs[j])), t, tid
        for t, c in reversed(hits):             # far child pushed first, near child popped first
            if c.node:
                stack.append((c.node, t))
    return best, visited, tests


def intersect(bvh, verts, tris, orig, dir, tmax=INF):
    return trace(bvh, verts, tris, orig, dir, tmax)[0]


def intersect_brute(verts, tris, orig, dir, tmax=INF):
    verts = np.asarray(verts, float).reshape(-1, 3)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    t, u, v = _mt(verts, tris, np.arange(len(tris)), np.asarray(orig, float), np.asarray(dir, float))
    t = np.where(t < tmax, t, INF)
    if not len(t) or t.min() == INF:
        return None
    k = int(np.flatnonzero(t == t.min())[0])
    return float(t[k]), k, float(u[k]), float(v[k])


# ---------------------------------------------------------------- byte layout (swappable)
class Layout(NamedTuple):
    """node_size / tri_size: record sizes in bytes (zero padded). node_fields / tri_fields:
    (name, byte offset, struct code), little-endian. ref(child) -> int and unref(int) -> (node, first,
    count) encode a child reference. Node field names: c{0,1}_lo, c{0,1}_hi (3 grid ints each),
    c{0,1}_ref. Triangle field names: v0, v1, v2 (3 grid ints each), id."""
    node_size: int
    node_fields: tuple
    tri_size: int
    tri_fields: tuple
    ref: object
    unref: object

def _ref_provisional(c):
    """bit 31 = inner (node index in 30:0); else count in 31:24 (0 = empty), first in 23:0."""
    if c.node:
        return (1 << 31) | c.node
    assert c.count < 128 and c.first < (1 << 24)
    return (c.count << 24) | c.first

def _unref_provisional(r):
    return (r & 0x7FFFFFFF, 0, 0) if r >> 31 else (0, r & 0xFFFFFF, r >> 24)

PROVISIONAL = Layout(
    node_size=32,
    node_fields=(("c0_lo", 0, "<3H"), ("c0_hi", 6, "<3H"), ("c1_lo", 12, "<3H"), ("c1_hi", 18, "<3H"),
                 ("c0_ref", 24, "<I"), ("c1_ref", 28, "<I")),
    tri_size=20,
    tri_fields=(("v0", 0, "<3H"), ("v1", 6, "<3H"), ("v2", 12, "<3H"), ("id", 18, "<H")),
    ref=_ref_provisional, unref=_unref_provisional)

def _pack(size, fields, vals):
    import struct
    out = bytearray(size)
    for name, off, code in fields:
        v = vals[name]
        struct.pack_into(code, out, off, *(v if isinstance(v, (tuple, list)) else (v,)))
    return bytes(out)

def _unpack(data, fields):
    import struct
    out = {}
    for name, off, code in fields:
        v = struct.unpack_from(code, data, off)
        out[name] = v if len(v) > 1 else v[0]
    return out

def serialize(bvh, quant, verts, tris, layout=PROVISIONAL):
    """(node bytes, triangle bytes). Triangles are written in tri_order with grid-rounded vertices
    (nearest, clamped) and their original id; leaf ranges index this triangle array."""
    top = (1 << quant.bits) - 1
    nodes = bytearray()
    for i, n in enumerate(bvh.nodes):
        vals = {}
        for s, c in enumerate(n):
            vals[f"c{s}_lo"] = tuple(int(x) for x in quant.lo[i, s])
            vals[f"c{s}_hi"] = tuple(int(x) for x in quant.hi[i, s])
            vals[f"c{s}_ref"] = layout.ref(c)
        nodes += _pack(layout.node_size, layout.node_fields, vals)
    verts = np.asarray(verts, float).reshape(-1, 3)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    q = np.clip(np.rint(to_grid(verts, quant.origin, quant.scale)), 0, top).astype(np.int64)
    out = bytearray()
    for tid in bvh.tri_order.tolist():
        vals = {f"v{k}": tuple(int(x) for x in q[tris[tid, k]]) for k in range(3)}
        vals["id"] = tid
        out += _pack(layout.tri_size, layout.tri_fields, vals)
    return bytes(nodes), bytes(out)

def deserialize(node_bytes, tri_bytes, layout=PROVISIONAL):
    """-> (nodes: list of ((lo, hi, node, first, count), ...) per child, triangles: list of dicts)."""
    nodes = []
    for off in range(0, len(node_bytes), layout.node_size):
        f = _unpack(node_bytes[off:off + layout.node_size], layout.node_fields)
        nodes.append(tuple((f[f"c{s}_lo"], f[f"c{s}_hi"]) + layout.unref(f[f"c{s}_ref"]) for s in range(2)))
    tris = [_unpack(tri_bytes[off:off + layout.tri_size], layout.tri_fields)
            for off in range(0, len(tri_bytes), layout.tri_size)]
    return nodes, tris


def read_obj(path):
    """v and f lines only; polygons become triangle fans; negative indices are relative."""
    verts, tris = [], []
    with open(path) as f:
        for line in f:
            w = line.split()
            if not w:
                continue
            if w[0] == "v":
                verts.append([float(x) for x in w[1:4]])
            elif w[0] == "f":
                idx = [int(x.split("/")[0]) for x in w[1:]]
                idx = [i - 1 if i > 0 else len(verts) + i for i in idx]
                tris += [[idx[0], idx[i], idx[i + 1]] for i in range(1, len(idx) - 1)]
    return np.array(verts, float).reshape(-1, 3), np.array(tris, np.int64).reshape(-1, 3)


def camera_rays(verts, res):
    """Pinhole on +z looking down -z at a slightly enlarged xy footprint of the scene."""
    lo, hi = verts.min(0), verts.max(0)
    c, ext = (lo + hi) / 2, float((hi - lo).max()) or 1.0
    eye = np.array([c[0], c[1], hi[2] + 2 * ext])
    half = (hi[:2] - lo[:2]) / 2 * 1.1 + 1e-9
    for j in range(res):
        for i in range(res):
            target = np.array([c[0] + ((i + 0.5) / res * 2 - 1) * half[0],
                               c[1] + ((j + 0.5) / res * 2 - 1) * half[1], c[2]])
            yield eye, target - eye


def main(argv=None):
    ap = argparse.ArgumentParser(description="BVH2 builder statistics")
    ap.add_argument("mesh", help="OBJ file")
    ap.add_argument("--max-leaf", type=int, default=4)
    ap.add_argument("--bins", type=int, default=16)
    ap.add_argument("--stats", action="store_true", help="trace a grid of primary rays from +z")
    ap.add_argument("--res", type=int, default=64, help="ray grid size for --stats")
    ap.add_argument("-o", "--out", help="write PREFIX.nodes / PREFIX.tris (provisional layout)")
    a = ap.parse_args(argv)
    try:
        verts, tris = read_obj(a.mesh)
    except (OSError, ValueError, IndexError) as e:
        print(f"crac_bvh: {a.mesh}: {e}", file=sys.stderr)
        return 1
    bvh = build(verts, tris, a.max_leaf, a.bins)
    quant = quantize(bvh, *fit_grid(verts))
    d = validate(bvh, verts, tris, quant, a.max_leaf, max_depth=1 << 30)
    if a.out:
        nb, tb = serialize(bvh, quant, verts, tris)
        open(a.out + ".nodes", "wb").write(nb)
        open(a.out + ".tris", "wb").write(tb)
    hist = Counter(c.count for n in bvh.nodes for c in n if c.count)
    print(f"{a.mesh}: {len(verts)} verts, {len(tris)} tris")
    print(f"nodes {len(bvh.nodes)} ({len(bvh.nodes) * 32} B at 32 B/node), depth {d}, "
          f"SAH cost {sah_cost(bvh):.2f}")
    print("leaf sizes: " + ", ".join(f"{k}:{hist[k]}" for k in sorted(hist)))
    if a.stats and len(tris):
        nv = nt = nh = 0
        for o, dr in camera_rays(verts, a.res):
            h, v, t = trace(bvh, verts, tris, o, dr)
            nv, nt, nh = nv + v, nt + t, nh + (h is not None)
        r = a.res * a.res
        print(f"{r} primary rays from +z: {nh} hits, avg {nv / r:.2f} nodes visited, "
              f"avg {nt / r:.2f} triangle tests (brute force {len(tris)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
