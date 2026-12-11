# Write the bitstream into the Basys 3's on-board SPI configuration flash so the FPGA loads it at power-up.
# Usage: vivado -mode batch -nojournal -nolog -source fpga/scripts/program_flash.tcl -tclargs <top>
# Needs: 'make bit TOP=<top>' done with the SPIx4 config properties in the XDC (see fpga/basys3/constraints/*.xdc),
#        board powered, USB-JTAG connected. For power-up boot set jumper JP1 to QSPI afterwards.
set top [expr {$argc > 0 ? [lindex $argv 0] : "top_gpu"}]
set bit [file normalize "build/vivado/$top.bit"]
set mcs [file normalize "build/vivado/$top.mcs"]
set part mx25l3273f-spi-x1_x2_x4      ;# Basys 3 on-board flash (32 Mbit); override with env CFGMEM_PART

if {[info exists ::env(CFGMEM_PART)]} { set part $::env(CFGMEM_PART) }
if {![file exists $bit]} {
  error "Bitstream not found: $bit (run 'make bit TOP=$top' first)"
}

# 1) .bit -> .mcs image for a x4 SPI flash, 4 MB (32 Mbit) at offset 0
write_cfgmem -force -format mcs -interface SPIx4 -size 4 -loadbit "up 0x00000000 $bit" -file $mcs
puts "CFGMEM_IMAGE: $mcs"

# 2) connect to the board
open_hw_manager
connect_hw_server -allow_non_jtag
set targets [get_hw_targets]
if {[llength $targets] == 0} {
  close_hw_manager
  error "No hardware targets found. Check USB cable, power switch, and Xilinx cable drivers."
}
open_hw_target [lindex $targets 0]
set devs [get_hw_devices xc7a35t*]
if {[llength $devs] == 0} { error "No xc7a35t found on the JTAG chain" }
set dev [lindex $devs 0]
current_hw_device $dev
refresh_hw_device -update_hw_probes false $dev

# 3) describe the flash and program it through the FPGA's indirect-programming bridge
set parts [get_cfgmem_parts $part]
if {[llength $parts] == 0} {
  error "Flash part '$part' unknown to this Vivado. List parts with: get_cfgmem_parts *mx25l* (then set CFGMEM_PART)"
}
create_hw_cfgmem -hw_device $dev [lindex $parts 0]
set cfg [get_property PROGRAM.HW_CFGMEM $dev]
set_property PROGRAM.ADDRESS_RANGE  {use_file} $cfg
set_property PROGRAM.FILES          [list $mcs] $cfg
set_property PROGRAM.PRM_FILE       {} $cfg
set_property PROGRAM.UNUSED_PIN_TERMINATION {pull-none} $cfg
set_property PROGRAM.BLANK_CHECK    0 $cfg
set_property PROGRAM.ERASE          1 $cfg
set_property PROGRAM.CFG_PROGRAM    1 $cfg
set_property PROGRAM.VERIFY         1 $cfg
set_property PROGRAM.CHECKSUM       0 $cfg

create_hw_bitstream -hw_device $dev [get_property PROGRAM.HW_CFGMEM_BITFILE $dev]
program_hw_devices $dev
refresh_hw_device $dev
program_hw_cfgmem -hw_cfgmem $cfg
puts "FLASH_PROGRAM_OK: $mcs -> $part"

# 4) reconfigure from the flash (works only with JP1 in the QSPI position)
boot_hw_device $dev
close_hw_target
close_hw_manager
