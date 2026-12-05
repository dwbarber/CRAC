################################################################################
#
# Init setup file
# Created by Genus(TM) Synthesis Solution on 12/05/2026 16:55:14
#
################################################################################
if { ![is_common_ui_mode] } { error "ERROR: This script requires common_ui to be active."}

read_mmmc ../syn/syn_output/db/chip.mmmc.tcl

read_physical -lef {/opt/libraries/tsmc/tsmc18/digital/Back_End/lef/tcb018gbwp7t_270a/lef/tcb018gbwp7t_6lm.lef /opt/libraries/tsmc/tsmc18/digital/Back_End/lef/tpd018nv_280a/mt_2/6lm/lef/tpd018nv_6lm.lef /opt/libraries/tsmc/tsmc18/digital/Back_End/lef/tpd018nv_280a/mt_2/6lm/lef/antenna_6lm.lef /opt/libraries/tsmc/tsmc18/digital/Back_End/lef/tpb018v_190a/cup/6lm/lef/tpb018v_6lm.lef}

read_netlist ../syn/syn_output/db/chip.v

init_design
