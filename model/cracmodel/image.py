"""Stage A flash boot image (read by rtl/boot/boot_fsm.sv at flash offset 0).

  0x00  'C' 'R' 'A' 'C'
  0x04  u8 version (1) | u8 flags ([0] = geometry model, else baked raster records) | u16 ntri
  0x08  u32 payload bytes
  0x0C  u16 dist (Q8.8) | u8 shader_len | u8 reserved
  0x10  palette, 16 x RGB222 (one per byte)
  0x20  shader program, 32 B
  0x40  payload: model triangles (geom.py layout) or bake words
The boot FSM copies the payload, rounded up to 4 B, to PSRAM 0x40000 (unified 0x1040000).
"""
import math
import struct
from pathlib import Path
import numpy as np
from . import bake, display, geom

MAGIC = b"CRAC"
VERSION = 1
FLAG_GEOM = 1
MAX_PAYLOAD = 0x3C000          # PSRAM 0x40000 .. 0x7BFFF (keeps clear of RAM A's top)

PALETTES = {
    "default": list(display.DEFAULT_PALETTE),
    "saturn":  [0x00, 0x15, 0x2A, 0x3F, 0x10, 0x24, 0x38, 0x3D,
                0x01, 0x06, 0x0B, 0x1F, 0x11, 0x22, 0x37, 0x3B],
    "sunset":  [0x00, 0x11, 0x26, 0x3F, 0x10, 0x20, 0x31, 0x3A,
                0x14, 0x24, 0x38, 0x3D, 0x01, 0x12, 0x23, 0x37],
    "ocean":   [0x00, 0x05, 0x1A, 0x3F, 0x04, 0x09, 0x0E, 0x1F,
                0x04, 0x08, 0x1D, 0x2F, 0x01, 0x02, 0x07, 0x1B],
    "neon":    [0x00, 0x15, 0x2A, 0x3F, 0x11, 0x21, 0x32, 0x3B,
                0x04, 0x18, 0x2C, 0x3E, 0x01, 0x06, 0x0B, 0x1F],
}

def q88(v): return int(np.clip(round(v * 256), -32768, 32767))
def q17(v): return int(np.clip(round(v * 127), -127, 127)) & 0xFF

def model_bytes(mesh, scale=1.0, pal_base=8, ramp_log2=1, gouraud=True, dither=True, shader=False,
                two_sided=False, preserve_winding=False):
    """Mesh (verts, tris, vertex normals or None) -> 32 B triangles, outward-wound."""
    verts, tris, vn = mesh
    verts = np.asarray(verts, float) * scale
    centre = verts.mean(axis=0)
    out = bytearray()
    attr0 = (pal_base & 15) | ((ramp_log2 & 3) << 4) | (0x40 if gouraud else 0) | (0x80 if dither else 0)
    attr1 = (1 if shader else 0) | (2 if two_sided else 0)
    for a, b, c in tris:
        p = verts[[a, b, c]]
        fn = np.cross(p[1] - p[0], p[2] - p[0])
        nrm_len = float(np.linalg.norm(fn))
        if nrm_len < 1e-12:
            continue
        fn /= nrm_len
        idx = [a, b, c]
        if not preserve_winding:
            outward = (vn[a] + vn[b] + vn[c]) if vn is not None else (p.mean(axis=0) - centre)
            if np.dot(fn, outward) < 0:
                idx = [a, c, b]; fn = -fn
        for i in idx:
            out += struct.pack("<hhh", *(q88(t) for t in verts[i]))
        for i in idx:
            if gouraud and vn is not None:
                vlen = float(np.linalg.norm(vn[i]))
                n = vn[i] / vlen if vlen > 1e-12 else fn
            else:
                n = fn
            out += bytes(q17(t) for t in n)
        out += bytes([attr0, attr1, 0, 0, 0])
    return bytes(out)

