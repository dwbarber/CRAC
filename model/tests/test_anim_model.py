"""Unit tests for model/cracmodel/anim.py (pad scene select, flipbook, bounce, tex scroll)."""
from cracmodel.anim import AnimCtrl
from cracmodel.csr import CSR


def test_anim_all_four_features():
    a = AnimCtrl()
    # Configure velocity (vx=30, vy=-20), bounds (bx=50, by=30), flipbook (stride=4*256, 3 frames, period=2), tex scroll (du=3, dv=-2)
    a.step(wr=1, addr=CSR["ANIM_VEL"], wdata=(((-20) & 0xFFFF) << 16) | 30)
    a.step(wr=1, addr=CSR["ANIM_BOUNDS"], wdata=(30 << 16) | 50)
    a.step(wr=1, addr=CSR["ANIM_FLIPBOOK"], wdata=(2 << 24) | (3 << 16) | 4)
    a.step(wr=1, addr=CSR["ANIM_TEX_SCROLL"], wdata=(((-2) & 0xFF) << 8) | 3)
    a.step(wr=1, addr=CSR["ANIM_CTRL"], wdata=0x1F)  # enable all 4 + clear

    # 1. Pad scene select: R button rising edge increments, L decrements
    a.step(pad_btn=(1 << 11), pad_present=1)
    assert a.cur_scene == 1 and a.outputs()["scene_sel"] == 1
    a.step(pad_btn=(1 << 11), pad_present=1)  # held -> no repeat
    assert a.cur_scene == 1
    a.step(pad_btn=(1 << 10), pad_present=1)
    assert a.cur_scene == 0

    # 2-4. Step 6 frames: check bounce, flipbook, tex scroll
    xs, fbs, us = [], [], []
    for _ in range(6):
        a.step(frame_done=1)
        o = a.outputs()
        xs.append(o["pos_dx"])
        fbs.append(o["model_off"])
        us.append((o["scroll_u"], o["scroll_v"]))
    assert xs == [30, 50, 20, -10, -40, -50]
    assert fbs == [0, 1024, 1024, 2048, 2048, 0]
    assert us[0] == (3, 254) and us[5] == (18, 244)
