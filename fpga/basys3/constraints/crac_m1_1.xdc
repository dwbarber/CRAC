## Basys 3, M1.1. Pins from third_party/digilent-xdc/Basys-3-Master.xdc (lines in brackets).
set_property -dict { PACKAGE_PIN W5  IOSTANDARD LVCMOS33 } [get_ports clk]        ;# [7]
create_clock -add -name sys_clk_pin -period 10.00 -waveform {0 5} [get_ports clk]
set_property -dict { PACKAGE_PIN U18 IOSTANDARD LVCMOS33 } [get_ports btnC]       ;# [67]
set_property -dict { PACKAGE_PIN V17 IOSTANDARD LVCMOS33 } [get_ports {sw[0]}]    ;# [12]
set_property -dict { PACKAGE_PIN V16 IOSTANDARD LVCMOS33 } [get_ports {sw[1]}]    ;# [13]
set_property -dict { PACKAGE_PIN W16 IOSTANDARD LVCMOS33 } [get_ports {sw[2]}]    ;# [14]
set_property -dict { PACKAGE_PIN U16 IOSTANDARD LVCMOS33 } [get_ports {led[0]}]   ;# [31]
set_property -dict { PACKAGE_PIN E19 IOSTANDARD LVCMOS33 } [get_ports {led[1]}]   ;# [32]
set_property -dict { PACKAGE_PIN U19 IOSTANDARD LVCMOS33 } [get_ports {led[2]}]   ;# [33]
set_property -dict { PACKAGE_PIN V19 IOSTANDARD LVCMOS33 } [get_ports {led[3]}]   ;# [34]
set_property -dict { PACKAGE_PIN G19 IOSTANDARD LVCMOS33 } [get_ports {vgaRed[0]}]
set_property -dict { PACKAGE_PIN H19 IOSTANDARD LVCMOS33 } [get_ports {vgaRed[1]}]
set_property -dict { PACKAGE_PIN J19 IOSTANDARD LVCMOS33 } [get_ports {vgaRed[2]}]
set_property -dict { PACKAGE_PIN N19 IOSTANDARD LVCMOS33 } [get_ports {vgaRed[3]}]
set_property -dict { PACKAGE_PIN N18 IOSTANDARD LVCMOS33 } [get_ports {vgaBlue[0]}]
set_property -dict { PACKAGE_PIN L18 IOSTANDARD LVCMOS33 } [get_ports {vgaBlue[1]}]
set_property -dict { PACKAGE_PIN K18 IOSTANDARD LVCMOS33 } [get_ports {vgaBlue[2]}]
set_property -dict { PACKAGE_PIN J18 IOSTANDARD LVCMOS33 } [get_ports {vgaBlue[3]}]
set_property -dict { PACKAGE_PIN J17 IOSTANDARD LVCMOS33 } [get_ports {vgaGreen[0]}]
set_property -dict { PACKAGE_PIN H17 IOSTANDARD LVCMOS33 } [get_ports {vgaGreen[1]}]
set_property -dict { PACKAGE_PIN G17 IOSTANDARD LVCMOS33 } [get_ports {vgaGreen[2]}]
set_property -dict { PACKAGE_PIN D17 IOSTANDARD LVCMOS33 } [get_ports {vgaGreen[3]}]
set_property -dict { PACKAGE_PIN P19 IOSTANDARD LVCMOS33 } [get_ports Hsync]      ;# [128]
set_property -dict { PACKAGE_PIN R19 IOSTANDARD LVCMOS33 } [get_ports Vsync]      ;# [129]

## The two MMCM outputs are related by 50 : 25.157. Every crossing is a gray-pointer FIFO,
## a 2-flop sync or the quasi-static palette, so treat them as asynchronous. The gray-pointer
## buses must also arrive within one destination period, so their skew is bounded.
## Overlay CDC cells (u_ofifo, u_ocfg_sync, u_odrain_sync, u_omiss_sync) share the same filters so
## OVERLAY_EN=0 builds stay warning-free while OVERLAY_EN=1 constrains all overlay crossings.
set_clock_groups -asynchronous \
  -group [get_clocks -of_objects [get_pins u_clk/u_mmcm/CLKOUT1]] \
  -group [get_clocks -of_objects [get_pins u_clk/u_mmcm/CLKOUT0]]
set_max_delay -datapath_only 19.0 \
  -from [get_cells -hier -filter {NAME =~ *u_fifo/wgray_reg* || NAME =~ *u_fifo/wbin_reg* || NAME =~ *u_ofifo/wgray_reg* || NAME =~ *u_ofifo/wbin_reg*}] \
  -to   [get_cells -hier -filter {NAME =~ *u_fifo/u_w2r/meta_reg* || NAME =~ *u_ofifo/u_w2r/meta_reg*}]
set_max_delay -datapath_only 19.0 \
  -from [get_cells -hier -filter {NAME =~ *u_fifo/rgray_reg* || NAME =~ *u_fifo/rbin_reg* || NAME =~ *u_ofifo/rgray_reg* || NAME =~ *u_ofifo/rbin_reg*}] \
  -to   [get_cells -hier -filter {NAME =~ *u_fifo/u_r2w/meta_reg* || NAME =~ *u_ofifo/u_r2w/meta_reg*}]
set_max_delay -datapath_only 19.0 \
  -from [get_clocks -of_objects [get_pins u_clk/u_mmcm/CLKOUT1]] \
  -to   [get_cells -hier -filter {NAME =~ *u_ctl_sync/meta_reg* || NAME =~ *u_ocfg_sync/meta_reg*}]
set_max_delay -datapath_only 19.0 \
  -from [get_clocks -of_objects [get_pins u_clk/u_mmcm/CLKOUT0]] \
  -to   [get_cells -hier -filter {NAME =~ *u_frame_sync/u_sync/meta_reg* || NAME =~ *u_ur_sync/u_sync/meta_reg* || NAME =~ *u_odrain_sync/meta_reg* || NAME =~ *u_omiss_sync/u_sync/meta_reg*}]

set_property CONFIG_VOLTAGE 3.3 [current_design]
set_property CFGBVS VCCO [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
