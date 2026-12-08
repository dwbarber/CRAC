# crac_cdc.sdc: Clock-domain crossing constraints for crac_chip_core / crac_core (Genus / Innovus).
# Covers the clk_core (50 MHz, 20.0 ns) <-> clk_pix (25.157 MHz, 39.75 ns) boundary in display_top,
# including the optional addon/17 overlay CDC instances (u_ofifo, u_ocfg_sync, u_odrain_sync,
# u_omiss_sync) inside generate block g_ovl when OVERLAY_EN=1.
#
# Guarded with sizeof_collection so OVERLAY_EN=0 builds stay warning-free.

set core_period [expr {[info exists ::env(CORE_PERIOD)] ? $::env(CORE_PERIOD) : 20.0}]
set pix_period  [expr {[info exists ::env(PIX_PERIOD)]  ? $::env(PIX_PERIOD)  : 39.75}]
set cdc_max_dly [expr {$core_period - 1.0}]

if {[sizeof_collection [get_clocks -quiet clk_core]] == 0} {
  if {[sizeof_collection [get_ports -quiet clk_core]] > 0} {
    create_clock -name clk_core -period $core_period [get_ports clk_core]
  }
}
if {[sizeof_collection [get_clocks -quiet clk_pix]] == 0} {
  if {[sizeof_collection [get_ports -quiet clk_pix]] > 0} {
    create_clock -name clk_pix -period $pix_period [get_ports clk_pix]
  }
}

set c_core [get_clocks -quiet clk_core]
set c_pix  [get_clocks -quiet clk_pix]

if {[sizeof_collection $c_core] > 0 && [sizeof_collection $c_pix] > 0} {
  set_clock_groups -asynchronous -group $c_core -group $c_pix
}

# Helper: bound multi-bit Gray/quasi-static CDC skew to < 1 fast clock period and waive hold.
proc crac_cdc_max_delay {dly src dst} {
  if {[sizeof_collection $src] > 0 && [sizeof_collection $dst] > 0} {
    set_max_delay $dly -ignore_clock_latency -from $src -to $dst
    set_false_path -hold -from $src -to $dst
  }
}

# ------------------------------------------------------------------ Main display_top CDC
# Scanout async FIFO (u_fifo) Gray-coded pointers (include *bin_reg* for merged MSB wgray[AW]==wbin[AW])
crac_cdc_max_delay $cdc_max_dly \
  [get_cells -hier -quiet {*u_fifo/wgray_reg* *u_fifo/wbin_reg*}] \
  [get_cells -hier -quiet {*u_fifo/u_w2r/meta_reg*}]
crac_cdc_max_delay $cdc_max_dly \
  [get_cells -hier -quiet {*u_fifo/rgray_reg* *u_fifo/rbin_reg*}] \
  [get_cells -hier -quiet {*u_fifo/u_r2w/meta_reg*}]

# Control 2-FF sync (core -> pix) and vsync/underrun toggle pulse_syncs (pix -> core)
crac_cdc_max_delay $cdc_max_dly $c_core [get_cells -hier -quiet "*u_ctl_sync/meta_reg*"]
crac_cdc_max_delay $cdc_max_dly $c_pix  [get_cells -hier -quiet "*u_frame_sync/u_sync/meta_reg*"]
crac_cdc_max_delay $cdc_max_dly $c_pix  [get_cells -hier -quiet "*u_ur_sync/u_sync/meta_reg*"]

# Quasi-static palette RAM (written on clk_core, read on clk_pix)
set pal_regs [get_cells -hier -quiet "*u_pal/*reg*"]
if {[sizeof_collection $pal_regs] > 0 && [sizeof_collection $c_pix] > 0} {
  set_false_path -from $pal_regs -to $c_pix
}

# ------------------------------------------------------------------ Overlay CDC (OVERLAY_EN=1, g_ovl)
# Overlay async FIFO (u_ofifo) Gray-coded pointers (include *bin_reg* for merged MSB)
crac_cdc_max_delay $cdc_max_dly \
  [get_cells -hier -quiet {*u_ofifo/wgray_reg* *u_ofifo/wbin_reg*}] \
  [get_cells -hier -quiet {*u_ofifo/u_w2r/meta_reg*}]
