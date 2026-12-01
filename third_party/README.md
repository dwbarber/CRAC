# third_party: read-only reference clones

Cloned 2026-11-25 with `--depth 1`; only `psram_model/` is in git. Re-create the rest at these exact commits with `tools/fetch_third_party.sh`. Don't edit these. Anything copied into `rtl/` keeps its license header and gets cited in `docs/DECISIONS.md`.

| Dir | Upstream | Commit | License | Use |
|---|---|---|---|---|
| ttsky26a_TinyGPU_v3 | github.com/pongsagon/ttsky26a_TinyGPU_v3 | 4bf02bd66ad7 | Apache-2.0 | raster/VGA/shader ideas. **Memory controller breaks tCEM** |
| tt_um_pongsagon_tinygpu_v2 | github.com/pongsagon/tt_um_pongsagon_tinygpu_v2 | 09c0ede41703 | Apache-2.0 | OBJconverter (triangle layout) |
| tinyQV | github.com/MichaelBell/tinyQV | 858986b72975 | Apache-2.0 | `cpu/qspi_ctrl.v` sample/latency reference |
| qspi-pmod | github.com/mole99/qspi-pmod | 250aee2c4e1e | Apache-2.0 | schematic, pinout |
| picorv32 | github.com/YosysHQ/picorv32 | ef203c2b0a3f | ISC | `picosoc/spiflash.v` flash model |
| tt08-vga-donut | github.com/a1k0n/tt08-vga-donut | 3d86fffed048 | Apache-2.0 | VGA, Bayer dither |
| gpu | github.com/arghunter/gpu | 341b7ec37d38 | MIT | `renderer/raster.c` second golden ref |
| vortex | github.com/vortexgpgpu/vortex (sparse: docs, hw/rtl/raster) | f53bc480d2fa | Apache-2.0 | raster architecture doc + RTL |
| Borg | github.com/gonsolo/Borg | b7e74b06c92a | **CERN-OHL-S**: tooling ideas only, no RTL copying | |
| digilent-xdc | github.com/Digilent/digilent-xdc | c8644a9fe31c | no LICENSE file in repo (Digilent reference constraints) | `Basys-3-Master.xdc` pins |
| psram_model/ | from Ryan (`psram_model.tar.gz`), extracted 2026-11-25 | — | model: Ryan; `ext/tinyqv_qspi_ctrl.v` Apache-2.0 | APS6404L timing model + `tools/qspi_timing.py` |
