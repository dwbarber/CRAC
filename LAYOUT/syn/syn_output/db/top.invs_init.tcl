################################################################################
#
# Init setup file
# Created by Genus(TM) Synthesis Solution on 11/22/2026 17:48:30
#
################################################################################
if { ![is_common_ui_mode] } { error "ERROR: This script requires common_ui to be active."}

read_mmmc ../syn/syn_output/db/top.mmmc.tcl

read_physical -lef {/opt/libraries/tsmc/tsmc18/digital/Back_End/lef/tcb018gbwp7t_270a/lef/tcb018gbwp7t_6lm.lef}

read_netlist ../syn/syn_output/db/top.v

init_design
