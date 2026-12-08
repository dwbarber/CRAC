"""Golden model for rtl/feeder/anim_ctrl.sv (front-end animation engine)."""
from .csr import CSR


def _s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if (v & 0x8000) else v


def _s8(v: int) -> int:
    v &= 0xFF
    return v - 0x100 if (v & 0x80) else v


class AnimCtrl:
    """Bit-exact cycle/frame model of anim_ctrl.sv."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.pad_scene_en = 0
        self.flipbook_en = 0
        self.bounce_en = 0
        self.tex_scroll_en = 0
        self.cur_scene = 0
        self.prev_l = 0
        self.prev_r = 0

        self.vx = 0
        self.vy = 0
        self.cur_vx = 0
        self.cur_vy = 0
        self.bx = 0
        self.by = 0
        self.off_x = 0
        self.off_y = 0

        self.stride_256 = 0
        self.nframes = 0
        self.period = 0
        self.fb_div = 0
        self.cur_fb_idx = 0
        self.fb_off = 0

        self.du = 0
        self.dv = 0
        self.scroll_u = 0
        self.scroll_v = 0

    def read(self, addr: int) -> int:
        if addr == CSR["ANIM_CTRL"]:
            return (
                ((self.cur_fb_idx & 0xFF) << 16)
                | ((self.cur_scene & 0xFF) << 8)
                | (self.tex_scroll_en << 3)
                | (self.bounce_en << 2)
                | (self.flipbook_en << 1)
                | self.pad_scene_en
            )
        if addr == CSR["ANIM_VEL"]:
            return ((self.vy & 0xFFFF) << 16) | (self.vx & 0xFFFF)
        if addr == CSR["ANIM_BOUNDS"]:
            return ((self.by & 0xFFFF) << 16) | (self.bx & 0xFFFF)
        if addr == CSR["ANIM_FLIPBOOK"]:
            return ((self.period & 0xFF) << 24) | ((self.nframes & 0xFF) << 16) | (self.stride_256 & 0xFFFF)
        if addr == CSR["ANIM_TEX_SCROLL"]:
            return (
                ((self.scroll_v & 0xFF) << 24)
                | ((self.scroll_u & 0xFF) << 16)
                | ((self.dv & 0xFF) << 8)
                | (self.du & 0xFF)
            )
        return 0

    def outputs(self):
        return dict(
            scene_sel=self.cur_scene & 1 if self.pad_scene_en else 0,
            scene_ovr=bool(self.pad_scene_en),
            model_off=self.fb_off if self.flipbook_en else 0,
            pos_dx=self.off_x if self.bounce_en else 0,
            pos_dy=self.off_y if self.bounce_en else 0,
            scroll_u=self.scroll_u if self.tex_scroll_en else 0,
            scroll_v=self.scroll_v if self.tex_scroll_en else 0,
        )

    def step(self, frame_done: int = 0, pad_btn: int = 0, pad_present: int = 0,
             wr: int = 0, addr: int = 0, wdata: int = 0):
        l_now = ((pad_btn >> 10) & 1) if pad_present else 0
        r_now = ((pad_btn >> 11) & 1) if pad_present else 0
        l_rise = l_now and not self.prev_l
        r_rise = r_now and not self.prev_r
        self.prev_l, self.prev_r = l_now, r_now

        if wr:
            if addr == CSR["ANIM_CTRL"]:
                self.pad_scene_en = wdata & 1
                self.flipbook_en = (wdata >> 1) & 1
                self.bounce_en = (wdata >> 2) & 1
                self.tex_scroll_en = (wdata >> 3) & 1
                if (wdata >> 4) & 1:
                    self.cur_scene = 0
                    self.off_x = 0
                    self.off_y = 0
                    self.cur_vx = self.vx
                    self.cur_vy = self.vy
                    self.fb_div = 0
                    self.cur_fb_idx = 0
                    self.fb_off = 0
                    self.scroll_u = 0
                    self.scroll_v = 0
            elif addr == CSR["ANIM_VEL"]:
                self.vx = _s16(wdata & 0xFFFF)
                self.vy = _s16((wdata >> 16) & 0xFFFF)
                self.cur_vx = self.vx
                self.cur_vy = self.vy
            elif addr == CSR["ANIM_BOUNDS"]:
                self.bx = wdata & 0x7FFF
                self.by = (wdata >> 16) & 0x7FFF
            elif addr == CSR["ANIM_FLIPBOOK"]:
                self.stride_256 = wdata & 0xFFFF
                self.nframes = (wdata >> 16) & 0xFF
                self.period = (wdata >> 24) & 0xFF
            elif addr == CSR["ANIM_TEX_SCROLL"]:
                self.du = _s8(wdata & 0xFF)
                self.dv = _s8((wdata >> 8) & 0xFF)
            return

        # Gamepad L/R edge scene select
        if self.pad_scene_en:
            if r_rise:
                self.cur_scene = (self.cur_scene + 1) & 0xFF
            elif l_rise:
                self.cur_scene = (self.cur_scene - 1) & 0xFF

        if frame_done:
            if self.flipbook_en and self.nframes > 1:
                lim = (self.period - 1) if self.period > 0 else 0
                if self.fb_div >= lim:
                    self.fb_div = 0
                    if self.cur_fb_idx + 1 >= self.nframes:
                        self.cur_fb_idx = 0
                        self.fb_off = 0
                    else:
                        self.cur_fb_idx += 1
                        self.fb_off = (self.fb_off + (self.stride_256 << 8)) & 0x1FFFFFF
                else:
                    self.fb_div += 1

            if self.bounce_en:
                nx = self.off_x + self.cur_vx
                if nx > self.bx:
                    self.off_x = self.bx
                    self.cur_vx = -self.cur_vx
                elif nx < -self.bx:
                    self.off_x = -self.bx
                    self.cur_vx = -self.cur_vx
                else:
                    self.off_x = nx
                ny = self.off_y + self.cur_vy
                if ny > self.by:
                    self.off_y = self.by
                    self.cur_vy = -self.cur_vy
                elif ny < -self.by:
                    self.off_y = -self.by
                    self.cur_vy = -self.cur_vy
                else:
                    self.off_y = ny

            if self.tex_scroll_en:
                self.scroll_u = (self.scroll_u + self.du) & 0xFF
                self.scroll_v = (self.scroll_v + self.dv) & 0xFF
