#!/usr/bin/env python3
"""
qspi_timing.py -- read-capture window for the QSPI Pmod PSRAM, analytic.

Every delay is referenced to the controller's *internal* clock edge that
makes SCK fall (the IOB / pad-ring clock). The read data for a nibble is
guaranteed stable at the controller's input flop between

    open  = D_sck_max + tACLK_max + D_in_max
    close = T_sck + D_sck_min + tKOH + D_in_min

after that internal falling edge, where
    D_sck = controller clock-to-pad + board RC delay (50 %) on SCK
    D_in  = board RC delay (50 %) on SDx + pad-to-input-flop delay

Usage:
    qspi_timing.py                       table for the Basys 3 + Pmod
    qspi_timing.py --corner min|max      print qspi_pmod parameters for a corner
    qspi_timing.py --window F_MHZ        print open/close for the sim checker
    qspi_timing.py --board ideal ...     ideal board (all board/FPGA delays 0)

All capacitance / FPGA I/O numbers below are ESTIMATES; replace them with
Vivado `report_timing` / `report_datasheet` numbers and a scope measurement
when the Pmod arrives. The APS6404L numbers are datasheet values.
"""
import argparse, math

# ---------------------------------------------------------------- datasheet
T_ACLK_MIN, T_ACLK_MAX, T_KOH = 2.0, 5.5, 1.5     # ns, APS6404L-3SQR Table 10
T_KHKL_MAX = 1.5                                  # ns, CLK rise/fall (20-80 %) per datasheet
R_PSRAM_DRV = 50.0                                # ohm, "50 ohm output drive strength"

# ---------------------------------------------------------------- estimates
BOARDS = {
    # Basys 3 rev D schematic: every JA/JB/JC Pmod pin has a 200 ohm series resistor.
    "basys3": dict(
        r_series=200.0,
        r_fpga_drv=(25.0, 40.0),     # LVCMOS33 12 mA output impedance, est.
        c_chip=(4.0, 8.0),           # pF per memory pin (3 chips share SCK/SDx), est.
        n_chips_bus=3,
        c_board=(3.0, 6.0),          # pF connector + Pmod traces, est.
        c_fpga=(5.0, 8.0),           # pF FPGA pin (DS181 CIN <= 8 pF)
        fpga_out=(1.0, 4.0),         # ns IOB FF clock -> pad, unloaded, est. (use Vivado)
        fpga_in=(0.5, 2.0),          # ns pad -> IOB FF incl. setup, est. (use Vivado)
    ),
    "ideal": dict(r_series=0.0, r_fpga_drv=(0.0, 0.0), c_chip=(0.0, 0.0), n_chips_bus=3,
                  c_board=(0.0, 0.0), c_fpga=(0.0, 0.0), fpga_out=(0.0, 0.0), fpga_in=(0.0, 0.0)),
}

def rc(board):
    """Elmore time constants (ns) for the three net types, (min, max)."""
    b = board
    out = []
    for k in (0, 1):
        c_load = b["n_chips_bus"] * b["c_chip"][k] + b["c_board"][k]        # pF on the Pmod side
        tau_out = (b["r_fpga_drv"][k] * (b["c_fpga"][k] + c_load) + b["r_series"] * c_load) * 1e-3
        c_cs = b["c_chip"][k] + b["c_board"][k] / 2
        tau_cs = (b["r_fpga_drv"][k] * (b["c_fpga"][k] + c_cs) + b["r_series"] * c_cs) * 1e-3
        tau_in = (R_PSRAM_DRV * (c_load + b["c_fpga"][k]) + b["r_series"] * b["c_fpga"][k]) * 1e-3
        out.append(dict(tau_out=tau_out, tau_cs=tau_cs, tau_in=tau_in))
    return out

