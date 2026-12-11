## Basys 3 constraints for CRAC Phase 2B (top_gpu):
##   QSPI Pmod on Pmod JB (pins 1..4, 7..10 = CS0, SD0, SD1, SCK, SD2, SD3, CS1, CS2)
##   VGA 640x480@60 Hz + USB-UART (1 Mbaud) + Basys 3 buttons/switches/LEDs
##   Pins verified against Digilent basys3:part0:1.2 part0_pins.xml / Basys-3-Master.xdc.

## 100 MHz system clock
set_property -dict { PACKAGE_PIN W5  IOSTANDARD LVCMOS33 } [get_ports clk]
create_clock -add -name sys_clk_pin -period 10.00 -waveform {0 5} [get_ports clk]

## Pushbuttons: btnC reset, btnU/D/L/R virtual gamepad
set_property -dict { PACKAGE_PIN U18 IOSTANDARD LVCMOS33 } [get_ports btnC]
set_property -dict { PACKAGE_PIN T18 IOSTANDARD LVCMOS33 } [get_ports btnU]
set_property -dict { PACKAGE_PIN U17 IOSTANDARD LVCMOS33 } [get_ports btnD]
set_property -dict { PACKAGE_PIN W19 IOSTANDARD LVCMOS33 } [get_ports btnL]
set_property -dict { PACKAGE_PIN T17 IOSTANDARD LVCMOS33 } [get_ports btnR]

## Slide switches: [0]=color bars, [1]=btn modifier (zoom/light), [2]=toggle spin, [3]=reset pose
set_property -dict { PACKAGE_PIN V17 IOSTANDARD LVCMOS33 } [get_ports {sw[0]}]
set_property -dict { PACKAGE_PIN V16 IOSTANDARD LVCMOS33 } [get_ports {sw[1]}]
set_property -dict { PACKAGE_PIN W16 IOSTANDARD LVCMOS33 } [get_ports {sw[2]}]
set_property -dict { PACKAGE_PIN W17 IOSTANDARD LVCMOS33 } [get_ports {sw[3]}]
set_property -dict { PACKAGE_PIN W15 IOSTANDARD LVCMOS33 } [get_ports {sw[4]}]
set_property -dict { PACKAGE_PIN V15 IOSTANDARD LVCMOS33 } [get_ports {sw[5]}]
set_property -dict { PACKAGE_PIN W14 IOSTANDARD LVCMOS33 } [get_ports {sw[6]}]
set_property -dict { PACKAGE_PIN W13 IOSTANDARD LVCMOS33 } [get_ports {sw[7]}]
set_property -dict { PACKAGE_PIN V2 IOSTANDARD LVCMOS33 } [get_ports {sw[8]}]
set_property -dict { PACKAGE_PIN T3 IOSTANDARD LVCMOS33 } [get_ports {sw[9]}]
set_property -dict { PACKAGE_PIN T2 IOSTANDARD LVCMOS33 } [get_ports {sw[10]}]
set_property -dict { PACKAGE_PIN R3 IOSTANDARD LVCMOS33 } [get_ports {sw[11]}]
set_property -dict { PACKAGE_PIN W2 IOSTANDARD LVCMOS33 } [get_ports {sw[12]}]
set_property -dict { PACKAGE_PIN U1 IOSTANDARD LVCMOS33 } [get_ports {sw[13]}]
set_property -dict { PACKAGE_PIN T1 IOSTANDARD LVCMOS33 } [get_ports {sw[14]}]
set_property -dict { PACKAGE_PIN R2 IOSTANDARD LVCMOS33 } [get_ports {sw[15]}]

## Status LEDs: [0]=underrun [1]=mem_ready [2]=boot_done [3]=ram_a_ok [4]=soak_err [5]=locked [6]=frame_tog [7]=hb
set_property -dict { PACKAGE_PIN U16 IOSTANDARD LVCMOS33 } [get_ports {led[0]}]
set_property -dict { PACKAGE_PIN E19 IOSTANDARD LVCMOS33 } [get_ports {led[1]}]
set_property -dict { PACKAGE_PIN U19 IOSTANDARD LVCMOS33 } [get_ports {led[2]}]
set_property -dict { PACKAGE_PIN V19 IOSTANDARD LVCMOS33 } [get_ports {led[3]}]
set_property -dict { PACKAGE_PIN W18 IOSTANDARD LVCMOS33 } [get_ports {led[4]}]
set_property -dict { PACKAGE_PIN U15 IOSTANDARD LVCMOS33 } [get_ports {led[5]}]
set_property -dict { PACKAGE_PIN U14 IOSTANDARD LVCMOS33 } [get_ports {led[6]}]
set_property -dict { PACKAGE_PIN V14 IOSTANDARD LVCMOS33 } [get_ports {led[7]}]

