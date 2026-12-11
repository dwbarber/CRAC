# Create a Vivado project-mode project in build/vivado/<TOP>/<TOP>.xpr
# Usage: vivado -mode batch -nojournal -nolog -source fpga/scripts/create_project.tcl -tclargs <top>
set top [expr {$argc > 0 ? [lindex $argv 0] : "top_raster"}]
set part xc7a35tcpg236-1
set proj_dir [file normalize "build/vivado/$top"]
file mkdir $proj_dir

# Load Digilent Basys 3 board definition if installed in Vivado's local XilinxBoardStore
if {[info exists ::env(APPDATA)]} {
  set bstore [file join $::env(APPDATA) Xilinx Vivado 2025.1 xhub board_store xilinx_board_store XilinxBoardStore Vivado 2025.1 boards]
  if {[file isdirectory $bstore]} {
    set_param board.repoPaths [list $bstore]
  }
}

create_project $top $proj_dir -part $part -force
set bpart [get_board_parts -quiet digilentinc.com:basys3:part0:1.2]
if {$bpart ne ""} {
  set_property board_part $bpart [current_project]
  puts "INFO: board_part set to $bpart"
} else {
  puts "INFO: board_part digilentinc.com:basys3:part0:1.2 not found; using -part $part"
}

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
    rtl/crac_core.sv rtl/crac_top.sv \
    [lsort [glob fpga/uart/*.sv fpga/soak/*.sv]] \
    fpga/basys3/clocks.sv fpga/basys3/btn_pulse.sv fpga/basys3/btn_to_snes.sv fpga/basys3/seg7_fps.sv fpga/basys3/slide_seq.sv fpga/basys3/sw_flip.sv fpga/basys3/$top.sv]
  set xdc fpga/basys3/constraints/basys3.xdc
}

add_files -norecurse $srcs
set_property file_type SystemVerilog [get_files *.sv]
add_files -fileset constrs_1 -norecurse $xdc
set_property top $top [get_filesets sources_1]
update_compile_order -fileset sources_1
puts "PROJECT_CREATED: $proj_dir/$top.xpr"
