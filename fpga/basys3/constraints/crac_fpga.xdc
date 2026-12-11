## Basys 3 + QSPI Pmod on JA + SNES pad on JB: crac_fpga_top (M1.2-M1.8, Stage A).
## Pins from third_party/digilent-xdc/Basys-3-Master.xdc; Pmod map from qspi-pmod README.
set_property -dict { PACKAGE_PIN W5  IOSTANDARD LVCMOS33 } [get_ports clk]
create_clock -add -name sys_clk_pin -period 10.00 -waveform {0 5} [get_ports clk]
set_property -dict { PACKAGE_PIN U18 IOSTANDARD LVCMOS33 } [get_ports btnC]
set_property -dict { PACKAGE_PIN T18 IOSTANDARD LVCMOS33 } [get_ports btnU]
set_property -dict { PACKAGE_PIN W19 IOSTANDARD LVCMOS33 } [get_ports btnL]
set_property -dict { PACKAGE_PIN T17 IOSTANDARD LVCMOS33 } [get_ports btnR]
set_property -dict { PACKAGE_PIN V17 IOSTANDARD LVCMOS33 } [get_ports {sw[0]}]
set_property -dict { PACKAGE_PIN U16 IOSTANDARD LVCMOS33 } [get_ports {led[0]}]
set_property -dict { PACKAGE_PIN E19 IOSTANDARD LVCMOS33 } [get_ports {led[1]}]
set_property -dict { PACKAGE_PIN U19 IOSTANDARD LVCMOS33 } [get_ports {led[2]}]
set_property -dict { PACKAGE_PIN V19 IOSTANDARD LVCMOS33 } [get_ports {led[3]}]
set_property -dict { PACKAGE_PIN W18 IOSTANDARD LVCMOS33 } [get_ports {led[4]}]
set_property -dict { PACKAGE_PIN U15 IOSTANDARD LVCMOS33 } [get_ports {led[5]}]
set_property -dict { PACKAGE_PIN B18 IOSTANDARD LVCMOS33 } [get_ports RsRx]
set_property -dict { PACKAGE_PIN A18 IOSTANDARD LVCMOS33 } [get_ports RsTx]
## Pmod JA: JA[0..7] = Pmod pins 1,2,3,4,7,8,9,10 = CS0, SD0, SD1, SCK, SD2, SD3, CS1, CS2
set_property -dict { PACKAGE_PIN J1 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[0]}]
set_property -dict { PACKAGE_PIN L2 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[1]}]
set_property -dict { PACKAGE_PIN J2 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[2]}]
set_property -dict { PACKAGE_PIN G2 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[3]}]
set_property -dict { PACKAGE_PIN H1 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[4]}]
set_property -dict { PACKAGE_PIN K2 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[5]}]
set_property -dict { PACKAGE_PIN H2 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[6]}]
set_property -dict { PACKAGE_PIN G3 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 12 } [get_ports {JA[7]}]
## Pmod JB: SNES gamepad (3.3 V from JB pin 6/12). JB1 latch, JB2 clock, JB3 data (pulled down: no pad = absent)
set_property -dict { PACKAGE_PIN A14 IOSTANDARD LVCMOS33 } [get_ports {JB[0]}]
set_property -dict { PACKAGE_PIN A16 IOSTANDARD LVCMOS33 } [get_ports {JB[1]}]
set_property -dict { PACKAGE_PIN B15 IOSTANDARD LVCMOS33 PULLDOWN TRUE } [get_ports {JB[2]}]
## Keep the PHY's output/oe/input registers in the IOBs so the board delays match the
## timing model's T_*_OUT / T_SD_IN estimates (qspi_timing.py). Check report_datasheet.
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/sck_reg}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/cs_n_reg*}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/sd_o_reg*}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/in_p_reg*}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/in_n_reg*}]
## VGA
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
set_property -dict { PACKAGE_PIN P19 IOSTANDARD LVCMOS33 } [get_ports Hsync]
set_property -dict { PACKAGE_PIN R19 IOSTANDARD LVCMOS33 } [get_ports Vsync]

## Clocks: MMCM outputs are crossed only through gray FIFOs, 2-flop syncs and the quasi-static palette.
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
## The Pmod interface is timed by the sample-delay register, not by STA.
set_false_path -to   [get_ports {JA[*]}]
set_false_path -from [get_ports {JA[*]}]
set_false_path -from [get_ports {btn* sw[*] RsRx JB[*]}]
set_false_path -to   [get_ports {led[*] RsTx JB[*]}]

set_property CONFIG_VOLTAGE 3.3 [current_design]
set_property CFGBVS VCCO [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
