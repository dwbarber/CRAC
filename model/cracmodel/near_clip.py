"""Fixed-point near-plane triangle clipper golden model (feeds addon/07-near-clip).

Operates in camera view space (Q8.8 signed integers matching rtl/geom/geom_engine.sv) before
perspective projection. Clips triangles against Z >= z_near (default 0x0100 = 1.0 in Q8.8),
producing 0, 1, or 2 output triangles with linearly interpolated (x, y, z, i, u, v).

RTL integration into rtl/geom/geom_engine.sv is DEFERRED-PARTNER (partner-owned file).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ViewVert:
    x: int      # Q8.8 signed view-space X
    y: int      # Q8.8 signed view-space Y
    z: int      # Q8.8 signed view-space Z (camera looks +Z)
    i: int = 0  # u0.8 intensity (0..255)
    u: int = 0  # u8.8 texture U (0..65535)
    v: int = 0  # u8.8 texture V (0..65535)


def _lerp_q16(a: int, b: int, t_q16: int) -> int:
    """a + ((b - a) * t_q16) >> 16, exact fixed-point linear interpolation."""
    return a + (((b - a) * t_q16) >> 16)


def _intersect_near(a: ViewVert, b: ViewVert, z_near: int) -> ViewVert:
    """Intersect edge a -> b with plane Z = z_near using u0.16 fixed-point t."""
    dz = b.z - a.z
    assert dz != 0
    t_q16 = ((z_near - a.z) << 16) // dz
    t_q16 = max(0, min(65536, t_q16))
    return ViewVert(
        x=_lerp_q16(a.x, b.x, t_q16),
        y=_lerp_q16(a.y, b.y, t_q16),
        z=z_near,
        i=max(0, min(255, _lerp_q16(a.i, b.i, t_q16))),
        u=max(0, min(65535, _lerp_q16(a.u, b.u, t_q16))),
        v=max(0, min(65535, _lerp_q16(a.v, b.v, t_q16))),
    )


def clip_triangle_near(tri: tuple[ViewVert, ViewVert, ViewVert], z_near: int = 0x0100):
    """Clip one camera-space triangle against Z >= z_near.

    Returns a list of 0, 1, or 2 triangles preserving winding order.
    """
    inside = [v.z >= z_near for v in tri]
    n_in = sum(inside)
    if n_in == 0:
        return []
    if n_in == 3:
        return [tri]
    # Rotate vertex list so the unique vertex (in if n_in==1, out if n_in==2) is first
    if n_in == 1:
        k = inside.index(True)
        v0, v1, v2 = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
        p01 = _intersect_near(v0, v1, z_near)
        p02 = _intersect_near(v0, v2, z_near)
        return [(v0, p01, p02)]
    else:
        k = inside.index(False)
        v0, v1, v2 = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
        p01 = _intersect_near(v0, v1, z_near)
        p02 = _intersect_near(v0, v2, z_near)
        return [(p01, v1, v2), (p01, v2, p02)]