def build(payload: bytes, ntri=0, geom_model=True, dist=geom.DIST0, palette=None, shader=b""):
    pal = list(palette or display.DEFAULT_PALETTE)
    if len(payload) > MAX_PAYLOAD or len(shader) > 32 or len(pal) != 16:
        raise ValueError("image too large")
    if geom_model and (ntri > 4095 or 32 * ntri > len(payload)):
        raise ValueError("ntri must be <= 4095 and fit the payload (boot_fsm error 4)")
    hdr = MAGIC + struct.pack("<BBHIHBB", VERSION, FLAG_GEOM if geom_model else 0, ntri, len(payload),
                              dist, len(shader), 0)
    hdr += bytes(c & 0x3F for c in pal) + bytes(shader).ljust(32, b"\0")
    assert len(hdr) == 64
    return hdr + payload

def torus_image(shader=b"", nu=16, nv=8):
    m = model_bytes(bake.torus(nu=nu, nv=nv), scale=1.25, pal_base=8, ramp_log2=1, gouraud=True, dither=True,
                    shader=bool(shader))
    return build(m, ntri=len(m) // 32, shader=shader)

def cube_image():
    m = model_bytes(bake.cube(), scale=1.1, pal_base=4, ramp_log2=1, gouraud=False, dither=False)
    return build(m, ntri=len(m) // 32)

def octahedron():
    v = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float)
    tris = np.array([(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
                     (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)])
    return v, tris, v.copy()

def combo_image(shader=b""):
    """Combined 3D scene: Gouraud+dither green torus + flat red cube + Gouraud+dither blue octahedron."""
    m_torus = model_bytes(bake.torus(R=1.0, r=0.38, nu=16, nv=8), scale=1.15, pal_base=8,
                          ramp_log2=1, gouraud=True, dither=True, shader=bool(shader))
    cv, ct, _ = bake.cube()
    cv = (cv * 0.58) @ bake.rot(0.45, 0.65).T + np.array([0.35, 0.0, 0.0])
    m_cube = model_bytes((cv, ct, None), scale=1.0, pal_base=4, ramp_log2=1,
                         gouraud=False, dither=False, shader=False)
    ov, ot, on = octahedron()
    ov = ov * 0.45 + np.array([-1.15, 0.75, 0.35])
    m_oct = model_bytes((ov, ot, on), scale=1.0, pal_base=12, ramp_log2=1,
                        gouraud=True, dither=True, shader=bool(shader))
    m = m_torus + m_cube + m_oct
    return build(m, ntri=len(m) // 32, shader=shader)

def icosphere_mesh(subdiv=2):
    """Subdivided icosahedron on unit sphere -> (verts, tris, unit vertex normals)."""
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    verts = [
        (-1,  phi, 0), ( 1,  phi, 0), (-1, -phi, 0), ( 1, -phi, 0),
        ( 0, -1,  phi), ( 0,  1,  phi), ( 0, -1, -phi), ( 0,  1, -phi),
        ( phi, 0, -1), ( phi, 0,  1), (-phi, 0, -1), (-phi, 0,  1),
    ]
    verts = [np.array(v, float) / np.linalg.norm(v) for v in verts]
    tris = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]
    for _ in range(subdiv):
        cache = {}
        def mid(i, j):
            key = (min(i, j), max(i, j))
            if key not in cache:
                v = 0.5 * (verts[i] + verts[j])
                verts.append(v / np.linalg.norm(v))
                cache[key] = len(verts) - 1
            return cache[key]
        new_tris = []
        for a, b, c in tris:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new_tris += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        tris = new_tris
    v_arr = np.array(verts, float)
    return v_arr, np.array(tris), v_arr.copy()

def icosphere_image(shader=b"", palette=None):
    m = model_bytes(icosphere_mesh(subdiv=2), scale=1.35, pal_base=12, ramp_log2=1,
                    gouraud=True, dither=True, shader=bool(shader))
    return build(m, ntri=len(m) // 32, palette=palette, shader=shader)

def rings_image(shader=b"", palette=None):
    """Three mutually orthogonal interlocking tori (green XY, red YZ, blue XZ)."""
    tv, tt, tn = bake.torus(R=1.0, r=0.22, nu=16, nv=4)
    rx = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
    ry = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)
    m = (
        model_bytes((tv, tt, tn), scale=1.25, pal_base=8, gouraud=True, dither=True, shader=bool(shader)) +
        model_bytes((tv @ rx.T, tt, tn @ rx.T), scale=1.25, pal_base=4, gouraud=True, dither=True, shader=bool(shader)) +
        model_bytes((tv @ ry.T, tt, tn @ ry.T), scale=1.25, pal_base=12, gouraud=True, dither=True, shader=bool(shader))
    )
    return build(m, ntri=len(m) // 32, palette=palette, shader=shader)

def saturn_image(shader=b"", palette=None):
    """Gouraud planet + two-sided tilted ring + orbiting moon using custom space palette."""
    pal = palette or PALETTES["saturn"]
    m_planet = model_bytes(icosphere_mesh(subdiv=1), scale=0.72, pal_base=8, gouraud=True, dither=True,
                           shader=bool(shader))
    segs = 24
    r_in, r_out = 0.95, 1.55
    rv, rt = [], []
    for k in range(segs):
        a = 2 * math.pi * k / segs
        rv.append([r_in * math.cos(a), 0.0, r_in * math.sin(a)])
        rv.append([r_out * math.cos(a), 0.0, r_out * math.sin(a)])
        n = (k + 1) % segs
        i0, o0, i1, o1 = 2 * k, 2 * k + 1, 2 * n, 2 * n + 1
        rt += [(i0, o0, o1), (i0, o1, i1)]
    rv = np.array(rv, float) @ bake.rot(0.35, 0.2).T
    m_ring = model_bytes((rv, np.array(rt), None), scale=1.0, pal_base=4, gouraud=False, dither=False,
                         shader=bool(shader), two_sided=True, preserve_winding=True)
    mv, mt, mn = icosphere_mesh(subdiv=1)
    m_moon = model_bytes((mv * 0.22 + np.array([1.35, 0.45, -0.3]), mt, mn), scale=1.0, pal_base=0,
                         gouraud=True, dither=True, shader=bool(shader))
    m = m_planet + m_ring + m_moon
    return build(m, ntri=len(m) // 32, palette=pal, shader=shader)

def pyramid_image(shader=b"", palette=None):
    """Stellated octahedron (Merkaba: two interlocking opposite tetrahedra) + core octahedron."""
    t1_v = np.array([(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)], float) * 0.85
    t_f = np.array([(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)])
    t2_v = -t1_v
    ov, ot, _ = octahedron()
    m = (
        model_bytes((t1_v, t_f, None), scale=1.0, pal_base=4, gouraud=False, dither=False, shader=bool(shader)) +
        model_bytes((t2_v, t_f, None), scale=1.0, pal_base=12, gouraud=False, dither=False, shader=bool(shader)) +
        model_bytes((ov * 0.55, ot, None), scale=1.0, pal_base=0, gouraud=False, dither=False, shader=bool(shader))
    )
    return build(m, ntri=len(m) // 32, palette=palette, shader=shader)

def _box_mesh(c0, c1):
    x0, y0, z0 = c0; x1, y1, z1 = c1
    v = np.array([(x0, y0, z0), (x1, y0, z0), (x0, y1, z0), (x1, y1, z0),
                  (x0, y0, z1), (x1, y0, z1), (x0, y1, z1), (x1, y1, z1)], float)
    _, t, _ = bake.cube()
    return v, t, None

def helix_image(shader=b"", palette=None):
    """3D DNA double helix: red & blue Gouraud beads + green flat base-pair rungs."""
    ov, ot, on = octahedron()
    parts = []
    n_steps = 10
    for k in range(n_steps):
        ang = k * (math.pi / 4.0)
        y = -1.25 + 2.5 * k / (n_steps - 1)
        ca, sa = math.cos(ang), math.sin(ang)
        p1 = np.array([0.85 * ca, y, 0.85 * sa])
        p2 = np.array([-0.85 * ca, y, -0.85 * sa])
        parts.append(model_bytes((ov * 0.22 + p1, ot, on), scale=1.0, pal_base=4,
                                 gouraud=True, dither=True, shader=bool(shader)))
        parts.append(model_bytes((ov * 0.22 + p2, ot, on), scale=1.0, pal_base=12,
                                 gouraud=True, dither=True, shader=bool(shader)))
        bv, bt, _ = _box_mesh((-0.78, -0.06, -0.06), (0.78, 0.06, 0.06))
        ry = np.array([[ca, 0, sa], [0, 1, 0], [-sa, 0, ca]], float)
        bv = bv @ ry.T + np.array([0.0, y, 0.0])
        parts.append(model_bytes((bv, bt, None), scale=1.0, pal_base=8,
                                 gouraud=False, dither=False, shader=bool(shader)))
    m = b"".join(parts)
    return build(m, ntri=len(m) // 32, palette=palette, shader=shader)

def city_image(shader=b"", palette=None):
    """Spinning 3D skyscraper skyline on a baseplate."""
    parts = [model_bytes(_box_mesh((-1.35, -0.82, -1.35), (1.35, -0.70, 1.35)),
                         scale=1.0, pal_base=0, gouraud=False, dither=False, shader=bool(shader))]
    heights = [
        [0.55, 1.15, 0.45, 0.85],
        [1.45, 0.70, 1.70, 0.60],
        [0.80, 1.35, 0.65, 1.10],
    ]
    xs = [-1.05, -0.35, 0.35, 1.05]
    zs = [-0.85, 0.0, 0.85]
    pal_seq = [4, 8, 12, 0]
    idx = 0
    for r, z in enumerate(zs):
        for c, x in enumerate(xs):
            h = heights[r][c]
            bv, bt, _ = _box_mesh((x - 0.24, -0.70, z - 0.24), (x + 0.24, -0.70 + h, z + 0.24))
            parts.append(model_bytes((bv, bt, None), scale=1.0, pal_base=pal_seq[idx % 4],
                                     gouraud=False, dither=False, shader=bool(shader)))
            idx += 1
    m = b"".join(parts)
    return build(m, ntri=len(m) // 32, palette=palette, shader=shader)

def _compute_vertex_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    vn = np.zeros_like(verts, float)
    for a, b, c in tris:
        fn = np.cross(verts[b] - verts[a], verts[c] - verts[a])
        vn[a] += fn; vn[b] += fn; vn[c] += fn
    norms = np.linalg.norm(vn, axis=1, keepdims=True)
    return np.where(norms > 1e-12, vn / np.maximum(norms, 1e-12), 0.0)

def normalize_mesh(verts, tris, vn=None, target_radius=1.35):
    """Center bounding box at origin and scale max radius to target_radius."""
    verts = np.asarray(verts, float)
    tris = np.asarray(tris, int)
    center = 0.5 * (verts.min(axis=0) + verts.max(axis=0))
    verts = verts - center
    rad = float(np.linalg.norm(verts, axis=1).max())
    if rad > 1e-12:
        verts = verts * (target_radius / rad)
    if vn is None:
        vn = _compute_vertex_normals(verts, tris)
    else:
        vn = np.asarray(vn, float)
        nrm = np.linalg.norm(vn, axis=1, keepdims=True)
        vn = np.where(nrm > 1e-12, vn / np.maximum(nrm, 1e-12), 0.0)
    return verts, tris, vn

def load_obj(path):
    """Load Wavefront .obj -> (verts, tris, vn_or_none, group_ids_per_tri)."""
    verts, vnorms, tris, groups = [], [], [], []
    tri_vn = []
    cur_grp, grp_map = 0, {}
    for raw in Path(path).read_text(errors="replace").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        tok = line.split()
        cmd = tok[0]
        if cmd == "v" and len(tok) >= 4:
            verts.append([float(tok[1]), float(tok[2]), float(tok[3])])
        elif cmd == "vn" and len(tok) >= 4:
            vnorms.append([float(tok[1]), float(tok[2]), float(tok[3])])
        elif cmd in ("usemtl", "g", "o") and len(tok) >= 2:
            name = tok[1]
            if name not in grp_map:
                grp_map[name] = len(grp_map)
            cur_grp = grp_map[name]
        elif cmd == "f" and len(tok) >= 4:
            fv, fn = [], []
            for item in tok[1:]:
                parts = item.split("/")
                vi = int(parts[0])
                fv.append(vi - 1 if vi > 0 else len(verts) + vi)
                if len(parts) >= 3 and parts[2]:
                    ni = int(parts[2])
                    fn.append(ni - 1 if ni > 0 else len(vnorms) + ni)
                else:
                    fn.append(None)
            for k in range(1, len(fv) - 1):
                tris.append([fv[0], fv[k], fv[k + 1]])
                groups.append(cur_grp)
                tri_vn.append([fn[0], fn[k], fn[k + 1]])
    if not verts or not tris:
        raise ValueError(f"{path}: no triangles found in OBJ")
    v_arr = np.array(verts, float)
    t_arr = np.array(tris, int)
    vn_out = None
    if vnorms and all(x is not None for row in tri_vn for x in row):
        vn_accum = np.zeros_like(v_arr, float)
        for (a, b, c), (na, nb, nc) in zip(t_arr, tri_vn):
            vn_accum[a] += vnorms[na]; vn_accum[b] += vnorms[nb]; vn_accum[c] += vnorms[nc]
        vn_out = vn_accum
    return v_arr, t_arr, vn_out, np.array(groups, int)

def load_stl(path):
    """Load Binary or ASCII .stl -> (verts, tris, None, group_ids)."""
    data = Path(path).read_bytes()
    is_binary = False
    if len(data) >= 84:
        ntri = struct.unpack_from("<I", data, 80)[0]
        if 84 + 50 * ntri == len(data):
            is_binary = True
    raw_tris = []
    if is_binary:
        ntri = struct.unpack_from("<I", data, 80)[0]
        for i in range(ntri):
            off = 84 + 50 * i + 12  # skip normal
            coords = struct.unpack_from("<9f", data, off)
            raw_tris.append([coords[0:3], coords[3:6], coords[6:9]])
    else:
        cur = []
        for line in data.decode(errors="replace").splitlines():
            tok = line.strip().split()
            if len(tok) >= 4 and tok[0].lower() == "vertex":
                cur.append((float(tok[1]), float(tok[2]), float(tok[3])))
                if len(cur) == 3:
                    raw_tris.append(cur); cur = []
    if not raw_tris:
        raise ValueError(f"{path}: no triangles found in STL")
    vmap, verts, tris = {}, [], []
    for tri in raw_tris:
        idx = []
        for x, y, z in tri:
            key = (round(x, 6), round(y, 6), round(z, 6))
            if key not in vmap:
                vmap[key] = len(verts)
                verts.append([x, y, z])
            idx.append(vmap[key])
        tris.append(idx)
    return np.array(verts, float), np.array(tris, int), None, np.zeros(len(tris), int)

def mesh_file_image(path, pal_base=8, multi_color=True, gouraud=True, dither=True, shader=b"",
                    two_sided=False, scale=1.35, dist=geom.DIST0, palette=None):
    """Load an .obj or .stl mesh file and pack it into a CRAC boot image (<= 4095 triangles)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".obj":
        v, t, vn, grp = load_obj(p)
    elif ext == ".stl":
        v, t, vn, grp = load_stl(p)
    else:
        raise ValueError(f"{path}: unsupported mesh format {ext!r} (use .obj or .stl)")
    if len(t) > 4095:
        raise ValueError(f"{path}: {len(t)} triangles exceeds hardware limit of 4095 (decimate mesh first)")
    v, t, vn = normalize_mesh(v, t, vn, target_radius=scale)
    ramps = [8, 4, 12, 0]
    parts = bytearray()
    if multi_color and len(set(grp.tolist())) > 1:
        for g in sorted(set(grp.tolist())):
            sub_t = t[grp == g]
            pb = ramps[g % len(ramps)]
            parts += model_bytes((v, sub_t, vn), scale=1.0, pal_base=pb, ramp_log2=1,
                                 gouraud=gouraud, dither=dither, shader=bool(shader),
                                 two_sided=two_sided, preserve_winding=True)
    else:
        parts += model_bytes((v, t, vn), scale=1.0, pal_base=pal_base, ramp_log2=1,
                             gouraud=gouraud, dither=dither, shader=bool(shader),
                             two_sided=two_sided, preserve_winding=True)
    m = bytes(parts)
    return build(m, ntri=len(m) // 32, dist=dist, palette=palette, shader=shader)

BUILTIN_MODELS = ("cube", "torus", "combo", "rings", "icosphere", "saturn", "pyramid", "helix", "city")

def get_image(name_or_path, shader=b"", pal_base=8, multi_color=True, gouraud=True, dither=True,
              two_sided=False, scale=1.35, dist=geom.DIST0, palette=None):
    """Return a CRAC image from a built-in name or an .obj/.stl mesh file path."""
    p = Path(str(name_or_path))
    if p.suffix.lower() in (".obj", ".stl") or p.is_file():
        return mesh_file_image(p, pal_base=pal_base, multi_color=multi_color, gouraud=gouraud,
                               dither=dither, shader=shader, two_sided=two_sided,
                               scale=scale, dist=dist, palette=palette)
    key = str(name_or_path).lower()
    builders = {
        "cube":      lambda: build(model_bytes(bake.cube(), scale=1.1, pal_base=4, ramp_log2=1, gouraud=False, dither=False, shader=bool(shader)), ntri=12, dist=dist, palette=palette, shader=shader),
        "torus":     lambda: build(model_bytes(bake.torus(nu=16, nv=8), scale=1.25, pal_base=8, ramp_log2=1, gouraud=True, dither=True, shader=bool(shader)), ntri=256, dist=dist, palette=palette, shader=shader),
        "combo":     lambda: combo_image(shader=shader) if palette is None else build(parse(combo_image(shader=shader))["payload"], ntri=276, dist=dist, palette=palette, shader=shader),
        "rings":     lambda: rings_image(shader=shader, palette=palette),
        "icosphere": lambda: icosphere_image(shader=shader, palette=palette),
        "saturn":    lambda: saturn_image(shader=shader, palette=palette),
        "pyramid":   lambda: pyramid_image(shader=shader, palette=palette),
        "helix":     lambda: helix_image(shader=shader, palette=palette),
        "city":      lambda: city_image(shader=shader, palette=palette),
    }
    if key not in builders:
        raise ValueError(f"unknown model {name_or_path!r}; choose {BUILTIN_MODELS} or an .obj/.stl path")
    return builders[key]()

def parse(img: bytes):
    if img[:4] != MAGIC:
        raise ValueError("bad magic")
    ver, flags, ntri, size, dist, slen, _ = struct.unpack_from("<BBHIHBB", img, 4)
    return dict(version=ver, geom=bool(flags & 1), ntri=ntri, size=size, dist=dist,
                palette=list(img[16:32]), shader=bytes(img[32:32 + slen]), payload=img[64:64 + size])
