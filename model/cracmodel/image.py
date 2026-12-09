"""Flash image builder (read by rtl/boot/boot_fsm.sv at flash offset 0).

  0x00  'C' 'R' 'A' 'C'
  0x04  u8 version (1) | u8 flags ([0] = geometry model, else baked raster records) | u16 ntri
  0x08  u32 payload bytes
  0x0C  u16 dist (Q8.8) | u8 shader_len | u8 reserved
  0x10  palette, 16 x RGB222 (one per byte)
  0x20  shader program, 32 B
  0x40  payload: model triangles (geom.py layout) or bake words
The boot FSM copies the payload, rounded up to 4 B, to PSRAM 0x40000 (unified 0x1040000).
"""
import gzip
import math
import struct
from pathlib import Path
import numpy as np
from . import bake, display, geom, raster, record

MAGIC = b"CRAC"
VERSION = 1
VERSION_V2 = 2
FLAG_GEOM = 1
FLAG_TEX  = 2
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
    # Visual-quality hue-shifting ramps (8-shade 2x8 and 16-shade 1x16)
    "cool_warm_8": [0x00, 0x01, 0x02, 0x06, 0x0B, 0x1B, 0x2F, 0x3E,
                    0x00, 0x10, 0x20, 0x30, 0x34, 0x38, 0x3D, 0x3F],
    "sunset_16":   [0x00, 0x01, 0x11, 0x10, 0x20, 0x21, 0x30, 0x24,
                    0x34, 0x35, 0x28, 0x38, 0x39, 0x3C, 0x3E, 0x3F],
    "ocean_16":    [0x00, 0x01, 0x02, 0x03, 0x05, 0x06, 0x07, 0x0A,
                    0x0B, 0x0E, 0x0F, 0x1B, 0x1F, 0x2E, 0x2F, 0x3F],
    "green_16":    [0x00, 0x04, 0x05, 0x14, 0x08, 0x09, 0x18, 0x19,
                    0x0C, 0x0D, 0x1C, 0x1D, 0x2C, 0x2D, 0x2E, 0x3F],
    "studio_16":   [0x00, 0x01, 0x11, 0x15, 0x14, 0x24, 0x25, 0x29,
                    0x34, 0x38, 0x39, 0x3A, 0x2A, 0x3D, 0x3E, 0x3F],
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

def model_bytes_uv(mesh, tri_uvs, scale=1.0, pal_base=0, ramp_log2=1, gouraud=True, dither=True,
                   shader=True, two_sided=False, preserve_winding=False):
    """Stage B 48 B textured model triangles: bytes 0..28 Stage A + 29..31 = 0 + 32..43 u0,v0..u2,v2 Q8.8 + 44..47 = 0."""
    verts, tris, vn = mesh
    verts = np.asarray(verts, float) * scale
    tri_uvs = np.asarray(tri_uvs, float)
    centre = verts.mean(axis=0)
    out = bytearray()
    attr0 = (pal_base & 15) | ((ramp_log2 & 3) << 4) | (0x40 if gouraud else 0) | (0x80 if dither else 0)
    attr1 = (1 if shader else 0) | (2 if two_sided else 0)
    u16q88 = lambda x: int(np.clip(round(float(x) * 256.0), 0, 65535))
    for k, (a, b, c) in enumerate(tris):
        p = verts[[a, b, c]]
        fn = np.cross(p[1] - p[0], p[2] - p[0])
        nrm_len = float(np.linalg.norm(fn))
        if nrm_len < 1e-12:
            continue
        fn /= nrm_len
        idx = [a, b, c]
        uv_idx = [0, 1, 2]
        if not preserve_winding:
            outward = (vn[a] + vn[b] + vn[c]) if vn is not None else (p.mean(axis=0) - centre)
            if np.dot(fn, outward) < 0:
                idx = [a, c, b]; uv_idx = [0, 2, 1]; fn = -fn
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
        for ui in uv_idx:
            out += struct.pack("<HH", u16q88(tri_uvs[k, ui, 0]), u16q88(tri_uvs[k, ui, 1]))
        out += bytes(4)
    return bytes(out)


def pack_texture_4bpp(src, palette=None) -> bytes:
    """Convert a (256,256) index array OR image path/PIL Image into a 32 KiB 4 bpp CRAC texture.
    Even x occupies the low nibble [3:0], odd x occupies the high nibble [7:4] (stride 128 B).
    """
    if isinstance(src, np.ndarray) and src.shape == (256, 256) and src.dtype == np.uint8:
        idx = src & 0xF
    else:
        from PIL import Image
        im = src if isinstance(src, Image.Image) else Image.open(src)
        im = im.convert("RGB").resize((256, 256))
        rgb = np.asarray(im, dtype=np.int32)
        pal = np.array(palette or display.DEFAULT_PALETTE, dtype=np.int32)
        pal_rgb = np.stack([((pal >> 4) & 3) * 85, ((pal >> 2) & 3) * 85, (pal & 3) * 85], axis=1)
        diff = rgb[:, :, None, :] - pal_rgb[None, None, :, :]
        dist2 = (diff * diff).sum(axis=-1)
        idx = np.argmin(dist2, axis=-1).astype(np.uint8)
    even = idx[:, 0::2] & 0xF
    odd = idx[:, 1::2] & 0xF
    return ((odd << 4) | even).astype(np.uint8).tobytes()