def delays(board_name):
    """Per-net 50 % delays (ns) for min and max corners, plus edge times."""
    b = BOARDS[board_name]
    r = rc(b)
    res = {}
    for k, corner in ((0, "min"), (1, "max")):
        ln2 = math.log(2)
        res[corner] = dict(
            T_SCK_OUT=b["fpga_out"][k] + ln2 * r[k]["tau_out"],
            T_SD_OUT=b["fpga_out"][k] + ln2 * r[k]["tau_out"],
            T_CS_OUT=b["fpga_out"][k] + ln2 * r[k]["tau_cs"],
            T_SD_IN=ln2 * r[k]["tau_in"] + b["fpga_in"][k],
            rise_out_10_90=2.197 * r[k]["tau_out"],
            rise_out_20_80=1.386 * r[k]["tau_out"],
            rise_in_10_90=2.197 * r[k]["tau_in"],
        )
    return res

def window(f_mhz, board_name):
    d = delays(board_name)
    t = 1000.0 / f_mhz
    op = d["max"]["T_SCK_OUT"] + T_ACLK_MAX + d["max"]["T_SD_IN"]
    cl = t + d["min"]["T_SCK_OUT"] + T_KOH + d["min"]["T_SD_IN"]
    return t, op, cl

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="basys3", choices=BOARDS)
    ap.add_argument("--corner", choices=["min", "max"])
    ap.add_argument("--window", type=float, metavar="F_MHZ")
    ap.add_argument("--core-mult", type=int, default=2, help="core clock = mult x SCK (for sample-point table)")
    a = ap.parse_args()
    d = delays(a.board)
    if a.corner:
        c = d[a.corner]
        print(" ".join(f"{k}={c[k]:.3f}" for k in ("T_SCK_OUT", "T_SD_OUT", "T_CS_OUT", "T_SD_IN")))
        return
    if a.window:
        t, op, cl = window(a.window, a.board)
        print(f"{t:.4f} {op:.4f} {cl:.4f}")
        return

    print(f"Board: {a.board}")
    for corner in ("min", "max"):
        c = d[corner]
        print(f"  {corner}: SCK/SD out {c['T_SCK_OUT']:.2f} ns, CS out {c['T_CS_OUT']:.2f} ns, SD in {c['T_SD_IN']:.2f} ns;"
              f" edges: out 10-90 {c['rise_out_10_90']:.1f} ns (20-80 {c['rise_out_20_80']:.1f}), in 10-90 {c['rise_in_10_90']:.1f} ns")
    print(f"  PSRAM wants SCK rise/fall <= {T_KHKL_MAX} ns (20-80 %)")
    print()
    print(" SCK MHz | period | open  | close | window | edge check (max corner)")
    for f in (12.5, 25.0, 33.3, 50.0):
        t, op, cl = window(f, a.board)
        half = t / 2
        e = d["max"]["rise_out_10_90"]
        edge = ("ok" if e < 0.3 * half else
                "slow edges, 50 % delay model is approximate" if e < half else
                "SCK may not reach full swing -- model not valid")
        print(f"  {f:6.1f} | {t:6.1f} | {op:5.2f} | {cl:5.2f} | {cl - op:6.2f} | 10-90 {e:.1f} ns vs half-period {half:.1f} ns: {edge}")
    print()
    m = a.core_mult
    print(f"Sample points for a PHY with core clock = {m} x SCK (sample k core edges after the SCK-fall edge):")
    for f in (12.5, 25.0, 50.0):
        t, op, cl = window(f, a.board)
        tc = t / m
        ks = [k for k in range(1, 4 * m) if op <= k * tc <= cl]
        best = min(ks, key=lambda k: abs(k * tc - (op + cl) / 2)) if ks else None
        print(f"  {f:5.1f} MHz: core {1000/tc:5.1f} MHz, passing k = {ks}  -> pick k = {best}"
              + (f" (margins {best*tc-op:.1f} / {cl-best*tc:.1f} ns)" if best else ""))

if __name__ == "__main__":
    main()