crac_cdc_max_delay $cdc_max_dly \
  [get_cells -hier -quiet {*u_ofifo/rgray_reg* *u_ofifo/rbin_reg*}] \
  [get_cells -hier -quiet {*u_ofifo/u_r2w/meta_reg*}]

# Overlay 35-bit quasi-static frame shadow sync2 (core -> pix; updated at vsync >= 34 lines before use)
crac_cdc_max_delay $cdc_max_dly $c_core [get_cells -hier -quiet "*u_ocfg_sync/meta_reg*"]

# Overlay drain level sync2 and miss pulse_sync (pix -> core)
crac_cdc_max_delay $cdc_max_dly $c_pix  [get_cells -hier -quiet "*u_odrain_sync/meta_reg*"]
crac_cdc_max_delay $cdc_max_dly $c_pix  [get_cells -hier -quiet "*u_omiss_sync/u_sync/meta_reg*"]

# ------------------------------------------------------------------ Croc CPU bridge (crac_croc_top / csr_cdc)
# clk_cpu (Croc, CPU_PERIOD, default 20 ns) <-> clk_core 2-phase toggle handshake. Only present when the
# design contains crac_croc_bridge; every rule is guarded so the GPU-only cores stay warning-free.
set cpu_period [expr {[info exists ::env(CPU_PERIOD)] ? $::env(CPU_PERIOD) : 20.0}]
if {[sizeof_collection [get_clocks -quiet clk_cpu]] == 0} {
  if {[sizeof_collection [get_ports -quiet clk_cpu]] > 0} {
    create_clock -name clk_cpu -period $cpu_period [get_ports clk_cpu]
  }
}
set c_cpu [get_clocks -quiet clk_cpu]
if {[sizeof_collection $c_cpu] > 0 && [sizeof_collection $c_core] > 0} {
  set_clock_groups -asynchronous -group $c_cpu -group $c_core
  set cpu_max_dly [expr {$cpu_period < $core_period ? $cpu_period - 1.0 : $core_period - 1.0}]
  # Toggles into their 2-FF synchronizers
  crac_cdc_max_delay $cpu_max_dly [get_cells -hier -quiet "*u_cdc/g_async/req_tog_reg*"] \
    [get_cells -hier -quiet "*u_cdc/g_async/u_req_sync/meta_reg*"]
  crac_cdc_max_delay $cpu_max_dly [get_cells -hier -quiet "*u_cdc/g_async/ack_tog_reg*"] \
    [get_cells -hier -quiet "*u_cdc/g_async/u_ack_sync/meta_reg*"]
  crac_cdc_max_delay $cpu_max_dly $c_core [get_cells -hier -quiet "*u_cdc/g_async/u_irq_sync/meta_reg*"]
  # Payload held stable while a toggle is outstanding: it must settle within the two-flop sync latency,
  # so bound it to one destination period (command clk_cpu -> clk_core, response clk_core -> clk_cpu).
  crac_cdc_max_delay $cpu_max_dly \
    [get_cells -hier -quiet {*u_cdc/g_async/cmd_we_reg* *u_cdc/g_async/cmd_addr_reg* *u_cdc/g_async/cmd_wdata_reg*}] \
    $c_core
  crac_cdc_max_delay $cpu_max_dly [get_cells -hier -quiet "*u_cdc/g_async/rsp_rdata_reg*"] $c_cpu
  # Shared bridge reset (rst_cpu_n & rst_core_n) asserts asynchronously in both domains; each rst_sync
  # releases it on its own clock.
  set rx_syncs [get_cells -hier -quiet {*u_cdc/g_async/u_rx_cpu/s_reg* *u_cdc/g_async/u_rx_core/s_reg* *u_cdc/g_async/u_up_cpu/s_reg*}]
  if {[sizeof_collection $rx_syncs] > 0} {
    set_false_path -to $rx_syncs
  }
  # croc_rst_strap: static pin, synchronized into both domains
  set strap_syncs [get_cells -hier -quiet {*u_strap_cpu/meta_reg* *u_strap_core/meta_reg*}]
  if {[sizeof_collection $strap_syncs] > 0} {
    set_false_path -to $strap_syncs
  }
}