def render_v2_frames(img: bytes, nframes: int = 1, pads=None, uv_en: bool = True, tex_cache: int = 1,
                     tex_jitter: bool = False, screendoor: int = 0, mip_cfg: int = 0, tex_tiled: bool = False,
                     bayer2: bool = False):
    """Render nframes of a parsed v2 CRAC image bit-exact against Stage B RTL (incl. per-obj tex_base).
    screendoor / mip_cfg / tex_tiled: CSR_SCREENDOOR, CSR_MIP_CTRL[5:0] and RASTER_OPT[2] held for the
    whole run (the Stage C chip profile; 0 = the parent behaviour)."""
    p = parse(img)
    models_by_base = {o.model_base: p["payload"][o.model_base - 0x1040000:] for o in p["objs"]}
    per_frame_objs = geom.run_scene(p["objs"], models_by_base, nframes, dist=p["dist"],
                                    pads=pads, return_per_obj=True)
    rnd = raster.Renderer(prog=p["shader"], plen=len(p["shader"]), uv_en=uv_en,
                          tex_mem=p["textures"] or None, tex_bpp=4, tex_cache=tex_cache)
    frames = []
    for frame_objs in per_frame_objs:
        col = rnd.fb[rnd.back]
        col[:] = rnd.cc
        rnd.z[:] = rnd.cz
        for obj, ow in frame_objs:
            tbase = obj.tex_base_u16 << 7
            for h, vs in record.parse(ow):
                if h.op == record.OP_TRI:
                    raster.draw(h, vs, col, rnd.z, (rnd.prog, rnd.plen, rnd.nframe), uv_en,
                                tex_mem=(p["textures"] or None), tex_base=tbase, tex_bpp=4, tex_cache=tex_cache,
                                tex_jitter=tex_jitter, screendoor=screendoor, tex_tiled=tex_tiled,
                                mip_cfg=mip_cfg, bayer2=bayer2)
        frames.append(col.copy())
        rnd.back ^= 1
        rnd.nframe += 1
    return frames


def make_checker_texture(ramp_a=8, ramp_b=12) -> bytes:
    """Crisp 256x256 4 bpp tiled checker + border texture (32 KiB) for Stage B testing."""
    yy, xx = np.mgrid[0:256, 0:256]
    tile = ((xx >> 5) ^ (yy >> 5)) & 1
    ramp = np.where(tile == 0, ramp_a, ramp_b)
    shade = 2 + (((xx >> 4) + (yy >> 4)) & 1)
    border = (xx < 6) | (xx >= 250) | (yy < 6) | (yy >= 250)
    idx = np.where(border, 3, ramp | shade).astype(np.uint8)
    return pack_texture_4bpp(idx)


def cube_tri_uvs(max_uv=255.0) -> np.ndarray:
    """Per-triangle (12, 3, 2) UVs mapping [0..max_uv]^2 onto each face of bake.cube()."""
    u0, u1 = 0.0, float(max_uv)
    quad = [(u0, u0), (u1, u0), (u1, u1), (u0, u1)]
    out = []
    for _ in range(6):
        out.append([quad[0], quad[1], quad[2]])
        out.append([quad[0], quad[2], quad[3]])
    return np.array(out, float)


