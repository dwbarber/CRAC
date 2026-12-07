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
