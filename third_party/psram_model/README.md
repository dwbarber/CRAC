# APS6404L timing model for the CRAC QSPI Pmod

A simulation model of the APS6404L-3SQR PSRAM (the part on the Tiny Tapeout QSPI Pmod) with timing taken from the datasheet. It also models the board delays between your controller's flip-flops and the chip pins. Use it to bring up `psram_ctrl` and the QSPI PHY before the Pmod arrives.

```
rtl/aps6404l.v          the chip: SPI + QPI, all commands, timing checkers
rtl/aps6404l_defs.vh    error-class numbers (errc[] index)
rtl/qspi_pmod.v         the Pmod: 2x APS6404L on a shared bus + per-net delays
tools/qspi_timing.py    analytic capture window, Basys 3 RC estimates, sample-point picker
tb/qspi_master_bfm.vh   behavioral master with ps-accurate, abusable timing
tb/tb_directed.v        every command + one negative test per checker
tb/tb_window.v          sweeps the sample point across a full SCK period
tb/tb_tinyqv.v          cross-check against tinyQV's silicon-proven controller
ext/tinyqv_qspi_ctrl.v  tinyQV cpu/qspi_ctrl.v (Apache-2.0, commit 858986b)
run_all.sh              runs everything (Icarus Verilog 12 + python3), ~45 s
```

## How the delay is modelled

The datasheet does not give one read delay. It gives a range. After each SCK falling edge the old data is held for at least **tKOH = 1.5 ns**, and the new data is valid by **tACLK = 2.0 to 5.5 ns**. The model drives exactly that:

```
SCK fall ─┬─ +tKOH ─────────── +tACLK ─────────── next fall
SIO       │ old │   X (invalid)   │  new data …
```

A controller that samples inside that window reads **X**. A bad sample point therefore fails on every run, instead of passing because the random delay happened to be kind. `DELAY_MODE` sets tACLK to max (0), min (1) or a random value per edge (2). `INVALID_MODE=1/2` replaces X with wrong-but-defined bits, for 2-state flows.

The board is modelled separately, in `qspi_pmod.v`, as four transport delays measured to the 50 % point:
- `T_SCK_OUT`, `T_CS_OUT`, `T_SD_OUT`: controller flip-flop to chip pin
- `T_SD_IN`: chip pin to the controller's input flip-flop

Your controller connects with split `sd_o` / `sd_oe` / `sd_i` signals, which is what an FPGA IOBUF or an ASIC bidirectional pad gives you anyway.

The read data is guaranteed stable at your input flip-flop between these two times, measured from the internal clock edge that makes SCK fall:

```
open  = T_SCK_OUT(max) + tACLK(max) + T_SD_IN(max)
close = T_sck + T_SCK_OUT(min) + tKOH + T_SD_IN(min)
```

`tools/qspi_timing.py` computes this. `run_window.sh` checks that the simulation reproduces it.

## Using it with `psram_ctrl`

```verilog
qspi_pmod #(.T_SCK_OUT(9.212), .T_SD_OUT(9.212), .T_CS_OUT(6.052), .T_SD_IN(4.426),
            .DELAY_MODE(0)) pmod (
    .sck(phy_sck), .cs_n({ram_b_cs_n, ram_a_cs_n, flash_cs_n}),
    .sd_o(phy_sd_o), .sd_oe(phy_sd_oe), .sd_i(phy_sd_i));
```

1. Get the corner numbers with `python3 tools/qspi_timing.py --corner max` (and `min`).
2. Run every test twice:
   - max corner with `DELAY_MODE=0`. This checks the setup side (open).
   - min corner with `DELAY_MODE=1`. This checks the hold side (close).
3. Use `DELAY_MODE=2` for long soak runs.
4. At the end of each test, assert that `pmod.ram_a.err_total == 0` and `pmod.ram_b.err_total == 0`.
5. `errc[`E_xxx`]` tells you which rule was broken.

Simulation starts at power-up. The model enforces the 150 µs tPU and the 66h→99h reset, the same as the real chip does. If you need to skip that in short unit tests, set `CHECK_PU=0`.

## What the checkers catch

The model checks these rules:
- tPU, and the mandatory reset before the first command
- 99h without 66h, and tRST
- **tCEM** (8 µs). The burst's bytes are also poisoned to X, so later reads show the data loss.
- tCPH, tCSP, tCHD, tSP/tHD setup and hold
- SCK period limits per command:
  - 03h / 9Fh: 33 MHz
  - QPI 0Bh: 66 MHz
  - everything else at 3.3 V: 109 MHz
  - a page crossing: 84 MHz
- SCK duty cycle
- unknown opcodes, and opcodes used in the wrong SPI/QPI mode
- bus contention, and X on input lines
- page crossings beyond one per burst
- CE# rising in the middle of a write byte

## Verification (`./run_all.sh`, all passing)

| Check | What it proves | Result |
|---|---|---|
| Directed, 9 tACLK × invalid-mode combinations | Every command works:<br>• SPI 03h/0Bh/EBh/02h/38h/9Fh<br>• QPI 02h/38h/0Bh/EBh<br>• 35h/F5h/C0h, reset from SPI and QPI, both RAMs<br><br>All 17 checker classes fire on a deliberate violation, and only the intended one (20 negative tests) | 39/39 × 9 |
| Window sweep, ideal + Basys 3, 12.5/25/50 MHz | The window the simulation produces equals the analytic window, to the 0.25 ns sweep step. Every passing sample point forms one contiguous window | 6/6 match |
| tinyQV cross-check, 3 clocks × 8 latency configs × 3 corners | tinyQV's controller is proven on real APS6404Ls on this Pmod. Every config gives zero checker errors except where a real violation was predicted. Pass/fail of each config matches the prediction from the analytic window and tinyQV's measured sample point | 72/72 agree |

The tinyQV run found one real violation the window math didn't cover. At 100 MHz with `use_neg`, SCK is delayed by half a clock. On the Basys 3 max corner, SCK lags CS by another ~3 ns because SCK carries three chip loads and CS carries one. Together these break **tCHD**. The model flagged it, and adding the CS/SCK skew to the prediction accounted for every one of those errors.

## Limitations

- **Edge rate is not modelled.** The delays are 50 % transport delays. On the Basys 3 every Pmod pin has a **200 Ω series resistor** (rev D schematic, R2–R24). The estimated SCK rise time is 8–16 ns (10–90 %), against the datasheet's 1.5 ns. At 50 MHz SCK the max corner may not even reach full swing, and the model is not valid there. Trust it at 12.5 and 25 MHz on the Basys 3. 50 MHz needs a scope, or a port with the resistors bypassed.
- The capacitance and FPGA I/O numbers in `qspi_timing.py` are estimates. Replace them with Vivado `report_timing` on the IOB paths and a scope measurement once the Pmod arrives.
- The W25Q128 flash on CS0 is not modelled. Plug a model such as picorv32's `spiflash.v` onto the same bus.
- Read ID's manufacturer byte (`MFID = 0Dh`) is not confirmed from the datasheet. KGD `5Dh` is confirmed (Table 4).
- **Use Icarus 12 or a commercial event-driven simulator.** Verilator 5.020 runs an intra-assignment delayed NBA (`x <= #d y`) as a blocking delay, so the output timing comes out wrong. The window close was off by about 25 ns. A 10-line repro is in the plan doc. cocotb + Icarus works.
