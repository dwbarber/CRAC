# Genus Synthesis Script with scan chain insertion
# Copyright (c) 2025 Worcester Polytechnic Institute
# Patrick Schaumont and Dillibabu Shanmugam

set_db design_process_node 180

if {![info exists ::env(TIMINGLIBS)] } {
     puts "Error: missing TIMINGLIBS" 
     exit(0)
}
if {![info exists ::env(LEF)]} {
    puts "Error: missing LEF"
    exit 0
}
if {![info exists ::env(QRC)]} {
    puts "Error: missing QRC"
    exit 0
}
if {![info exists ::env(RTLFLIST)]} {
    puts "Error: missing RTLFLIST"
    exit 0
}

read_libs [getenv TIMINGLIBS]

set lefList [getenv LEF]
read_physical -lef $lefList

set qrc [getenv QRC]
read_qrc $qrc

set rtlflist [getenv RTLFLIST]

set_db init_hdl_search_path ../rtl/
read_hdl -language sv -f $rtlflist

if {![info exists ::env(TOP)] } {
  set top "default"
} else {
    set top [getenv TOP]
}

elaborate $top
check_design -unresolved

set_db [get_db insts IO_*] .dont_touch true

if {![info exists ::env(SDC)] } {
    puts "Error: missing SDC" 
    exit(0)
} 
read_sdc [getenv SDC]

ungroup -flatten -all

set scan_clk_i_port  top_0
set reset_i_port     top_1
set scan_en_i_port   top_2
set scan_mode_i_port top_3
set tdi_i_port       top_5
set tdo_o_port       top_6


set_db dft_scan_style muxed_scan
define_shift_enable -active high ${scan_en_i_port}
define_test_clock ${scan_clk_i_port}
define_test_bus_port -name ${tdo_o_port} -function serial_sdo ${tdo_o_port}
define_test_bus_port -name ${tdi_i_port} -function serial_sdi ${tdi_i_port}
report_scan_setup

check_dft_rules
# fix_dft_violations -async_set -async_reset -async_control ${test_mode_i_port} -test_control ${test_mode_i_port}
check_dft_rules -max_print_violations 100 >reports/dft_violations.txt

syn_generic

set_db syn_map_effort medium
syn_map

report_scan_registers
define_scan_chain \
	-name ${top}_chain \
	-sdi ${tdi_i_port} \
	-sdo ${tdo_o_port} \
	-shift_enable ${scan_en_i_port} \
	-non_shared_output

set_db "design:$top" .dft_min_number_of_scan_chains 1  
connect_scan_chains -auto_create_chains 
report_scan_chains 

set_db syn_opt_effort medium
syn_opt

set MODUS_WORKDIR ../syn/syn_output/dft/Modus

write_dft_atpg_other_vendor_files -stil > ../syn/syn_output/dft/${top}.stil.atpg
write_scandef > ../syn/syn_output/dft/${top}.scanDEF
write_dft_abstract_model > ../syn/syn_output/dft/${top}.scanAbstract

write_dft_atpg \
  -library /opt/cadence/libraries/gsclib045_all_v4.7/gsclib045/verilog/slow_vdd1v0_basicCells.v \
  -delay \
  -compression \
  -directory $MODUS_WORKDIR
write_script -analyze_all_scan_chains > ${top}-writeScript-analyzeAllScanChains

report_timing > reports/${top}_report_timing.rpt
report_power  > reports/${top}_report_power.rpt
report_area   > reports/${top}_report_area.rpt
report_qor    > reports/${top}_report_qor.rpt

set outputnetlist     ../syn/syn_output/${top}_netlist.v
set outputconstraints ../syn/syn_output/${top}_constraints.sdc
set outputdelays      ../syn/syn_output/${top}_delays.sdf
set outputdb	      ../syn/syn_output/db/${top}
write_hdl > $outputnetlist
write_sdc > $outputconstraints
write_sdf -timescale ns -nonegchecks -recrem split -edges check_edge  -setuphold split > $outputdelays
write_design \
    -base_name $outputdb \
    -innovus \
    -db
exit
 
