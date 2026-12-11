# CRAC GPU top-level build, lint, simulation, and FPGA flow.
# Tools: Icarus 12, Verilator 5.020, Yosys, cocotb 1.9, Python 3 + numpy + Pillow.

RTL_PKG  := rtl/pkg/crac_mem_pkg.sv rtl/pkg/crac_pkg.sv
RTL_SRCS := $(RTL_PKG) $(filter-out $(RTL_PKG),$(shell find rtl -name '*.sv' -not -path 'rtl/chip/*' | sort))
# Pad-ring top: TSMC IO cells, simulated with tb/models/tsmc18_io_stub.v
CHIP_SRCS := $(RTL_SRCS) $(wildcard rtl/chip/*.sv) tb/models/tsmc18_io_stub.v
# Top modules to lint.
TOPS     := sync2 client_mux display_top psram_ctrl raster_top tex_fetch obj_reg_block obj_walker geom_engine boot_fsm snes_pad spi_csr perf_counters cmd_proc copy_engine compute_lsu compute_core tensor_mac rt_unit obi_to_csr csr_cdc crac_croc_bridge crac_croc_top crac_core crac_top
FPGA_TOPS := crac_m1_1_top crac_fpga_top top_raster top_gpu
FPGA_SRCS := $(shell find fpga -name '*.sv' | sort) tb/fpga_stubs/xilinx_stubs.sv
PY       := python3

.PHONY: all lint test quick model-test rtl-test psram-model-selftest vsim golden fpga clean

all: lint test

lint:
	@for t in $(TOPS); do \
	  verilator --lint-only -Wall --top-module $$t $(RTL_SRCS) || exit 1; \
	  echo "verilator lint: $$t OK"; done
	@mkdir -p build && iverilog -g2012 -o build/lint.vvp $(RTL_SRCS) && echo "icarus compile OK"
	@for t in $(TOPS); do yosys -q -p "read_verilog -sv $(RTL_SRCS); hierarchy -check -top $$t" || exit 1; done && echo "yosys parse OK"
	@verilator --lint-only -Wall -Wno-PINCONNECTEMPTY --top-module crac_chip_core $(RTL_SRCS) rtl/chip/crac_chip_core.sv && echo "verilator lint: crac_chip_core OK"
	@iverilog -g2012 -s chip -o build/lint_chip.vvp $(CHIP_SRCS) && echo "icarus compile (pad ring + stubs): chip OK"
	@iverilog -g2012 -s chip_rgb444 -o build/lint_chip_rgb444.vvp $(CHIP_SRCS) && echo "icarus compile (pad ring + stubs): chip_rgb444 OK"
	@iverilog -g2012 -s chip_rgb444 -Pchip_rgb444.STAGE=3 -o build/lint_chip_stage_c.vvp $(CHIP_SRCS) && echo "icarus compile (pad ring + stubs): chip_rgb444 STAGE=3 (Stage C) OK"
	@iverilog -g2012 -s chip_rgb444 -Pchip_rgb444.STAGE=5 -o build/lint_chip_stage_e.vvp $(CHIP_SRCS) && echo "icarus compile (pad ring + stubs): chip_rgb444 STAGE=5 (Stage E) OK"
	@verilator --lint-only -Wall -Wno-PINCONNECTEMPTY -Wno-ASSIGNIN -Wno-TIMESCALEMOD -GSTAGE=5 --top-module chip_rgb444 $(CHIP_SRCS) && echo "verilator lint (pad ring + stubs): chip_rgb444 STAGE=5 (Stage E) OK"
	@iverilog -g2012 -s chip_rgb444_bus2 -o build/lint_chip_rgb444_bus2.vvp $(CHIP_SRCS) && echo "icarus compile (pad ring + stubs): chip_rgb444_bus2 OK"
	@iverilog -g2012 -s chip_rgb444_bus2 -Pchip_rgb444_bus2.STAGE=6 -o build/lint_chip_stage_f.vvp $(CHIP_SRCS) && echo "icarus compile (pad ring + stubs): chip_rgb444_bus2 STAGE=6 (Stage F) OK"
	@yosys -q -p "read_verilog -sv $(RTL_SRCS) rtl/chip/crac_chip_core.sv; hierarchy -check -top crac_chip_core" && echo "yosys parse: crac_chip_core OK"
	@for st in 3 4 5 6; do \
	  verilator --lint-only -Wall -Wno-PINCONNECTEMPTY -GSTAGE=$$st -GPAL_RGB_BITS=12 --top-module crac_chip_core $(RTL_SRCS) rtl/chip/crac_chip_core.sv || exit 1; \
	  verilator --lint-only -Wall -Wno-PINCONNECTEMPTY -GSTAGE=$$st --top-module crac_croc_top $(RTL_SRCS) || exit 1; \
	  yosys -q -p "read_verilog -sv $(RTL_SRCS) rtl/chip/crac_chip_core.sv; chparam -set STAGE $$st -set PAL_RGB_BITS 12 crac_chip_core; hierarchy -check -top crac_chip_core" || exit 1; \
	  iverilog -g2012 -s crac_chip_core -Pcrac_chip_core.STAGE=$$st -Pcrac_chip_core.PAL_RGB_BITS=12 -o build/lint_stage.vvp $(RTL_SRCS) rtl/chip/crac_chip_core.sv || exit 1; \
	  echo "lint (verilator, yosys, icarus): STAGE=$$st crac_chip_core + crac_croc_top OK"; done
	@for t in $(FPGA_TOPS); do \
	  verilator --lint-only -Wall -Wno-PINCONNECTEMPTY -Wno-DECLFILENAME -Wno-PROCASSINIT -Wno-SYNCASYNCNET --top-module $$t $(RTL_SRCS) $(FPGA_SRCS) || exit 1; \
	  echo "verilator lint (fpga): $$t OK"; done
	@verilator --lint-only -Wall -Wno-PINCONNECTEMPTY -Wno-DECLFILENAME -Wno-PROCASSINIT -Wno-SYNCASYNCNET -GSLIDES_EN=1 --top-module top_gpu $(RTL_SRCS) $(FPGA_SRCS) && echo "verilator lint (fpga): top_gpu SLIDES_EN=1 OK"

test:
	$(PY) -m pytest

model-test:
	$(PY) -m pytest model/tests

rtl-test:
	$(PY) -m pytest tb

# The APS6404L model's own regression, run on a copy so third_party/ stays read-only.
psram-model-selftest:
	@rm -rf build/psram_model && mkdir -p build && cp -r third_party/psram_model build/psram_model
	cd build/psram_model && sh run_all.sh

# Full-chip Verilator runs: crac_core (feeder) and crac_top (boot -> geometry -> raster) + zero-delay
# QSPI fakes, frames vs the golden model.
vsim:
	$(PY) -m pytest tb/vsim

golden:
	$(PY) -I tools/make_golden.py

# ---------------------------------------------------------------- simframe
# VGA frame capture + golden-image check. Backdoor = Icarus + APS6404L timing model,
# scanout = Verilator + qspi_fake. Output: sim/frames/<scene>/ (gitignored).
SCENE  ?= assets/scenes/one_tri.txt
MODE   ?= both
SIM    ?= auto
FRAMES ?= 1
CORNER ?= max
SF_OPTS = --mode $(MODE) --sim $(SIM) --frames $(FRAMES) --corner $(CORNER)
.PHONY: simframe framegolden framecheck framecheck-all
simframe:       ; $(PY) scripts/simframe.py sim $(SCENE) $(SF_OPTS)
framegolden:    ; $(PY) scripts/simframe.py golden $(SCENE)
framecheck:     ; $(PY) scripts/simframe.py check $(SCENE) $(SF_OPTS)
framecheck-all: ; $(PY) scripts/simframe.py check-all $(SF_OPTS)

fpga: golden
	vivado -mode batch -source fpga/scripts/build_m1_1.tcl
	vivado -mode batch -source fpga/scripts/build_full.tcl

TOP    ?= top_raster
VIVADO ?= $(if $(shell command -v vivado 2>/dev/null),vivado,vivado.bat)
STAGE  ?=
SLIDES ?=
.PHONY: project bit prog prog-flash reports
project: ; $(VIVADO) -mode batch -nojournal -nolog -source fpga/scripts/create_project.tcl -tclargs $(TOP)
bit:     ; STAGE=$(STAGE) SLIDES=$(SLIDES) $(VIVADO) -mode batch -nojournal -nolog -source fpga/scripts/build.tcl -tclargs $(TOP)
prog:    ; $(VIVADO) -mode batch -nojournal -nolog -source fpga/scripts/program.tcl -tclargs $(TOP)
prog-flash: ; $(VIVADO) -mode batch -nojournal -nolog -source fpga/scripts/program_flash.tcl -tclargs $(TOP)
reports:
	@echo "=== $(TOP) reports (build/reports/$(TOP)) ==="
	@grep -E -A 6 "Design Timing Summary|Clock Summary" build/reports/$(TOP)/timing.rpt || true
	@grep -E -A 12 "Slice Logic Distribution|1\. Slice Logic" build/reports/$(TOP)/utilization.rpt | head -25 || true
	@tail -20 build/reports/$(TOP)/drc.rpt || true

# Test groups: disjoint, together they are the whole suite (tb/pkg/test_test_groups.py checks).
TEST_FAST   := model/tests tb/pkg tb/sync2 tb/async_fifo tb/raster_div tb/shader tb/feeder tb/geom \
               tb/tools tb/fpga_constraints tb/qpi_phy tb/psram_model_smoke tb/perf tb/tex_fetch tb/psram_bus2 tb/cmdproc tb/croc tb/copy tb/client_mux tb/compute tb/tensor tb/rt tb/shader_mt tb/mipmap tb/overlay_csr tb/libcrac tb/csr_irq tb/slide_seq tb/near_clip
TEST_MEM    := tb/psram_ctrl
TEST_PIXEL  := tb/display tb/overlay tb/raster tb/fpga_top tb/simframe tb/top_raster tb/top_gpu
TEST_SYSTEM := tb/core tb/fpga_full tb/rt_frame tb/fw_rt tb/fw_demo tb/croc_real
TEST_CHIP   := tb/chip tb/vsim
PYTEST      := $(PY) -m pytest -q -p no:warnings -rfE

CROC_DIR    ?= $(firstword $(wildcard third_party/croc $(shell git rev-parse --git-common-dir 2>/dev/null)/../third_party/croc))

.PHONY: test-fast test-mem test-pixel test-system test-chip test-gl test-mipmap test-rt-frame rt-frame-png test-overlay test-fw test-extra test-croc-real test-near-clip
test-fast:      ; $(PYTEST) $(TEST_FAST)
test-near-clip: ; $(PYTEST) tb/near_clip model/tests/test_near_clip.py
test-mem:    ; $(PYTEST) $(TEST_MEM)
test-pixel:  ; $(PYTEST) $(TEST_PIXEL)
test-system: ; $(PYTEST) $(TEST_SYSTEM)
test-chip:   ; $(PYTEST) $(TEST_CHIP)
test-mipmap: ; $(PYTEST) tb/mipmap
test-rt-frame: ; $(PYTEST) tb/rt_frame
test-overlay: ; $(PYTEST) tb/overlay_csr tb/overlay
# libcrac demo firmware (sw/demos/*.hex: rt_scene, mandel_zoom, story, blur, pong) on the RV32I stand-in + crac_croc_top
test-fw:     ; $(PYTEST) tb/fw_rt tb/fw_demo
# Real pulp-platform/croc OBI integration cross-check (skips gracefully if CROC_DIR is absent)
test-croc-real:
	@if [ -n "$(CROC_DIR)" ] && [ -f "$(CROC_DIR)/Bender.yml" ]; then \
	  CROC_DIR="$(CROC_DIR)" $(PYTEST) -s tb/croc_real; \
	else \
	  echo "SKIP test-croc-real: pulp-platform/croc not found (set CROC_DIR or clone into third_party/croc)"; \
	fi
# Extra unit-level coverage for 08 and 11..16 (client_mux, cmd_proc, copy, compute, MT, tensor, RT, mipmap)
test-extra:  ; $(PYTEST) tb/client_mux tb/cmdproc/test_cmdproc_extra.py tb/copy/test_copy_extra.py tb/compute/test_compute_extra.py tb/shader_mt/test_shader_mt_extra.py tb/tensor/test_tensor_extra.py tb/rt/test_rt_extra.py tb/mipmap/test_mipmap_extra.py
# Golden-model RT demo frame (raygen -> shadow -> shade kernel), 320x240 RGB preview PNG
RT_FRAME_PNG ?= build/rt_frame/model.png
rt-frame-png: ; $(PY) scripts/rt_frame.py --out $(RT_FRAME_PNG)
# gate-level raster (Yosys netlist, ~1 h); the gate-level geometry tests are in test-fast
test-gl:     ; GL_RASTER=1 $(PYTEST) -k gate_level tb/raster

# Fast subset (skips the multi-minute full-system and frame-level simulations)
quick:
	$(PY) -m pytest -k "not render and not scanout_from_psram and not display_frames and not raster_frames and not soak and not chip_torus"


clean:
	rm -rf build sim_build results.xml .pytest_cache sim/frames