def stage_b_demo_scene():
    """4-object Stage B scene: 2 textured cubes (slot 0 & slot 1) + Gouraud torus + unlit octahedron."""
    from . import shader as _sh
    # 256x256 textures (32 KiB each in RAM B: tex0 @ 0x0000, tex1 @ 0x8000 -> tex_base_u16 = 0, 256)
    tex0 = make_checker_texture(ramp_a=8, ramp_b=12)   # green/blue checker
    yy, xx = np.mgrid[0:256, 0:256]
    ring = ((((xx - 128) ** 2 + (yy - 128) ** 2) >> 10) ^ ((xx ^ yy) >> 4)) & 3
    tex1 = pack_texture_4bpp((4 + ring).astype(np.uint8))  # red rings/stripes
    textures = tex0 + tex1

    m_tcube = model_bytes_uv(bake.cube(), cube_tri_uvs(255.0), scale=0.72, pal_base=0,
                             gouraud=True, dither=True, shader=True)
    m_torus = model_bytes(bake.torus(nu=12, nv=6), scale=0.65, pal_base=8,
                          gouraud=True, dither=True, shader=False)
    ov, ot, on = octahedron()
    m_oct = model_bytes((ov * 0.45, ot, on), scale=1.0, pal_base=12,
                        gouraud=True, dither=True, shader=False)

    b0 = 0x1040000
    b1 = b0 + len(m_tcube)
    b2 = b1 + len(m_torus)
    models = m_tcube + m_torus + m_oct

    objs = [
        geom.ObjEntry(
            model_base=b0, ntri=len(m_tcube) // 48,
            flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD | geom.OBJ_FLAG_TEXTURED,
            pos=(-210, 120, 0), scale=256, ax=24, ay=16, sp_ax=1, sp_ay=3, tex_base_u16=0,
        ),
        geom.ObjEntry(
            model_base=b0, ntri=len(m_tcube) // 48,
            flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD | geom.OBJ_FLAG_TEXTURED,
            pos=(210, 120, 32), scale=230, ax=40, ay=96, sp_ax=2, sp_ay=254, tex_base_u16=256,
        ),
        geom.ObjEntry(
            model_base=b1, ntri=len(m_torus) // 32,
            flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD,
            pos=(-190, -140, 20), scale=230, ax=16, ay=0, sp_ax=1, sp_ay=2,
        ),
        geom.ObjEntry(
            model_base=b2, ntri=len(m_oct) // 32,
            flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD,
            pos=(190, -140, -20), scale=280, ax=0, ay=32, sp_ax=3, sp_ay=1,
        ),
    ]
    return build_scene_v2(objs, models, textures=textures, shader=_sh.TEX_4BPP_SHADE)


def load_obj_uv(path):
    """Load Wavefront .obj -> (verts, tris, vn_or_none, groups, tri_uvs_or_none in [0..255] px)."""
    verts, vnorms, vtex, tris, groups = [], [], [], [], []
    tri_vn, tri_vt = [], []
    cur_grp, grp_map = 0, {}
    for raw in Path(path).read_text(errors="replace").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        tok = line.split()
        cmd = tok[0]
        if cmd == "v" and len(tok) >= 4:
            verts.append([float(tok[1]), float(tok[2]), float(tok[3])])
        elif cmd == "vt" and len(tok) >= 3:
            u, v = float(tok[1]), float(tok[2])
            # wrap fractional UVs into [0..1] (OBJ v=0 bottom -> v=0 top)
            vtex.append([(u % 1.0) * 255.0, ((1.0 - (v % 1.0)) if v != 0.0 else 1.0) * 255.0])
        elif cmd == "vn" and len(tok) >= 4:
            vnorms.append([float(tok[1]), float(tok[2]), float(tok[3])])
        elif cmd in ("usemtl", "g", "o") and len(tok) >= 2:
            name = tok[1]
            if name not in grp_map:
                grp_map[name] = len(grp_map)
            cur_grp = grp_map[name]
        elif cmd == "f" and len(tok) >= 4:
            fv, fvt, fn = [], [], []
            for item in tok[1:]:
                parts = item.split("/")
                vi = int(parts[0])
                fv.append(vi - 1 if vi > 0 else len(verts) + vi)
                if len(parts) >= 2 and parts[1]:
                    ti = int(parts[1])
                    fvt.append(ti - 1 if ti > 0 else len(vtex) + ti)
                else:
                    fvt.append(None)
                if len(parts) >= 3 and parts[2]:
                    ni = int(parts[2])
                    fn.append(ni - 1 if ni > 0 else len(vnorms) + ni)
                else:
                    fn.append(None)
            for k in range(1, len(fv) - 1):
                tris.append([fv[0], fv[k], fv[k + 1]])
                groups.append(cur_grp)
                tri_vt.append([fvt[0], fvt[k], fvt[k + 1]])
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
    uv_out = None
    if vtex and all(x is not None for row in tri_vt for x in row):
        uv_out = np.array([[vtex[a], vtex[b], vtex[c]] for a, b, c in tri_vt], float)
    return v_arr, t_arr, vn_out, np.array(groups, int), uv_out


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

