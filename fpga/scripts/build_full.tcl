# Vivado non-project build of crac_fpga_top (M1.2-M1.8 + Stage A), from the repo root:
#   vivado -mode batch -source fpga/scripts/build_full.tcl
set part xc7a35tcpg236-1
set out  build/fpga_full
file mkdir $out
set srcs [concat rtl/pkg/crac_mem_pkg.sv rtl/pkg/crac_pkg.sv [lsort [glob rtl/common/*.sv rtl/csr/*.sv rtl/psram_ctrl/*.sv \
          rtl/display/*.sv rtl/raster/*.sv rtl/feeder/*.sv rtl/geom/*.sv rtl/boot/*.sv rtl/pad/*.sv]] \
          rtl/crac_core.sv rtl/crac_top.sv \
          [lsort [glob fpga/uart/*.sv fpga/soak/*.sv]] fpga/basys3/clocks.sv fpga/basys3/btn_pulse.sv \
          fpga/basys3/crac_fpga_top.sv]
read_verilog -sv $srcs
read_xdc fpga/basys3/constraints/crac_fpga.xdc
synth_design -top crac_fpga_top -part $part
opt_design
place_design
route_design
report_timing_summary -file $out/timing.rpt
report_utilization    -file $out/utilization.rpt
report_cdc            -file $out/cdc.rpt
report_datasheet      -file $out/datasheet.rpt
write_bitstream -force $out/crac_fpga.bit
