# Program Basys 3 (xc7a35t) via Vivado Hardware Manager
# Usage: vivado -mode batch -nojournal -nolog -source fpga/scripts/program.tcl -tclargs <top>
set top [expr {$argc > 0 ? [lindex $argv 0] : "top_raster"}]
set bit [file normalize "build/vivado/$top.bit"]
if {![file exists $bit]} {
  error "Bitstream not found: $bit (run 'make bit TOP=$top' first)"
}

open_hw_manager
connect_hw_server -allow_non_jtag

set targets [get_hw_targets]
if {[llength $targets] == 0} {
  close_hw_manager
  error "No hardware targets found. Check USB cable, JP1=JTAG, power switch, and Xilinx cable drivers."
}
set tgt [lindex $targets 0]
open_hw_target $tgt

set devs [get_hw_devices xc7a35t*]
if {[llength $devs] == 0} {
  set devs [get_hw_devices]
}
if {[llength $devs] == 0} {
  close_hw_target $tgt
  close_hw_manager
  error "No FPGA device found on target $tgt"
}
set dev [lindex $devs 0]
current_hw_device $dev
refresh_hw_device -update_hw_probes false $dev
set_property PROGRAM.FILE $bit $dev
program_hw_devices $dev
refresh_hw_device $dev
puts "PROGRAM_OK: $bit -> $dev ($tgt)"

close_hw_target $tgt
close_hw_manager