## 7-segment display: always-on FPS readout (seg7_fps), common anode, active low
set_property -dict { PACKAGE_PIN W7 IOSTANDARD LVCMOS33 } [get_ports {seg[0]}]
set_property -dict { PACKAGE_PIN W6 IOSTANDARD LVCMOS33 } [get_ports {seg[1]}]
set_property -dict { PACKAGE_PIN U8 IOSTANDARD LVCMOS33 } [get_ports {seg[2]}]
set_property -dict { PACKAGE_PIN V8 IOSTANDARD LVCMOS33 } [get_ports {seg[3]}]
set_property -dict { PACKAGE_PIN U5 IOSTANDARD LVCMOS33 } [get_ports {seg[4]}]
set_property -dict { PACKAGE_PIN V5 IOSTANDARD LVCMOS33 } [get_ports {seg[5]}]
set_property -dict { PACKAGE_PIN U7 IOSTANDARD LVCMOS33 } [get_ports {seg[6]}]
set_property -dict { PACKAGE_PIN V7 IOSTANDARD LVCMOS33 } [get_ports dp]
set_property -dict { PACKAGE_PIN U2 IOSTANDARD LVCMOS33 } [get_ports {an[0]}]
set_property -dict { PACKAGE_PIN U4 IOSTANDARD LVCMOS33 } [get_ports {an[1]}]
set_property -dict { PACKAGE_PIN V4 IOSTANDARD LVCMOS33 } [get_ports {an[2]}]
set_property -dict { PACKAGE_PIN W4 IOSTANDARD LVCMOS33 } [get_ports {an[3]}]

## USB-UART (1 Mbaud CSR bridge + power-up ID banner)
set_property -dict { PACKAGE_PIN B18 IOSTANDARD LVCMOS33 } [get_ports RsRx]
set_property -dict { PACKAGE_PIN A18 IOSTANDARD LVCMOS33 } [get_ports RsTx]

## Pmod JB: QSPI PSRAM/Flash Pmod (pins 1..4 = JB[0..3], pins 7..10 = JB[4..7])
set_property -dict { PACKAGE_PIN A14 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[0]}]
set_property -dict { PACKAGE_PIN A16 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[1]}]
set_property -dict { PACKAGE_PIN B15 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[2]}]
set_property -dict { PACKAGE_PIN B16 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[3]}]
set_property -dict { PACKAGE_PIN A15 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[4]}]
set_property -dict { PACKAGE_PIN A17 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[5]}]
set_property -dict { PACKAGE_PIN C15 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[6]}]
set_property -dict { PACKAGE_PIN C16 IOSTANDARD LVCMOS33 SLEW FAST DRIVE 8 } [get_ports {JB[7]}]

## Keep QSPI PHY I/O flops in the IOBs for deterministic board timing
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/sck_reg}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/cs_n_reg*}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/sd_o_reg*}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/sd_oe*}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/in_p_reg*}]
set_property IOB TRUE [get_cells -hier -filter {NAME =~ *u_phy/in_n_reg*}]
set_property IOB TRUE [get_ports {JB[1] JB[2] JB[4] JB[5]}]

## VGA (640x480@60 Hz)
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

## Clocks: MMCM outputs (clk_core 50 MHz, clk_pix 25.157 MHz) cross only via gray FIFO / 2FF sync.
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

## QSPI Pmod is timed by sample_dly rather than STA; human I/O and UART are false-path
set_false_path -to   [get_ports {JB[*]}]
set_false_path -from [get_ports {JB[*]}]
set_false_path -from [get_ports {btn* sw[*] RsRx}]
set_false_path -to   [get_ports {led[*] RsTx}]

set_property CONFIG_VOLTAGE 3.3 [current_design]
set_property CFGBVS VCCO [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 33 [current_design]
set_property CONFIG_MODE SPIx4 [current_design]
