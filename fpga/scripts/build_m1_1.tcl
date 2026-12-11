# Vivado non-project build for the M1.1 bitstream (run from the repo root):
#   make golden && vivado -mode batch -source fpga/scripts/build_m1_1.tcl
# Output: build/fpga/crac_m1_1.bit plus timing/utilization reports.
set part xc7a35tcpg236-1
set out  build/fpga
file mkdir $out
read_verilog -sv [list \
  rtl/pkg/crac_mem_pkg.sv rtl/pkg/crac_pkg.sv rtl/common/sync2.sv rtl/common/rst_sync.sv rtl/common/pulse_sync.sv \
  rtl/common/async_fifo.sv rtl/display/vga_timing.sv rtl/display/palette.sv \
  rtl/display/pix_out.sv rtl/display/scanout_dma.sv rtl/display/display_top.sv \
  fpga/bram/mem_rom.sv fpga/basys3/clocks.sv fpga/basys3/crac_m1_1_top.sv]
read_mem build/golden/testfb.mem
read_xdc fpga/basys3/constraints/crac_m1_1.xdc
synth_design -top crac_m1_1_top -part $part
opt_design
place_design
route_design
report_timing_summary -file $out/timing.rpt
report_utilization    -file $out/utilization.rpt
report_cdc            -file $out/cdc.rpt
write_bitstream -force $out/crac_m1_1.bit
