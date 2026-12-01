# Innovus script for 64-pin 2x2mm chip
# Copyright (C) 2025 Worcester Polytechnic Institute
# Patrick Schaumont and Dillibabu Shanmugam

if {![info exists ::env(TOP)] } {
   puts "Error: missing TOP"
   exit(0)
}
if {![info exists ::env(CHIPIO_PADFRAME)] } {
   puts "Error: missing CHIPIO_PADFRAME"
   exit(0)
}
if {![info exists ::env(QUANTUS_LAYERMAP)] } {
   puts "Error: missing QUANTUS_LAYERMAP"
   exit(0)
}
if {![info exists ::env(STREAMOUT_MAP)] } {
   puts "Error: missing STREAMOUT_MAP"
   exit(0)
}
if {![info exists ::env(SYN_TCL_SETUP)] } {
   puts "Error: missing SYN_TCL_SETUP"
   exit(0)
}

set top [getenv TOP]

set_db init_power_nets     {VDD VDDPST} 
set_db init_ground_nets    {VSS VSSPST}

source [getenv SYN_TCL_SETUP]

set_db design_process_node 180

#------------- FLOORPLAN -----------------

create_floorplan \
	-stdcell_density_size 1 0.6 30 30 30 30 \
	-flip f \
	-floorplan_origin llcorner \
	-core_margins_by io

connect_global_net VSS -type tie_lo
connect_global_net VSS -type pg_pin -pin_base_name VSS -all -auto_tie

connect_global_net VDD -type tie_hi
connect_global_net VDD -type pg_pin -pin_base_name VDD -all -auto_tie

set chip_io_specs [getenv CHIPIO_PADFRAME]
read_io_file $chip_io_specs 

add_rings -around user_defined \
    -type core_rings \
	-follow core \
    -nets {VDD VSS} \
    -center 0 \
    -offset 8 \
    -width 4.75 \
    -spacing 3 \
    -layer {bottom METAL1 top METAL1 right METAL2 left METAL2}

route_special \
	-connect {core_pin}  \
	-nets {VSS VDD} 

check_timing
time_design -pre_place -report_prefix preplace -report_dir reports/STA

add_well_taps -cell_interval 50 -cell TAPCELLBWP7T

#------------- PLACEMENT -----------------

set_db design_bottom_routing_layer 1
set_db design_top_routing_layer 4

check_design -type place -out_file reports/design_placement_check.txt
set_multi_cpu_usage -local_cpu 20
place_opt_design -report_dir reports/STA

set_db add_tieoffs_cells { TIEHBWP7T TIELBWP7T }
set_db add_tieoffs_max_distance 50
add_tieoffs

#------- CLOCK TREE SYNTHESIS -----------

time_design -pre_cts -report_dir reports/STA

set_db cts_inverter_cells {CKND0BWP7T CKND10BWP7T CKND12BWP7T CKND1BWP7T CKND2BWP7T CKND3BWP7T CKND4BWP7T CKND6BWP7T CKND8BWP7T}
set_db cts_buffer_cells {CKBD0BWP7T CKBD10BWP7T CKBD12BWP7T CKBD1BWP7T CKBD2BWP7T CKBD3BWP7T CKBD4BWP7T CKBD6BWP7T CKBD8BWP7T}
set_db cts_update_io_latency false

clock_design

report_clock_trees -summary -out_file reports/report_clock_trees.rpt
report_skew_groups  -summary -out_file reports/report_ccopt_skew_groups.rpt

opt_design -post_cts        -report_dir reports/STA
time_design -post_cts       -report_dir reports/STA

opt_design -post_cts -hold -report_dir reports/STA
time_design -post_cts -hold -report_dir reports/STA

#------- ROUTE -----------

assign_io_pins
route_design

set_db delaycal_enable_si true
set_db timing_analysis_type ocv

opt_design -post_route -setup -hold -report_dir reports/STA

set_db add_fillers_cells {FILL64BWP7T FILL32BWP7T FILL16BWP7T FILL8BWP7T FILL4BWP7T FILL2BWP7T FILL1BWP7T}
add_fillers

check_drc           -out_file reports/check_drc.rpt
check_connectivity  -out_file reports/check_connectivity.rpt

#------ REPORTING ------------------

report_qor -format text -out_file reports/qor.txt
report_area                    >  reports/area.txt
report_gate_count             >> reports/area.txt
report_route -summary          > reports/route.txt
report_power                   > reports/power.txt

#------ RC EXTRACTION AND STREAMOUT -----------


set_db extract_rc_engine post_route
set_db extract_rc_effort_level signoff
set_db extract_rc_coupled true

set quantusLayerMap [getenv QUANTUS_LAYERMAP]
set_db extract_rc_lef_tech_file_map $quantusLayerMap

extract_rc

write_parasitics -rc_corner default_emulate_rc_corner -spef_file out/design_default_rc.spef

write_db out/final_route.db

set streamout_map [getenv STREAMOUT_MAP]

if {![info exists ::env(MERGEGDS)] } {
	write_stream out/${top}.gds
} else {
	set mergegds [getenv MERGEGDS]
	write_stream out/${top}.gds -map_file $streamout_map -merge $mergegds -unit 1000
}

exit