def load_blend(path):
    """Load Blender 2.7x .blend (uncompressed or gzip) via SDNA MVert/MPoly/MLoop -> (verts, tris, norms, groups)."""
    raw = Path(path).read_bytes()
    d = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    if d[:7] != b"BLENDER":
        raise ValueError(f"{path}: unsupported .blend header")
    p = 12
    blks = []
    while p + 24 <= len(d):
        code = d[p:p + 4]
        sz, _, sdna, cnt = struct.unpack_from("<IQII", d, p + 4)
        blks.append((code, sz, sdna, cnt, p + 24))
        p += 24 + sz
        if code == b"ENDB":
            break
    dna = next(b for b in blks if b[0] == b"DNA1")
    q = dna[4] + 8
    nn = struct.unpack_from("<I", d, q)[0]; q += 4
    for _ in range(nn):
        q = d.index(0, q) + 1
    q = (q + 3) & ~3; q += 4; nt = struct.unpack_from("<I", d, q)[0]; q += 4
    types = []
    for _ in range(nt):
        e = d.index(0, q); types.append(d[q:e].decode()); q = e + 1
    q = (q + 3) & ~3; q += 4 + 2 * nt
    q = (q + 3) & ~3; q += 4; ns = struct.unpack_from("<I", d, q)[0]; q += 4
    st_types = []
    for _ in range(ns):
        ti, nf = struct.unpack_from("<HH", d, q); q += 4 + 4 * nf
        st_types.append(types[ti])
    mvert_b = next(b for b in blks if b[2] < len(st_types) and st_types[b[2]] == "MVert")
    mloop_b = next(b for b in blks if b[2] < len(st_types) and st_types[b[2]] == "MLoop")
    mpoly_b = next(b for b in blks if b[2] < len(st_types) and st_types[b[2]] == "MPoly")
    verts, norms = [], []
    for i in range(mvert_b[3]):
        x, y, z, nx, ny, nz, _, _ = struct.unpack_from("<3f3hBB", d, mvert_b[4] + i * 20)
        verts.append((-x, z, y))
        norms.append((-nx / 32767.0, nz / 32767.0, ny / 32767.0))
    loops = [struct.unpack_from("<ii", d, mloop_b[4] + i * 8)[0] for i in range(mloop_b[3])]
    tris, groups = [], []
    for i in range(mpoly_b[3]):
        lstart, totloop, mat_nr, _, _ = struct.unpack_from("<iihBB", d, mpoly_b[4] + i * 12)
        poly = [loops[lstart + k] for k in range(totloop)]
        for k in range(1, totloop - 1):
            tris.append([poly[0], poly[k], poly[k + 1]])
            groups.append(mat_nr)
    return np.array(verts, float), np.array(tris, int), np.array(norms, float), np.array(groups, int)


