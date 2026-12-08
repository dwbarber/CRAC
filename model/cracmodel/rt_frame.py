"""Whole-frame RT golden model: raygen -> shadow pass -> compute shade kernel (addon/16b).

Memory model: one bytearray indexed by chip-A (RAMA) offsets, so a model address `a` is the
25-bit PSRAM address MEM_RAMA_BASE + a. All math on the device path is integer; the scene and
camera builders run host-side and only their packed integer records matter.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field

import numpy as np

from . import compute as cm
from . import rt_unit as rt

MEM_RAMA_BASE = 0x100_0000
FB_STRIDE = 256
FB_W, FB_H = 320, 240
FB0_OFF = 0x0_0000
FB_BYTES = FB_H * FB_STRIDE

# Default RT regions (RAMA offsets). All bases are CSR-programmable; these are demo/test defaults.
# Spec proposed 0x8_0000 / 0x9_0000 / 0xA_0000, moved up by 0x1_0000 because tools/crac_uart.py
# parks a 4 B feeder OP_END_FRAME stub at RAMA+0x8_0000 (FEED_BASE) during model upload.
RT_SCENE_OFF = 0x9_0000       # BVH2 nodes, then 32 B triangles (<= 64 KiB)
RT_HITWIN_OFF = 0xA_0000      # hits 0x0000-0xEFFF (<= 7680 x 8 B) + shade table at +0xF000
RT_CAM_OFF = 0xB_0000         # 32 B camera record
RT_SCENE_BYTES = 0x1_0000
RT_HITWIN_BYTES = 0x1_0000
RT_TBL_OFF = cm.RT_SHADE_TBL_OFF          # 0xF000 inside the hit window
RT_MAX_SPAN_PIXELS = RT_TBL_OFF // rt.HIT_BYTES   # 7680
RT_MAX_TRIS_SHADE = (0xFFFF - RT_TBL_OFF - 1) // 2   # 2047
MEM_BYTES = 0x10_0000          # 1 MiB (tb qspi_fake chip A AW = 20)


def regions() -> dict[str, tuple[int, int]]:
    """RAMA-offset [start, end) of every RT region (for overlap checks)."""
    return {
        "RT_SCENE": (RT_SCENE_OFF, RT_SCENE_OFF + RT_SCENE_BYTES),
        "RT_HITWIN": (RT_HITWIN_OFF, RT_HITWIN_OFF + RT_HITWIN_BYTES),
        "RT_CAM": (RT_CAM_OFF, RT_CAM_OFF + rt.CAM_BYTES),
    }


# ---------------------------------------------------------------------------
# BVH2 builder (median split, leaf <= 2 triangles)
# ---------------------------------------------------------------------------

def _tri_box(t):
    return tuple(min(v[a] for v in t) for a in range(3)) + tuple(max(v[a] for v in t) for a in range(3))


def _union(b0, b1):
    return tuple(min(b0[a], b1[a]) for a in range(3)) + tuple(max(b0[a + 3], b1[a + 3]) for a in range(3))


def build_bvh(tris: list, leaf_max: int = 2) -> tuple[bytes, bytes, list[int]]:
    """Build a BVH2 over `tris` (list of 3 integer vertices). tri_id = index in `tris`.

    Returns (bvh_bytes, tri_bytes, order): node 0 is the root; triangles are stored in leaf order
    (`order[k]` = original index of stored triangle k).
    """
    assert 1 <= len(tris) <= 0x7FFE
    nodes: list = []
    order: list[int] = []

    def make_child(ids):
        """-> (box, ref)."""
        if len(ids) <= leaf_max:
            first = len(order)
            order.extend(ids)
            box = _tri_box(tris[ids[0]])
            for i in ids[1:]:
                box = _union(box, _tri_box(tris[i]))
            return box, rt.make_leaf_ref(first, len(ids))
        idx = make_node(ids)
        n = nodes[idx]
        return _union(n[0], n[1]), rt.make_inner_ref(idx)

    def make_node(ids):
        idx = len(nodes)
        nodes.append(None)
        if len(ids) <= leaf_max:
            box, ref = make_child(ids)
            nodes[idx] = (box, (0,) * 6, ref, rt.EMPTY_REF)
            return idx
        cents = {i: tuple(sum(v[a] for v in tris[i]) for a in range(3)) for i in ids}
        ext = [max(cents[i][a] for i in ids) - min(cents[i][a] for i in ids) for a in range(3)]
        ax = ext.index(max(ext))
        srt = sorted(ids, key=lambda i: (cents[i][ax], i))
        half = len(srt) // 2
        b0, r0 = make_child(srt[:half])
        b1, r1 = make_child(srt[half:])
        nodes[idx] = (b0, b1, r0, r1)
        return idx

    make_node(list(range(len(tris))))
    assert len(nodes) <= 4096, "12-bit node index"
    bvh = b"".join(rt.pack_bvh_node(b0, b1, r0, r1) for b0, b1, r0, r1 in nodes)
    tri_bytes = b"".join(rt.pack_tri(*tris[i], tri_id=i) for i in order)
    return bvh, tri_bytes, order


# ---------------------------------------------------------------------------
# Shade table (flat Lambert per triangle, integer)
# ---------------------------------------------------------------------------

def tri_normal(t):
    e1 = tuple(t[1][a] - t[0][a] for a in range(3))
    e2 = tuple(t[2][a] - t[0][a] for a in range(3))
    return rt._cross(e1, e2)


def lambert_level(t, light, levels: int) -> int:
    """floor(levels * max(0, N.Lhat)) clipped to levels-1, from the centroid, integer only."""
    n = tri_normal(t)
    c = tuple(sum(v[a] for v in t) // 3 for a in range(3))
    l = tuple(light[a] - c[a] for a in range(3))
    dot = rt._dot(n, l)
    nn, ll = rt._dot(n, n), rt._dot(l, l)
    if dot <= 0 or nn == 0 or ll == 0:
        return -1
    q = math.isqrt((dot * dot * levels * levels) // (nn * ll))
    return min(levels - 1, q)


def make_shade_table(tris: list, mats: list, light) -> bytes:
    """2 B per tri_id: {lit, shadowed} palette index. mats[i] = (ramp_base, ramp_len).

    Shadowed = ramp_base (ambient). Lit = ramp_base + 1 + floor((len-1)*cos), capped; facing away
    from the light (cos <= 0) gives lit == shadowed (the own-triangle skip cannot self-shadow).
    """
    out = bytearray()
    for t, (base, ln) in zip(tris, mats):
        q = lambert_level(t, light, ln - 1)
        lit = base if q < 0 else base + min(ln - 1, 1 + q)
        out += bytes((lit & 0xF, base & 0xF))
    return bytes(out)


# ---------------------------------------------------------------------------
# Camera (host side)
# ---------------------------------------------------------------------------

def _norm(v):
    m = math.sqrt(sum(c * c for c in v))
    return tuple(c / m for c in v)


def _crossf(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def make_camera(pos, look_at, light, hfov_deg: float = 60.0, t_max_p: int = 30000,
                width: int = FB_W, height: int = FB_H, limit: float = 0.97) -> rt.CameraRecord:
    """Pinhole camera -> integer record. Directions scaled so every corner component <= limit."""
    f = _norm(tuple(look_at[a] - pos[a] for a in range(3)))
    r = _norm(_crossf((0.0, 1.0, 0.0), f))      # world y up; screen x to the right
    u = _crossf(f, r)
    k = math.tan(math.radians(hfov_deg) / 2) / (width / 2)

    def dirf(x, y):   # continuous pixel coords, centre of pixel (0,0) at x = y = 0.5
        sx, sy = (x - width / 2) * k, (y - height / 2) * k
        return tuple(f[a] + sx * r[a] - sy * u[a] for a in range(3))

    corners = [dirf(x, y) for x in (0.5, width - 0.5) for y in (0.5, height - 0.5)]
    s = limit / max(abs(c) for d in corners for c in d)
    blc = tuple(int(round(s * c * 16384)) for c in dirf(0.5, 0.5))
    rh = tuple(int(round(s * k * r[a] * (1 << 22))) for a in range(3))
    rv = tuple(int(round(-s * k * u[a] * (1 << 22))) for a in range(3))
    return rt.CameraRecord(tuple(int(c) for c in pos), blc, rh, rv, tuple(int(c) for c in light), t_max_p)


# ---------------------------------------------------------------------------
# Demo scene
# ---------------------------------------------------------------------------

def _orient(tris, center):
    """Wind every triangle so its geometric normal points away from `center`."""
    out = []
    for t in tris:
        n = tri_normal(t)
        c = tuple(sum(v[a] for v in t) / 3 - center[a] for a in range(3))
        out.append(t if sum(n[a] * c[a] for a in range(3)) >= 0 else (t[0], t[2], t[1]))
    return out


def _box(c, h):
    vs = [(c[0] + sx * h[0], c[1] + sy * h[1], c[2] + sz * h[2])
          for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = []
    for a, b, cc, d in faces:
        tris += [(vs[a], vs[b], vs[cc]), (vs[a], vs[cc], vs[d])]
    return _orient(tris, c)


def _pyramid(base_c, half, height):
    x, y, z = base_c
    b = [(x - half, y, z - half), (x + half, y, z - half), (x + half, y, z + half), (x - half, y, z + half)]
    apex = (x, y + height, z)
    tris = [(b[i], b[(i + 1) % 4], apex) for i in range(4)] + [(b[0], b[1], b[2]), (b[0], b[2], b[3])]
    return _orient(tris, (x, y + height // 3, z))


def _sphere(c, rad, slices=6, stacks=4):
    def pt(i, j):
        th = math.pi * j / stacks
        ph = 2 * math.pi * i / slices
        return (int(round(c[0] + rad * math.sin(th) * math.cos(ph))),
                int(round(c[1] + rad * math.cos(th))),
                int(round(c[2] + rad * math.sin(th) * math.sin(ph))))
    tris = []
    for j in range(stacks):
        for i in range(slices):
            a, b = pt(i, j), pt(i + 1, j)
            cc, d = pt(i + 1, j + 1), pt(i, j + 1)
            if j == 0:
                tris.append((a, cc, d))
            elif j == stacks - 1:
                tris.append((a, b, cc))
            else:
                tris += [(a, b, cc), (a, cc, d)]
    return _orient(tris, c)


@dataclass
class RtScene:
    tris: list                       # tri_id = index; each = 3 integer vertices (s16 grid)
    mats: list                       # (ramp_base, ramp_len) per tri
    bvh: bytes
    tri_bytes: bytes
    order: list
    camera: rt.CameraRecord
    shade_table: bytes
    bg: int = 15
    t_min: int = 8
    bvh_base: int = RT_SCENE_OFF     # RAMA offsets
    tri_base: int = 0
    names: dict = field(default_factory=dict)   # object name -> list of tri_ids


def make_scene(objects: list, camera: rt.CameraRecord, bg: int = 15, t_min: int = 8) -> RtScene:
    """objects = [(name, tris, (ramp_base, ramp_len)), ...] -> packed scene at the default regions."""
    tris, mats, names = [], [], {}
    for name, ot, mat in objects:
        names[name] = list(range(len(tris), len(tris) + len(ot)))
        for t in ot:
            tris.append(tuple(tuple(int(c) for c in v) for v in t))
            mats.append(mat)
    assert len(tris) <= RT_MAX_TRIS_SHADE
    assert all(abs(c) <= 16383 for t in tris for v in t for c in v), "s16 scene grid bound"
    bvh, tri_bytes, order = build_bvh(tris)
    tri_base = RT_SCENE_OFF + ((len(bvh) + 0xFF) & ~0xFF)
    assert tri_base + len(tri_bytes) <= RT_SCENE_OFF + RT_SCENE_BYTES
    table = make_shade_table(tris, mats, camera.light)
    return RtScene(tris, mats, bvh, tri_bytes, order, camera, table, bg, t_min,
                   RT_SCENE_OFF, tri_base, names)


def demo_scene() -> RtScene:
    """Floor + cube + pyramid + low-poly sphere (56 tris), one point light, visible shadows.

    Palette (display.DEFAULT_PALETTE): floor green 8-11, cube red 4-7, sphere grey 0-3,
    pyramid blue 12-14, background 15 (sky).
    """
    light = (-2600, 5200, -1400)
    floor = [((-3600, 0, -3000), (3600, 0, -3000), (3600, 0, 4200)),
             ((-3600, 0, -3000), (3600, 0, 4200), (-3600, 0, 4200))]
    floor = _orient(floor, (0, -1000, 600))
    objects = [
        ("floor", floor, (8, 4)),
        ("cube", _box((-1100, 550, 200), (550, 550, 550)), (4, 4)),
        ("pyramid", _pyramid((1100, 0, -300), 600, 1300), (12, 3)),
        ("sphere", _sphere((200, 700, 1500), 700), (0, 4)),
    ]
    cam = make_camera(pos=(0, 2600, -5600), look_at=(0, 300, 600), light=light, hfov_deg=60.0)
    return make_scene(objects, cam, bg=15)


# ---------------------------------------------------------------------------
# Kernel, reference shading, frame render
# ---------------------------------------------------------------------------

def shade_kernel_program() -> bytes:
    """The 38-instruction shade kernel as little-endian 16-bit words (COMP_PDATA order)."""
    return cm.prog_bytes(cm.build_rt_shade_kernel())


def shade_pixel_ref(tri_field: int, table: bytes, bg: int) -> int:
    """Plain-Python reference for one pixel of the kernel."""
    if tri_field == rt.MISS:
        return bg & 0xF
    return table[2 * (tri_field & 0x7FFF) + (tri_field >> 15)] & 0xF


def shade_span_ref(hits: bytes, table: bytes, bg: int, w: int, h: int) -> bytes:
    """Reference packed bytes for a w x h span: row r = w/2 bytes, even x in the low nibble."""
    out = bytearray()
    for i in range(0, w * h, 2):
        a = shade_pixel_ref(struct.unpack_from("<H", hits, 8 * i + 2)[0], table, bg)
        b = shade_pixel_ref(struct.unpack_from("<H", hits, 8 * i + 10)[0], table, bg)
        out.append(a | (b << 4))
    return bytes(out)


def load_scene(mem: bytearray, scene: RtScene) -> None:
    mem[scene.bvh_base:scene.bvh_base + len(scene.bvh)] = scene.bvh
    mem[scene.tri_base:scene.tri_base + len(scene.tri_bytes)] = scene.tri_bytes
    mem[RT_CAM_OFF:RT_CAM_OFF + rt.CAM_BYTES] = scene.camera.pack()
    t = RT_HITWIN_OFF + RT_TBL_OFF
    mem[t:t + len(scene.shade_table)] = scene.shade_table


def span_rows(w: int) -> int:
    """Rows per span so one span fits the hit window below the shade table."""
    return max(1, min(255, RT_MAX_SPAN_PIXELS // w))


def render_rt_frame(scene: RtScene, x0: int = 0, y0: int = 0, w: int = FB_W, h: int = FB_H,
                    mem: bytearray | None = None) -> dict:
    """Run spans of raygen (mode 1) -> shadow pass (mode 2) -> shade kernel over [x0, x0+w) x [y0, y0+h).

    Returns dict(fb = FB0 bytes (240 rows x 256 B stride, 4 bpp, even x low nibble; pixels outside the
    region are 0), hits = 8 B hit records after the shadow pass for the whole region (row-major),
    ovf = summed CTRL ovf_cnt over all gos, idx = (240, 320) uint8 index image, mem = memory, spans).
    """
    assert x0 % 2 == 0 and w % 2 == 0 and 0 < w <= 510
    if mem is None:
        mem = bytearray(MEM_BYTES)
    load_scene(mem, scene)
    cam = rt.CameraRecord.unpack(bytes(mem[RT_CAM_OFF:RT_CAM_OFF + rt.CAM_BYTES]))
    prog = cm.build_rt_shade_kernel()
    rows = span_rows(w)
    hits = bytearray()
    ovf = 0
    spans = []
    for ys in range(y0, y0 + h, rows):
        hh = min(rows, y0 + h - ys)
        sp = rt.Span(x0, ys, w, hh)
        spans.append(sp)
        ovf += rt.raygen_span(mem, scene.bvh_base, scene.tri_base, cam, sp, RT_HITWIN_OFF, scene.t_min)
        ovf += rt.shadow_span(mem, scene.bvh_base, scene.tri_base, cam, sp, RT_HITWIN_OFF, scene.t_min)
        cm.run_dispatch(prog, mem, w // 2, hh, base0=RT_HITWIN_OFF,
                        base1=FB0_OFF + ys * FB_STRIDE + x0 // 2,
                        args=(RT_TBL_OFF, scene.bg, FB_STRIDE, 0))
        hits += mem[RT_HITWIN_OFF:RT_HITWIN_OFF + rt.HIT_BYTES * w * hh]
    fb = bytes(mem[FB0_OFF:FB0_OFF + FB_BYTES])
    return dict(fb=fb, hits=bytes(hits), ovf=ovf, idx=fb_to_index(fb), mem=mem, spans=spans)


render_frame = render_rt_frame


def fb_to_index(fb: bytes) -> np.ndarray:
    a = np.frombuffer(fb, dtype=np.uint8).reshape(FB_H, FB_STRIDE)[:, :FB_W // 2]
    out = np.empty((FB_H, FB_W), dtype=np.uint8)
    out[:, 0::2] = a & 0xF
    out[:, 1::2] = a >> 4
    return out
