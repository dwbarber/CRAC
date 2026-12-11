# Non-project Vivado build: synth -> opt -> place -> route -> reports -> bitstream
# Usage: vivado -mode batch -nojournal -nolog -source fpga/scripts/build.tcl -tclargs <top>
set top [expr {$argc > 0 ? [lindex $argv 0] : "top_raster"}]
set part xc7a35tcpg236-1
set bit_dir build/vivado
set rpt_dir build/reports/$top
file mkdir $bit_dir $rpt_dir

set srcs [list rtl/pkg/crac_mem_pkg.sv rtl/pkg/crac_pkg.sv]
if {$top eq "top_raster"} {
  set srcs [concat $srcs \
    [lsort [glob rtl/common/*.sv rtl/psram_ctrl/*.sv rtl/display/*.sv rtl/raster/*.sv]] \
    fpga/basys3/clocks.sv fpga/basys3/scene_rom.sv fpga/basys3/top_raster.sv]
  set xdc fpga/basys3/constraints/basys3_raster.xdc
} else {
  set srcs [concat $srcs \
    [lsort [glob rtl/common/*.sv rtl/csr/*.sv rtl/psram_ctrl/*.sv rtl/display/*.sv \
                 rtl/raster/*.sv rtl/feeder/*.sv rtl/geom/*.sv rtl/boot/*.sv rtl/pad/*.sv]] \
    [lsort [glob -nocomplain rtl/compute/*.sv rtl/tensor/*.sv rtl/rt/*.sv]] \
    rtl/crac_core.sv rtl/crac_top.sv \
    [lsort [glob fpga/uart/*.sv fpga/soak/*.sv]] \
    fpga/basys3/clocks.sv fpga/basys3/btn_pulse.sv fpga/basys3/btn_to_snes.sv fpga/basys3/seg7_fps.sv fpga/basys3/slide_seq.sv fpga/basys3/sw_flip.sv fpga/basys3/$top.sv]
  set xdc fpga/basys3/constraints/basys3.xdc
}

read_verilog -sv $srcs
read_xdc $xdc

set generics {}
if {[info exists ::env(STAGE)] && $::env(STAGE) ne ""} { lappend generics -generic STAGE=$::env(STAGE) }
# SLIDES=1: standalone slide sequencer (top_gpu SLIDES_EN); ROM from 'python3 slides/standalone.py build'
if {[info exists ::env(SLIDES)] && $::env(SLIDES) eq "1"} {
  set rom [file normalize build/slides/slide_rom.mem]
  if {![file exists $rom]} { error "missing $rom: run 'python3 slides/standalone.py build' first" }
  read_mem $rom
  lappend generics -generic SLIDES_EN=1'b1
}
synth_design -top $top -part $part {*}$generics
opt_design
place_design
route_design

report_utilization    -file $rpt_dir/utilization.rpt
report_timing_summary -file $rpt_dir/timing.rpt
report_drc            -file $rpt_dir/drc.rpt
report_cdc            -file $rpt_dir/cdc.rpt
report_datasheet      -file $rpt_dir/datasheet.rpt

set setup_paths [get_timing_paths -max_paths 1 -nworst 1 -setup]
if {[llength $setup_paths] > 0} {
  set wns [get_property SLACK [lindex $setup_paths 0]]
  puts "TIMING_WNS=$wns"
  if {$wns < 0.0} {
    puts "************************************************************"
    puts "*** WARNING: TIMING FAILED (WNS = $wns ns < 0)          ***"
    puts "************************************************************"
  }
}

write_bitstream -force $bit_dir/$top.bit
puts "BITSTREAM_OK: $bit_dir/$top.bit"