def mesh_file_image(path, pal_base=8, multi_color=True, gouraud=True, dither=None, shader=b"",
                    two_sided=False, scale=1.35, dist=geom.DIST0, palette=None, ramp_shades=4):
    """Load an .obj/.stl/.blend mesh file and pack into a CRAC boot image (<= 4095 triangles)."""
    ramp_map = {4: 1, 8: 2, 16: 3}
    if ramp_shades not in ramp_map:
        raise ValueError(f"ramp_shades must be 4, 8, or 16 (got {ramp_shades})")
    rl2 = ramp_map[ramp_shades]
    eff_dither = (ramp_shades == 4) if dither is None else bool(dither)
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".obj":
        v, t, vn, grp = load_obj(p)
    elif ext == ".stl":
        v, t, vn, grp = load_stl(p)
    elif ext == ".blend":
        v, t, vn, grp = load_blend(p)
    else:
        raise ValueError(f"{path}: unsupported mesh format {ext!r} (use .obj, .stl, or .blend)")
    if len(t) > 4095:
        raise ValueError(f"{path}: {len(t)} triangles exceeds hardware limit of 4095 (decimate mesh first)")
    v, t, vn = normalize_mesh(v, t, vn, target_radius=scale)
    ramps = [0, 8] if ramp_shades == 8 else ([0] if ramp_shades == 16 else [8, 4, 12, 0])
    parts = bytearray()
    if multi_color and len(set(grp.tolist())) > 1 and len(ramps) > 1:
        for g in sorted(set(grp.tolist())):
            sub_t = t[grp == g]
            pb = ramps[g % len(ramps)]
            parts += model_bytes((v, sub_t, vn), scale=1.0, pal_base=pb, ramp_log2=rl2,
                                 gouraud=gouraud, dither=eff_dither, shader=bool(shader),
                                 two_sided=two_sided, preserve_winding=True)
    else:
        pb = 0 if ramp_shades == 16 else (pal_base & ~7 if ramp_shades == 8 else pal_base)
        parts += model_bytes((v, t, vn), scale=1.0, pal_base=pb, ramp_log2=rl2,
                             gouraud=gouraud, dither=eff_dither, shader=bool(shader),
                             two_sided=two_sided, preserve_winding=True)
    m = bytes(parts)
    return build(m, ntri=len(m) // 32, dist=dist, palette=palette, shader=shader)

BUILTIN_MODELS = ("cube", "torus", "combo", "rings", "icosphere", "saturn", "pyramid", "helix", "city")

def get_image(name_or_path, shader=b"", pal_base=8, multi_color=True, gouraud=True, dither=None,
              two_sided=False, scale=1.35, dist=geom.DIST0, palette=None, ramp_shades=4):
    """Return a CRAC image from a built-in name or an .obj/.stl/.blend mesh file path."""
    p = Path(str(name_or_path))
    if p.suffix.lower() in (".obj", ".stl", ".blend") or p.is_file():
        return mesh_file_image(p, pal_base=pal_base, multi_color=multi_color, gouraud=gouraud,
                               dither=dither, shader=shader, two_sided=two_sided,
                               scale=scale, dist=dist, palette=palette, ramp_shades=ramp_shades)
    ramp_map = {4: 1, 8: 2, 16: 3}
    if ramp_shades not in ramp_map:
        raise ValueError(f"ramp_shades must be 4, 8, or 16 (got {ramp_shades})")
    rl2 = ramp_map[ramp_shades]
    eff_dither = (ramp_shades == 4) if dither is None else bool(dither)
    pb_mesh = 0 if ramp_shades == 16 else (pal_base & ~7 if ramp_shades == 8 else pal_base)
    key = str(name_or_path).lower()
    builders = {
        "cube":      lambda: build(model_bytes(bake.cube(), scale=1.1, pal_base=4 if ramp_shades == 4 else pb_mesh, ramp_log2=rl2, gouraud=False, dither=False, shader=bool(shader)), ntri=12, dist=dist, palette=palette, shader=shader),
        "torus":     lambda: build(model_bytes(bake.torus(nu=16, nv=8), scale=1.25, pal_base=8 if ramp_shades == 4 else pb_mesh, ramp_log2=rl2, gouraud=True, dither=eff_dither, shader=bool(shader)), ntri=256, dist=dist, palette=palette, shader=shader),
        "combo":     lambda: combo_image(shader=shader) if palette is None else build(parse(combo_image(shader=shader))["payload"], ntri=276, dist=dist, palette=palette, shader=shader),
        "rings":     lambda: rings_image(shader=shader, palette=palette),
        "icosphere": lambda: build(model_bytes(icosphere_mesh(subdiv=2), scale=1.35, pal_base=12 if ramp_shades == 4 else pb_mesh, ramp_log2=rl2, gouraud=True, dither=eff_dither, shader=bool(shader)), ntri=320, dist=dist, palette=palette, shader=shader),
        "saturn":    lambda: saturn_image(shader=shader, palette=palette),
        "pyramid":   lambda: pyramid_image(shader=shader, palette=palette),
        "helix":     lambda: helix_image(shader=shader, palette=palette),
        "city":      lambda: city_image(shader=shader, palette=palette),
    }
    if key not in builders:
        raise ValueError(f"unknown model {name_or_path!r}; choose {BUILTIN_MODELS} or an .obj/.stl/.blend path")
    return builders[key]()

def parse(img: bytes):
    if img[:4] != MAGIC:
        raise ValueError("bad magic")
    ver, flags, count, size, dist, slen, ntex = struct.unpack_from("<BBHIHBB", img, 4)
    pal = list(img[16:32])
    sh = bytes(img[32:32 + slen])
    if ver == VERSION:
        return dict(version=ver, geom=bool(flags & 1), has_tex=False, ntri=count, obj_count=1,
                    size=size, dist=dist, ntex=0, palette=pal, shader=sh,
                    table=b"", payload=img[64:64 + size], textures=b"")
    if ver == VERSION_V2:
        table = img[64:64 + 512]
        payload = img[64 + 512:64 + 512 + size]
        tex_off = 64 + 512 + size
        textures = img[tex_off:tex_off + ntex * 32768]
        objs = [geom.ObjEntry.unpack(table[32 * i:32 * i + 32]) for i in range(count)]
        return dict(version=ver, geom=bool(flags & 1), has_tex=bool(flags & 2), ntri=count, obj_count=count,
                    size=size, dist=dist, ntex=ntex, palette=pal, shader=sh,
                    table=table, objs=objs, payload=payload, textures=textures)
    raise ValueError(f"unsupported CRAC image version {ver}")


def build_scene_v2(objs, models_bytes: bytes, textures: bytes = b"", dist=geom.DIST0,
                   palette=None, shader=b"") -> bytes:
    """Build a Stage B v2 CRAC image: 64 B header + 512 B table + models + textures (32 KiB each)."""
    if not 1 <= len(objs) <= 16:
        raise ValueError(f"obj_count must be 1..16 (got {len(objs)})")
    if len(models_bytes) % 4:
        models_bytes = models_bytes + b"\0" * ((-len(models_bytes)) % 4)
    if len(models_bytes) > MAX_PAYLOAD or len(shader) > 32:
        raise ValueError("models_bytes or shader too large")
    pal = list(palette or display.DEFAULT_PALETTE)
    if len(pal) != 16:
        raise ValueError("palette must have 16 entries")
    if len(textures) % 32768:
        textures = textures + b"\0" * ((-len(textures)) % 32768)
    ntex = len(textures) // 32768
    if ntex > 255:
        raise ValueError("too many textures")
    flags = FLAG_GEOM | (FLAG_TEX if ntex > 0 else 0)
    hdr = MAGIC + struct.pack("<BBHIHBB", VERSION_V2, flags, len(objs), len(models_bytes),
                              dist, len(shader), ntex)
    hdr += bytes(c & 0x3F for c in pal) + bytes(shader).ljust(32, b"\0")
    assert len(hdr) == 64
    tbl = b"".join(o.pack() for o in objs[:16]).ljust(512, b"\0")
    return hdr + tbl + models_bytes + textures


# ---------------------------------------------------------------- texture showcase scene
# 5x7 bitmap glyphs (deterministic, no font files): each row is 5 bits, MSB = left column.
_GLYPHS = {
    "C": (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E), "R": (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    "A": (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11), "T": (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E), "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "N": (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11), "G": (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    "P": (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10), "U": (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E), "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F), "6": (0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E), " ": (0,) * 7,
}

def _stamp_text(idx, text, x0, y0, px, color, shadow=None):
    """Draw text into an index array with px x px pixels per glyph dot (optional 1-dot drop shadow)."""
    for k, ch in enumerate(text):
        g = _GLYPHS[ch]
        for r, bits in enumerate(g):
            for c in range(5):
                if (bits >> (4 - c)) & 1:
                    x, y = x0 + (k * 6 + c) * px, y0 + r * px
                    if shadow is not None:
                        idx[y + px // 2:y + px + px // 2, x + px // 2:x + px + px // 2] = shadow
                    idx[y:y + px, x:x + px] = color
    return idx

def _ri(ramp, level):
    """Texel index for TEX_4BPP_SHADE: ramp (0 grey, 1 red, 2 green, 3 blue) x shade 0..3."""
    return (ramp << 2) | level

def make_atlas_texture() -> np.ndarray:
    """256x256 index atlas, four 128x128 tiles: bricks | CRAC label / UV grid | target rings."""
    yy, xx = np.mgrid[0:128, 0:128]
    # Q0 bricks: red bricks, grey mortar, staggered rows, a little per-brick variation
    row = yy // 16
    bx = (xx + (row & 1) * 16) // 32
    mortar = ((yy % 16) < 2) | (((xx + (row & 1) * 16) % 32) < 2)
    var = ((bx * 5 + row * 3) % 3 == 0)
    edge = ((yy % 16) == 2) | (((xx + (row & 1) * 16) % 32) == 2)
    q0 = np.where(mortar, _ri(0, 1), np.where(edge, _ri(1, 3), np.where(var, _ri(1, 1), _ri(1, 2))))
    # Q1 label: blue plate, light border, "CRAC" with a shadow
    q1 = np.full((128, 128), _ri(3, 1))
    q1[(xx < 6) | (xx >= 122) | (yy < 6) | (yy >= 122)] = _ri(0, 3)
    q1[(xx == 6) | (xx == 121) | (yy == 6) | (yy == 121)] = _ri(3, 0)
    _stamp_text(q1, "CRAC", 18, 36, 4, _ri(0, 3), shadow=_ri(3, 0))
    _stamp_text(q1, "GPU", 38, 78, 3, _ri(1, 3))
    # Q2 UV grid: green checker of 16-texel cells with grid lines every 32 texels
    chk = ((xx >> 4) ^ (yy >> 4)) & 1
    q2 = np.where(chk == 1, _ri(2, 2), _ri(2, 1))
    q2[((xx % 32) == 0) | ((yy % 32) == 0)] = _ri(0, 3)
    q2[(xx == 127) | (yy == 127)] = _ri(0, 3)
    # Q3 target rings: alternating red / grey rings around a blue bullseye
    rr = np.sqrt((xx - 63.5) ** 2 + (yy - 63.5) ** 2)
    ring = (rr // 10).astype(int)
    q3 = np.where(ring % 2 == 0, _ri(1, 2), _ri(0, 3))
    q3[rr < 10] = _ri(3, 2)
    q3[rr >= 60] = _ri(0, 0)
    out = np.zeros((256, 256), np.uint8)
    out[:128, :128], out[:128, 128:], out[128:, :128], out[128:, 128:] = q0, q1, q2, q3
    return out

def make_chip_texture() -> np.ndarray:
    """256x256 index texture of a QFN-style package top: dark body, gold-ish pins, CRAC marking.
    Rows 0..31 also hold a pin strip used by the slab's side faces."""
    yy, xx = np.mgrid[0:256, 0:256]
    out = np.full((256, 256), _ri(0, 0), np.uint8)
    body = (xx >= 20) & (xx < 236) & (yy >= 20) & (yy < 236)
    out[body] = _ri(0, 1)
    # pins on all four edges: 12 per side
    pitch = 18
    on_pin = ((xx - 20) % pitch < 10) & (xx >= 20) & (xx < 236)
    on_pin_v = ((yy - 20) % pitch < 10) & (yy >= 20) & (yy < 236)
    out[(yy < 16) & on_pin] = _ri(1, 3)
    out[(yy >= 240) & on_pin] = _ri(1, 3)
    out[(xx < 16) & on_pin_v] = _ri(1, 3)
    out[(xx >= 240) & on_pin_v] = _ri(1, 3)
    # pin-1 dot and marking
    out[((xx - 44) ** 2 + (yy - 44) ** 2) < 64] = _ri(0, 3)
    _stamp_text(out, "CRAC", 69, 70, 5, _ri(0, 3))
    _stamp_text(out, "TSMC 180", 81, 130, 2, _ri(0, 2))
    _stamp_text(out, "2026", 105, 156, 2, _ri(0, 2))
    # die-window hint: a small blue square of "silicon"
    die = (xx >= 160) & (xx < 208) & (yy >= 184) & (yy < 220)
    out[die] = np.where(((xx[die] >> 2) ^ (yy[die] >> 2)) & 1, _ri(3, 2), _ri(3, 1))
    return out

def _box_uv_mesh(sx, sy, sz):
    v, t, _ = bake.cube()
    return v * np.array([sx, sy, sz]), t, None

def _quad_uvs(u0, v0, u1, v1, rot=0):
    q = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    q = q[rot:] + q[:rot]
    return [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]

def tex_showcase_scene(spin=True):
    """3-object textured scene, two texture slots: atlas cube (four atlas tiles), CRAC chip slab
    (slot 1), brick pyramid. Every face uses a sub-rectangle of a 256x256 texture."""
    from . import shader as _sh
    atlas, chip = make_atlas_texture(), make_chip_texture()
    textures = pack_texture_4bpp(atlas) + pack_texture_4bpp(chip)
    m_cube, m_slab, m_pyr = _showcase_models()
    b0 = 0x1040000
    b1, b2 = b0 + len(m_cube), b0 + len(m_cube) + len(m_slab)
    fl = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_TEXTURED | geom.OBJ_FLAG_PAD | (geom.OBJ_FLAG_SPIN if spin else 0)
    objs = [
        geom.ObjEntry(model_base=b0, ntri=len(m_cube) // 48, flags=fl, pos=(0, 50, 0), scale=240,
                      ax=232, ay=16, sp_ax=0, sp_ay=4, tex_base_u16=0),
        geom.ObjEntry(model_base=b1, ntri=len(m_slab) // 48, flags=fl, pos=(300, -170, 40), scale=170,
                      ax=40, ay=200, sp_ax=0, sp_ay=252, tex_base_u16=256),
        geom.ObjEntry(model_base=b2, ntri=len(m_pyr) // 48, flags=fl, pos=(-300, -150, 40), scale=190,
                      ax=8, ay=0, sp_ax=0, sp_ay=8, tex_base_u16=0),
    ]
    return build_scene_v2(objs, m_cube + m_slab + m_pyr, textures=textures, shader=_sh.TEX_4BPP_SHADE)


# Stage C chip profile (crac_pkg::STAGE_C) demo settings: 50 % checker screen-door on palette base 5 only,
# mipmaps on (max LOD 3, bias 0), 4x4 tiled texture layout + cache.
STAGE_C_SCREENDOOR = 0x5A5A | (5 << 16) | (1 << 20)
STAGE_C_MIP_CFG = 0x07
STAGE_C_GLASS_PAL = 5


def stage_c_scene(spin=True, tiled=True):
    """Stage C demo: the texture showcase objects with 4-level mip chains (atlas chain at RAM B +0,
    chip chain at +0xAA00), a large receding textured floor (mip LOD changes with distance), and an
    untextured glass slab on palette base STAGE_C_GLASS_PAL for the screen-door mask. tiled=True stores
    every level in the 4x4 tiled layout (RASTER_OPT[2])."""
    from . import shader as _sh
    from . import mipmap
    chain_a, _ = mipmap.build_mip_chain(make_atlas_texture(), tiled=tiled)
    chain_c, _ = mipmap.build_mip_chain(make_chip_texture(), tiled=tiled)
    tb_chip = len(chain_a) >> 7                          # 0xAA00 / 128
    m_cube, m_slab, m_pyr = _showcase_models()
    floor_uvs = []
    for q in range(6):                                   # top face: UV grid tile, other faces: brick tile
        floor_uvs += _quad_uvs(0, 128, 127.75, 255.75) if q == 3 else _quad_uvs(0, 0, 15.75, 15.75)
    m_floor = model_bytes_uv(_box_uv_mesh(1.0, 0.02, 1.0), np.array(floor_uvs), scale=1.0, pal_base=0,
                             gouraud=True, dither=False, shader=True)
    m_glass = model_bytes(_box_uv_mesh(0.9, 0.7, 0.04), scale=1.0, pal_base=STAGE_C_GLASS_PAL, ramp_log2=1,
                          gouraud=False, dither=False)
    models = [m_cube, m_slab, m_pyr, m_floor, m_glass]
    bases = [0x1040000]
    for m in models[:-1]:
        bases.append(bases[-1] + len(m))
    sp = geom.OBJ_FLAG_SPIN if spin else 0
    ft = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_TEXTURED | geom.OBJ_FLAG_PAD | sp
    objs = [
        geom.ObjEntry(model_base=bases[0], ntri=len(m_cube) // 48, flags=ft, pos=(0, 60, 60), scale=200,
                      ax=232, ay=16, sp_ax=0, sp_ay=4, tex_base_u16=0),
        geom.ObjEntry(model_base=bases[1], ntri=len(m_slab) // 48, flags=ft, pos=(300, -40, 60), scale=150,
                      ax=40, ay=200, sp_ax=0, sp_ay=252, tex_base_u16=tb_chip),
        geom.ObjEntry(model_base=bases[2], ntri=len(m_pyr) // 48, flags=ft, pos=(-300, -40, 60), scale=160,
                      ax=8, ay=0, sp_ax=0, sp_ay=8, tex_base_u16=0),
        geom.ObjEntry(model_base=bases[3], ntri=len(m_floor) // 48,
                      flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_TEXTURED, pos=(0, -200, 200), scale=380,
                      ax=230, ay=0, sp_ax=0, sp_ay=0, tex_base_u16=0),
        geom.ObjEntry(model_base=bases[4], ntri=len(m_glass) // 32, flags=geom.OBJ_FLAG_VISIBLE | sp,
                      pos=(-60, 40, -150), scale=330, ax=0, ay=20, sp_ax=0, sp_ay=2, tex_base_u16=0),
    ]
    return build_scene_v2(objs, b"".join(models), textures=chain_a + chain_c, shader=_sh.TEX_4BPP_SHADE)


def _showcase_models():
    """Textured models of tex_showcase_scene: atlas cube, chip slab, brick pyramid (48 B triangles)."""
    H = 127.75                                           # stay inside a 128-texel tile
    # (tile u, tile v, corner rotation) per bake.cube() quad: x-, x+, y-, y+, z-, z+
    tiles = [(0, 0, 0), (128, 0, 3), (0, 128, 0), (128, 128, 0), (128, 0, 3), (0, 0, 0)]
    cube_uvs = []
    for (tu, tv, rot) in tiles:
        cube_uvs += _quad_uvs(tu, tv, tu + H, tv + H, rot)
    m_cube = model_bytes_uv(bake.cube(), np.array(cube_uvs), scale=0.62, pal_base=0, gouraud=True,
                            dither=False, shader=True)
    # chip slab: bake.cube() quads are x-, x+, y-, y+, z-, z+; y is the thin axis (top/bottom = package face)
    slab_uvs = []
    for q in range(6):
        if q in (2, 3):
            slab_uvs += _quad_uvs(0, 0, 255.99, 255.99)
        else:
            slab_uvs += _quad_uvs(20, 0, 236, 15.75)    # pin strip
    m_slab = model_bytes_uv(_box_uv_mesh(1.0, 0.16, 1.0), np.array(slab_uvs), scale=0.75, pal_base=0,
                            gouraud=True, dither=False, shader=True)
    # pyramid: square base (y = -1) + apex; sides use the brick tile, base the grid tile
    pv = np.array([[-1, -1, -1], [1, -1, -1], [1, -1, 1], [-1, -1, 1], [0, 1, 0]], float)
    pt = np.array([(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (0, 2, 1), (0, 3, 2)])
    side = [(0, H), (H, H), (H / 2, 0)]
    p_uvs = [side] * 4 + [[(0, 128), (H, 128 + H), (H, 128)], [(0, 128), (0, 128 + H), (H, 128 + H)]]
    m_pyr = model_bytes_uv((pv, pt, None), np.array(p_uvs), scale=0.6, pal_base=0, gouraud=True,
                           dither=False, shader=True)
    return m_cube, m_slab, m_pyr
