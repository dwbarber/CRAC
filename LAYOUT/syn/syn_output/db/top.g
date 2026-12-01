######################################################################

# Created by Genus(TM) Synthesis Solution 21.19-s055_1 on Sun Nov 22 17:48:27 EST 2026

# This file contains the Genus script for design:top

######################################################################

set_db -quiet design_mode_process 230.0
set_db -quiet phys_assume_met_fill 0.0
set_db -quiet map_placed_for_route_early_global false
set_db -quiet phys_use_invs_extraction true
set_db -quiet phys_route_time_out 120.0
set_db -quiet db_units 2000
set_db -quiet capacitance_per_unit_length_mmmc {}
set_db -quiet resistance_per_unit_length_mmmc {}
set_db -quiet runtime_by_stage {{PBS_Generic-Start 0 22 0.0 16.0} {to_generic 71 93 70 86} {first_condense 3 96 5 93} {PBS_Generic_Opt-Post 75 97 75.044073 91.044073} {{PBS_Generic-Postgen HBO Optimizations} 0 97 0.0 91.044073} {PBS_TechMap-Start 0 99 0.0 93.044073} {{PBS_TechMap-Premap HBO Optimizations} 0 99 0.0 93.044073} {first_condense 3 102 6 101} {reify 9 111 20 122} {global_incr_map 7 118 7 129} {{PBS_Techmap-Global Mapping} 19 118 20.15680900000001 113.20088200000001} {{PBS_TechMap-Datapath Postmap Operations} 1 120 0.972336999999996 114.173219} {{PBS_TechMap-Postmap HBO Optimizations} 0 120 -0.023412000000007538 114.149807} {{PBS_TechMap-Postmap Clock Gating} 1 121 2.0 116.149807} {{PBS_TechMap-Postmap Cleanup} 1 122 0.9778580000000119 117.12766500000001} {PBS_Techmap-Post_MBCI 1 123 0.0 117.12766500000001} {incr_opt 2 125 2 136} }
set_db -quiet timing_adjust_tns_of_complex_flops false
set_db -quiet hdl_language sv
set_db -quiet tinfo_tstamp_file .rs_dwbarber.tstamp
set_db -quiet metric_enable true
set_db -quiet design_process_node 180
set_db -quiet use_area_from_lef true
set_db -quiet flow_metrics_snapshot_uuid 00244ba2-031e-4732-90cc-ccec6e902920
set_db -quiet syn_generic_effort low
set_db -quiet syn_map_effort low
set_db -quiet syn_opt_effort low
set_db -quiet phys_use_segment_parasitics true
set_db -quiet probabilistic_extraction true
set_db -quiet ple_correlation_factors {1.9000 2.0000}
set_db -quiet maximum_interval_of_vias inf
set_db -quiet layer_aware_buffer true
set_db -quiet ple_mode global
set_db -quiet wireload_selection wireload_selection:default_emulate_libset_max/tcb018gbwp7ttc/WireAreaForZero
set_db -quiet operating_condition:default_emulate_libset_max/tcb018gbwp7ttc/NCCOM .tree_type balanced_tree
set_db -quiet operating_condition:default_emulate_libset_max/tcb018gbwp7ttc/_nominal_ .tree_type balanced_tree
set_db -quiet operating_condition:default_emulate_libset_max/tcb018gbwp7ttc/NCCOM .tree_type balanced_tree
set_db -quiet operating_condition:default_emulate_libset_max/tcb018gbwp7ttc/_nominal_ .tree_type balanced_tree
# BEGIN MSV SECTION
# END MSV SECTION
define_clock -name clk -domain domain_1 -period 5000.0 -divide_period 1 -rise 0 -divide_rise 1 -fall 1 -divide_fall 2 -remove -design design:top port:top/clk_i
set_db -quiet clock:top/clk .slew {250.0 250.0 250.0 250.0}
set_db -quiet clock:top/clk .clock_setup_uncertainty {150.0 150.0}
set_db -quiet clock:top/clk .clock_hold_uncertainty {150.0 150.0}
define_cost_group -design design:top -name clk
external_delay -accumulate -input {0.0 no_value 0.0 no_value} -clock clock:top/clk -name create_clock_delay_domain_1_clk_R_0 port:top/clk_i
set_db -quiet external_delay:top/create_clock_delay_domain_1_clk_R_0 .clock_network_latency_included true
external_delay -accumulate -input {no_value 0.0 no_value 0.0} -clock clock:top/clk -edge_fall -name create_clock_delay_domain_1_clk_F_0 port:top/clk_i
set_db -quiet external_delay:top/create_clock_delay_domain_1_clk_F_0 .clock_network_latency_included true
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13 port:top/rst_ni
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_1_1 {{port:top/user_cordichw_obi_req[req]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_2_1 {{port:top/user_cordichw_obi_req[a][a_optional]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_3_1 {{port:top/user_cordichw_obi_req[a][aid][2]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_4_1 {{port:top/user_cordichw_obi_req[a][aid][1]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_5_1 {{port:top/user_cordichw_obi_req[a][aid][0]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_6_1 {{port:top/user_cordichw_obi_req[a][wdata][31]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_7_1 {{port:top/user_cordichw_obi_req[a][wdata][30]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_8_1 {{port:top/user_cordichw_obi_req[a][wdata][29]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_9_1 {{port:top/user_cordichw_obi_req[a][wdata][28]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_10_1 {{port:top/user_cordichw_obi_req[a][wdata][27]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_11_1 {{port:top/user_cordichw_obi_req[a][wdata][26]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_12_1 {{port:top/user_cordichw_obi_req[a][wdata][25]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_13_1 {{port:top/user_cordichw_obi_req[a][wdata][24]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_14_1 {{port:top/user_cordichw_obi_req[a][wdata][23]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_15_1 {{port:top/user_cordichw_obi_req[a][wdata][22]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_16_1 {{port:top/user_cordichw_obi_req[a][wdata][21]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_17_1 {{port:top/user_cordichw_obi_req[a][wdata][20]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_18_1 {{port:top/user_cordichw_obi_req[a][wdata][19]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_19_1 {{port:top/user_cordichw_obi_req[a][wdata][18]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_20_1 {{port:top/user_cordichw_obi_req[a][wdata][17]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_21_1 {{port:top/user_cordichw_obi_req[a][wdata][16]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_22_1 {{port:top/user_cordichw_obi_req[a][wdata][15]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_23_1 {{port:top/user_cordichw_obi_req[a][wdata][14]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_24_1 {{port:top/user_cordichw_obi_req[a][wdata][13]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_25_1 {{port:top/user_cordichw_obi_req[a][wdata][12]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_26_1 {{port:top/user_cordichw_obi_req[a][wdata][11]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_27_1 {{port:top/user_cordichw_obi_req[a][wdata][10]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_28_1 {{port:top/user_cordichw_obi_req[a][wdata][9]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_29_1 {{port:top/user_cordichw_obi_req[a][wdata][8]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_30_1 {{port:top/user_cordichw_obi_req[a][wdata][7]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_31_1 {{port:top/user_cordichw_obi_req[a][wdata][6]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_32_1 {{port:top/user_cordichw_obi_req[a][wdata][5]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_33_1 {{port:top/user_cordichw_obi_req[a][wdata][4]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_34_1 {{port:top/user_cordichw_obi_req[a][wdata][3]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_35_1 {{port:top/user_cordichw_obi_req[a][wdata][2]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_36_1 {{port:top/user_cordichw_obi_req[a][wdata][1]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_37_1 {{port:top/user_cordichw_obi_req[a][wdata][0]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_38_1 {{port:top/user_cordichw_obi_req[a][be][3]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_39_1 {{port:top/user_cordichw_obi_req[a][be][2]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_40_1 {{port:top/user_cordichw_obi_req[a][be][1]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_41_1 {{port:top/user_cordichw_obi_req[a][be][0]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_42_1 {{port:top/user_cordichw_obi_req[a][we]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_43_1 {{port:top/user_cordichw_obi_req[a][addr][31]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_44_1 {{port:top/user_cordichw_obi_req[a][addr][30]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_45_1 {{port:top/user_cordichw_obi_req[a][addr][29]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_46_1 {{port:top/user_cordichw_obi_req[a][addr][28]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_47_1 {{port:top/user_cordichw_obi_req[a][addr][27]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_48_1 {{port:top/user_cordichw_obi_req[a][addr][26]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_49_1 {{port:top/user_cordichw_obi_req[a][addr][25]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_50_1 {{port:top/user_cordichw_obi_req[a][addr][24]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_51_1 {{port:top/user_cordichw_obi_req[a][addr][23]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_52_1 {{port:top/user_cordichw_obi_req[a][addr][22]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_53_1 {{port:top/user_cordichw_obi_req[a][addr][21]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_54_1 {{port:top/user_cordichw_obi_req[a][addr][20]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_55_1 {{port:top/user_cordichw_obi_req[a][addr][19]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_56_1 {{port:top/user_cordichw_obi_req[a][addr][18]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_57_1 {{port:top/user_cordichw_obi_req[a][addr][17]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_58_1 {{port:top/user_cordichw_obi_req[a][addr][16]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_59_1 {{port:top/user_cordichw_obi_req[a][addr][15]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_60_1 {{port:top/user_cordichw_obi_req[a][addr][14]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_61_1 {{port:top/user_cordichw_obi_req[a][addr][13]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_62_1 {{port:top/user_cordichw_obi_req[a][addr][12]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_63_1 {{port:top/user_cordichw_obi_req[a][addr][11]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_64_1 {{port:top/user_cordichw_obi_req[a][addr][10]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_65_1 {{port:top/user_cordichw_obi_req[a][addr][9]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_66_1 {{port:top/user_cordichw_obi_req[a][addr][8]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_67_1 {{port:top/user_cordichw_obi_req[a][addr][7]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_68_1 {{port:top/user_cordichw_obi_req[a][addr][6]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_69_1 {{port:top/user_cordichw_obi_req[a][addr][5]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_70_1 {{port:top/user_cordichw_obi_req[a][addr][4]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_71_1 {{port:top/user_cordichw_obi_req[a][addr][3]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_72_1 {{port:top/user_cordichw_obi_req[a][addr][2]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_73_1 {{port:top/user_cordichw_obi_req[a][addr][1]}}
external_delay -accumulate -input {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_13_74_1 {{port:top/user_cordichw_obi_req[a][addr][0]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14 {{port:top/user_cordichw_obi_rsp[rvalid]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_74_1 {{port:top/user_cordichw_obi_rsp[gnt]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_75_1 {{port:top/user_cordichw_obi_rsp[r][r_optional]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_76_1 {{port:top/user_cordichw_obi_rsp[r][err]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_77_1 {{port:top/user_cordichw_obi_rsp[r][rid][2]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_78_1 {{port:top/user_cordichw_obi_rsp[r][rid][1]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_79_1 {{port:top/user_cordichw_obi_rsp[r][rid][0]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_80_1 {{port:top/user_cordichw_obi_rsp[r][rdata][31]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_81_1 {{port:top/user_cordichw_obi_rsp[r][rdata][30]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_82_1 {{port:top/user_cordichw_obi_rsp[r][rdata][29]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_83_1 {{port:top/user_cordichw_obi_rsp[r][rdata][28]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_84_1 {{port:top/user_cordichw_obi_rsp[r][rdata][27]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_85_1 {{port:top/user_cordichw_obi_rsp[r][rdata][26]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_86_1 {{port:top/user_cordichw_obi_rsp[r][rdata][25]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_87_1 {{port:top/user_cordichw_obi_rsp[r][rdata][24]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_88_1 {{port:top/user_cordichw_obi_rsp[r][rdata][23]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_89_1 {{port:top/user_cordichw_obi_rsp[r][rdata][22]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_90_1 {{port:top/user_cordichw_obi_rsp[r][rdata][21]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_91_1 {{port:top/user_cordichw_obi_rsp[r][rdata][20]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_92_1 {{port:top/user_cordichw_obi_rsp[r][rdata][19]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_93_1 {{port:top/user_cordichw_obi_rsp[r][rdata][18]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_94_1 {{port:top/user_cordichw_obi_rsp[r][rdata][17]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_95_1 {{port:top/user_cordichw_obi_rsp[r][rdata][16]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_96_1 {{port:top/user_cordichw_obi_rsp[r][rdata][15]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_97_1 {{port:top/user_cordichw_obi_rsp[r][rdata][14]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_98_1 {{port:top/user_cordichw_obi_rsp[r][rdata][13]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_99_1 {{port:top/user_cordichw_obi_rsp[r][rdata][12]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_100_1 {{port:top/user_cordichw_obi_rsp[r][rdata][11]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_101_1 {{port:top/user_cordichw_obi_rsp[r][rdata][10]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_102_1 {{port:top/user_cordichw_obi_rsp[r][rdata][9]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_103_1 {{port:top/user_cordichw_obi_rsp[r][rdata][8]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_104_1 {{port:top/user_cordichw_obi_rsp[r][rdata][7]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_105_1 {{port:top/user_cordichw_obi_rsp[r][rdata][6]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_106_1 {{port:top/user_cordichw_obi_rsp[r][rdata][5]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_107_1 {{port:top/user_cordichw_obi_rsp[r][rdata][4]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_108_1 {{port:top/user_cordichw_obi_rsp[r][rdata][3]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_109_1 {{port:top/user_cordichw_obi_rsp[r][rdata][2]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_110_1 {{port:top/user_cordichw_obi_rsp[r][rdata][1]}}
external_delay -accumulate -output {1000.0 1000.0 1000.0 1000.0} -clock clock:top/clk -name constraints_clk.sdc_line_14_111_1 {{port:top/user_cordichw_obi_rsp[r][rdata][0]}}
path_group -paths [specify_paths -lenient -to clock:top/clk]  -name clk -group cost_group:top/clk -user_priority -1047552
# BEGIN DFT SECTION
set_db -quiet dft_scan_style muxed_scan
set_db -quiet dft_scanbit_waveform_analysis false
# END DFT SECTION
set_db -quiet design:top .seq_reason_deleted_internal {{i_cordichw/valid_q_reg {{merged with i_cordichw/req_q_reg}} i_cordichw/valid_q i_cordichw/req_q}}
set_db -quiet design:top .qos_by_stage {{to_generic {wns -11111111} {tns -111111111} {vep -111111111} {area 72029} {cell_count 4113} {utilization  0.00} {runtime 71 93 70 86} }{first_condense {wns -11111111} {tns -111111111} {vep -111111111} {area 78117} {cell_count 4520} {utilization  0.00} {runtime 3 96 5 93} }{first_condense {wns -11111111} {tns -111111111} {vep -111111111} {area 77211} {cell_count 4446} {utilization  0.00} {runtime 3 102 6 101} }{reify {wns 86} {tns 0} {vep 0} {area 79097} {cell_count 3743} {utilization  0.00} {runtime 9 111 20 122} }{global_incr_map {wns 122} {tns 0} {vep 0} {area 61292} {cell_count 3366} {utilization  0.00} {runtime 7 118 7 129} }{incr_opt {wns 214748365} {tns 0} {vep 0} {area 60324} {cell_count 3305} {utilization  0.00} {runtime 2 125 2 136} }}
set_db -quiet design:top .seq_mbci_coverage 0.0
set_db -quiet design:top .hdl_user_name top
set_db -quiet design:top .hdl_filelist {{default {-sv -f} {SYNTHESIS} {flist.txt} {} {}}}
set_db -quiet design:top .verification_directory fv/top
set_db -quiet design:top .seq_reason_deleted {{i_cordichw/valid_q_reg {{merged with i_cordichw/req_q_reg}}}}
set_db -quiet design:top .lp_clock_gating_max_flops inf
set_db -quiet design:top .arch_filename ../rtl/top.sv
set_db -quiet design:top .entity_filename ../rtl/top.sv
set_db -quiet port:top/clk_i .original_name clk_i
set_db -quiet port:top/rst_ni .original_name rst_ni
set_db -quiet {port:top/user_cordichw_obi_req[req]} .original_name user_cordichw_obi_req.req
set_db -quiet {port:top/user_cordichw_obi_req[a][a_optional]} .original_name user_cordichw_obi_req.a.a_optional
set_db -quiet {port:top/user_cordichw_obi_req[a][aid][2]} .original_name {user_cordichw_obi_req.a.aid[2]}
set_db -quiet {port:top/user_cordichw_obi_req[a][aid][1]} .original_name {user_cordichw_obi_req.a.aid[1]}
set_db -quiet {port:top/user_cordichw_obi_req[a][aid][0]} .original_name {user_cordichw_obi_req.a.aid[0]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][31]} .original_name {user_cordichw_obi_req.a.wdata[31]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][30]} .original_name {user_cordichw_obi_req.a.wdata[30]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][29]} .original_name {user_cordichw_obi_req.a.wdata[29]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][28]} .original_name {user_cordichw_obi_req.a.wdata[28]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][27]} .original_name {user_cordichw_obi_req.a.wdata[27]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][26]} .original_name {user_cordichw_obi_req.a.wdata[26]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][25]} .original_name {user_cordichw_obi_req.a.wdata[25]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][24]} .original_name {user_cordichw_obi_req.a.wdata[24]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][23]} .original_name {user_cordichw_obi_req.a.wdata[23]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][22]} .original_name {user_cordichw_obi_req.a.wdata[22]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][21]} .original_name {user_cordichw_obi_req.a.wdata[21]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][20]} .original_name {user_cordichw_obi_req.a.wdata[20]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][19]} .original_name {user_cordichw_obi_req.a.wdata[19]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][18]} .original_name {user_cordichw_obi_req.a.wdata[18]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][17]} .original_name {user_cordichw_obi_req.a.wdata[17]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][16]} .original_name {user_cordichw_obi_req.a.wdata[16]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][15]} .original_name {user_cordichw_obi_req.a.wdata[15]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][14]} .original_name {user_cordichw_obi_req.a.wdata[14]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][13]} .original_name {user_cordichw_obi_req.a.wdata[13]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][12]} .original_name {user_cordichw_obi_req.a.wdata[12]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][11]} .original_name {user_cordichw_obi_req.a.wdata[11]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][10]} .original_name {user_cordichw_obi_req.a.wdata[10]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][9]} .original_name {user_cordichw_obi_req.a.wdata[9]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][8]} .original_name {user_cordichw_obi_req.a.wdata[8]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][7]} .original_name {user_cordichw_obi_req.a.wdata[7]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][6]} .original_name {user_cordichw_obi_req.a.wdata[6]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][5]} .original_name {user_cordichw_obi_req.a.wdata[5]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][4]} .original_name {user_cordichw_obi_req.a.wdata[4]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][3]} .original_name {user_cordichw_obi_req.a.wdata[3]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][2]} .original_name {user_cordichw_obi_req.a.wdata[2]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][1]} .original_name {user_cordichw_obi_req.a.wdata[1]}
set_db -quiet {port:top/user_cordichw_obi_req[a][wdata][0]} .original_name {user_cordichw_obi_req.a.wdata[0]}
set_db -quiet {port:top/user_cordichw_obi_req[a][be][3]} .original_name {user_cordichw_obi_req.a.be[3]}
set_db -quiet {port:top/user_cordichw_obi_req[a][be][2]} .original_name {user_cordichw_obi_req.a.be[2]}
set_db -quiet {port:top/user_cordichw_obi_req[a][be][1]} .original_name {user_cordichw_obi_req.a.be[1]}
set_db -quiet {port:top/user_cordichw_obi_req[a][be][0]} .original_name {user_cordichw_obi_req.a.be[0]}
set_db -quiet {port:top/user_cordichw_obi_req[a][we]} .original_name user_cordichw_obi_req.a.we
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][31]} .original_name {user_cordichw_obi_req.a.addr[31]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][30]} .original_name {user_cordichw_obi_req.a.addr[30]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][29]} .original_name {user_cordichw_obi_req.a.addr[29]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][28]} .original_name {user_cordichw_obi_req.a.addr[28]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][27]} .original_name {user_cordichw_obi_req.a.addr[27]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][26]} .original_name {user_cordichw_obi_req.a.addr[26]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][25]} .original_name {user_cordichw_obi_req.a.addr[25]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][24]} .original_name {user_cordichw_obi_req.a.addr[24]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][23]} .original_name {user_cordichw_obi_req.a.addr[23]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][22]} .original_name {user_cordichw_obi_req.a.addr[22]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][21]} .original_name {user_cordichw_obi_req.a.addr[21]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][20]} .original_name {user_cordichw_obi_req.a.addr[20]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][19]} .original_name {user_cordichw_obi_req.a.addr[19]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][18]} .original_name {user_cordichw_obi_req.a.addr[18]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][17]} .original_name {user_cordichw_obi_req.a.addr[17]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][16]} .original_name {user_cordichw_obi_req.a.addr[16]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][15]} .original_name {user_cordichw_obi_req.a.addr[15]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][14]} .original_name {user_cordichw_obi_req.a.addr[14]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][13]} .original_name {user_cordichw_obi_req.a.addr[13]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][12]} .original_name {user_cordichw_obi_req.a.addr[12]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][11]} .original_name {user_cordichw_obi_req.a.addr[11]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][10]} .original_name {user_cordichw_obi_req.a.addr[10]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][9]} .original_name {user_cordichw_obi_req.a.addr[9]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][8]} .original_name {user_cordichw_obi_req.a.addr[8]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][7]} .original_name {user_cordichw_obi_req.a.addr[7]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][6]} .original_name {user_cordichw_obi_req.a.addr[6]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][5]} .original_name {user_cordichw_obi_req.a.addr[5]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][4]} .original_name {user_cordichw_obi_req.a.addr[4]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][3]} .original_name {user_cordichw_obi_req.a.addr[3]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][2]} .original_name {user_cordichw_obi_req.a.addr[2]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][1]} .original_name {user_cordichw_obi_req.a.addr[1]}
set_db -quiet {port:top/user_cordichw_obi_req[a][addr][0]} .original_name {user_cordichw_obi_req.a.addr[0]}
set_db -quiet {port:top/user_cordichw_obi_rsp[rvalid]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[rvalid]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[rvalid]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[rvalid]} .original_name user_cordichw_obi_rsp.rvalid
set_db -quiet {port:top/user_cordichw_obi_rsp[rvalid]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[gnt]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[gnt]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[gnt]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[gnt]} .original_name user_cordichw_obi_rsp.gnt
set_db -quiet {port:top/user_cordichw_obi_rsp[gnt]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][r_optional]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][r_optional]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][r_optional]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][r_optional]} .original_name user_cordichw_obi_rsp.r.r_optional
set_db -quiet {port:top/user_cordichw_obi_rsp[r][r_optional]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][err]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][err]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][err]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][err]} .original_name user_cordichw_obi_rsp.r.err
set_db -quiet {port:top/user_cordichw_obi_rsp[r][err]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][2]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][2]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][2]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][2]} .original_name {user_cordichw_obi_rsp.r.rid[2]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][2]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][1]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][1]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][1]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][1]} .original_name {user_cordichw_obi_rsp.r.rid[1]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][1]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][0]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][0]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][0]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][0]} .original_name {user_cordichw_obi_rsp.r.rid[0]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rid][0]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][31]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][31]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][31]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][31]} .original_name {user_cordichw_obi_rsp.r.rdata[31]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][31]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][30]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][30]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][30]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][30]} .original_name {user_cordichw_obi_rsp.r.rdata[30]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][30]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][29]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][29]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][29]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][29]} .original_name {user_cordichw_obi_rsp.r.rdata[29]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][29]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][28]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][28]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][28]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][28]} .original_name {user_cordichw_obi_rsp.r.rdata[28]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][28]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][27]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][27]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][27]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][27]} .original_name {user_cordichw_obi_rsp.r.rdata[27]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][27]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][26]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][26]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][26]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][26]} .original_name {user_cordichw_obi_rsp.r.rdata[26]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][26]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][25]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][25]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][25]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][25]} .original_name {user_cordichw_obi_rsp.r.rdata[25]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][25]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][24]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][24]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][24]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][24]} .original_name {user_cordichw_obi_rsp.r.rdata[24]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][24]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][23]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][23]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][23]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][23]} .original_name {user_cordichw_obi_rsp.r.rdata[23]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][23]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][22]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][22]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][22]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][22]} .original_name {user_cordichw_obi_rsp.r.rdata[22]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][22]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][21]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][21]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][21]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][21]} .original_name {user_cordichw_obi_rsp.r.rdata[21]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][21]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][20]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][20]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][20]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][20]} .original_name {user_cordichw_obi_rsp.r.rdata[20]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][20]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][19]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][19]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][19]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][19]} .original_name {user_cordichw_obi_rsp.r.rdata[19]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][19]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][18]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][18]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][18]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][18]} .original_name {user_cordichw_obi_rsp.r.rdata[18]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][18]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][17]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][17]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][17]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][17]} .original_name {user_cordichw_obi_rsp.r.rdata[17]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][17]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][16]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][16]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][16]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][16]} .original_name {user_cordichw_obi_rsp.r.rdata[16]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][16]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][15]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][15]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][15]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][15]} .original_name {user_cordichw_obi_rsp.r.rdata[15]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][15]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][14]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][14]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][14]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][14]} .original_name {user_cordichw_obi_rsp.r.rdata[14]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][14]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][13]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][13]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][13]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][13]} .original_name {user_cordichw_obi_rsp.r.rdata[13]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][13]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][12]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][12]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][12]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][12]} .original_name {user_cordichw_obi_rsp.r.rdata[12]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][12]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][11]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][11]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][11]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][11]} .original_name {user_cordichw_obi_rsp.r.rdata[11]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][11]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][10]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][10]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][10]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][10]} .original_name {user_cordichw_obi_rsp.r.rdata[10]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][10]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][9]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][9]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][9]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][9]} .original_name {user_cordichw_obi_rsp.r.rdata[9]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][9]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][8]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][8]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][8]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][8]} .original_name {user_cordichw_obi_rsp.r.rdata[8]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][8]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][7]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][7]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][7]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][7]} .original_name {user_cordichw_obi_rsp.r.rdata[7]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][7]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][6]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][6]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][6]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][6]} .original_name {user_cordichw_obi_rsp.r.rdata[6]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][6]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][5]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][5]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][5]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][5]} .original_name {user_cordichw_obi_rsp.r.rdata[5]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][5]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][4]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][4]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][4]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][4]} .original_name {user_cordichw_obi_rsp.r.rdata[4]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][4]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][3]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][3]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][3]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][3]} .original_name {user_cordichw_obi_rsp.r.rdata[3]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][3]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][2]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][2]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][2]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][2]} .original_name {user_cordichw_obi_rsp.r.rdata[2]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][2]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][1]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][1]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][1]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][1]} .original_name {user_cordichw_obi_rsp.r.rdata[1]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][1]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][0]} .external_pin_cap_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][0]} .external_capacitance_max {1000.0 1000.0}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][0]} .external_capacitance_min 1000.0
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][0]} .original_name {user_cordichw_obi_rsp.r.rdata[0]}
set_db -quiet {port:top/user_cordichw_obi_rsp[r][rdata][0]} .external_pin_cap {1000.0 1000.0}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[0]} .original_name {{i_cordichw/angle_q[0]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[0]} .single_bit_orig_name {i_cordichw/angle_q[0]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[0]/Q} .original_name {i_cordichw/angle_q[0]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[1]} .original_name {{i_cordichw/angle_q[1]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[1]} .single_bit_orig_name {i_cordichw/angle_q[1]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[1]/Q} .original_name {i_cordichw/angle_q[1]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[2]} .original_name {{i_cordichw/angle_q[2]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[2]} .single_bit_orig_name {i_cordichw/angle_q[2]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[2]/Q} .original_name {i_cordichw/angle_q[2]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[3]} .original_name {{i_cordichw/angle_q[3]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[3]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[3]} .single_bit_orig_name {i_cordichw/angle_q[3]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[3]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[3]/Q} .original_name {i_cordichw/angle_q[3]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[4]} .original_name {{i_cordichw/angle_q[4]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[4]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[4]} .single_bit_orig_name {i_cordichw/angle_q[4]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[4]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[4]/Q} .original_name {i_cordichw/angle_q[4]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[5]} .original_name {{i_cordichw/angle_q[5]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[5]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[5]} .single_bit_orig_name {i_cordichw/angle_q[5]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[5]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[5]/Q} .original_name {i_cordichw/angle_q[5]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[6]} .original_name {{i_cordichw/angle_q[6]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[6]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[6]} .single_bit_orig_name {i_cordichw/angle_q[6]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[6]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[6]/Q} .original_name {i_cordichw/angle_q[6]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[7]} .original_name {{i_cordichw/angle_q[7]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[7]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[7]} .single_bit_orig_name {i_cordichw/angle_q[7]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[7]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[7]/Q} .original_name {i_cordichw/angle_q[7]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[8]} .original_name {{i_cordichw/angle_q[8]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[8]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[8]} .single_bit_orig_name {i_cordichw/angle_q[8]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[8]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[8]/Q} .original_name {i_cordichw/angle_q[8]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[9]} .original_name {{i_cordichw/angle_q[9]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[9]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[9]} .single_bit_orig_name {i_cordichw/angle_q[9]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[9]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[9]/Q} .original_name {i_cordichw/angle_q[9]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[10]} .original_name {{i_cordichw/angle_q[10]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[10]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[10]} .single_bit_orig_name {i_cordichw/angle_q[10]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[10]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[10]/Q} .original_name {i_cordichw/angle_q[10]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[11]} .original_name {{i_cordichw/angle_q[11]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[11]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[11]} .single_bit_orig_name {i_cordichw/angle_q[11]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[11]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[11]/Q} .original_name {i_cordichw/angle_q[11]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[12]} .original_name {{i_cordichw/angle_q[12]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[12]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[12]} .single_bit_orig_name {i_cordichw/angle_q[12]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[12]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[12]/Q} .original_name {i_cordichw/angle_q[12]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[13]} .original_name {{i_cordichw/angle_q[13]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[13]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[13]} .single_bit_orig_name {i_cordichw/angle_q[13]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[13]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[13]/Q} .original_name {i_cordichw/angle_q[13]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[14]} .original_name {{i_cordichw/angle_q[14]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[14]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[14]} .single_bit_orig_name {i_cordichw/angle_q[14]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[14]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[14]/Q} .original_name {i_cordichw/angle_q[14]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[15]} .original_name {{i_cordichw/angle_q[15]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[15]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[15]} .single_bit_orig_name {i_cordichw/angle_q[15]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[15]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[15]/Q} .original_name {i_cordichw/angle_q[15]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[16]} .original_name {{i_cordichw/angle_q[16]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[16]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[16]} .single_bit_orig_name {i_cordichw/angle_q[16]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[16]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[16]/Q} .original_name {i_cordichw/angle_q[16]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[17]} .original_name {{i_cordichw/angle_q[17]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[17]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[17]} .single_bit_orig_name {i_cordichw/angle_q[17]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[17]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[17]/Q} .original_name {i_cordichw/angle_q[17]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[18]} .original_name {{i_cordichw/angle_q[18]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[18]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[18]} .single_bit_orig_name {i_cordichw/angle_q[18]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[18]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[18]/Q} .original_name {i_cordichw/angle_q[18]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[19]} .original_name {{i_cordichw/angle_q[19]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[19]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[19]} .single_bit_orig_name {i_cordichw/angle_q[19]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[19]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[19]/Q} .original_name {i_cordichw/angle_q[19]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[20]} .original_name {{i_cordichw/angle_q[20]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[20]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[20]} .single_bit_orig_name {i_cordichw/angle_q[20]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[20]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[20]/Q} .original_name {i_cordichw/angle_q[20]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[21]} .original_name {{i_cordichw/angle_q[21]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[21]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[21]} .single_bit_orig_name {i_cordichw/angle_q[21]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[21]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[21]/Q} .original_name {i_cordichw/angle_q[21]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[22]} .original_name {{i_cordichw/angle_q[22]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[22]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[22]} .single_bit_orig_name {i_cordichw/angle_q[22]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[22]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[22]/Q} .original_name {i_cordichw/angle_q[22]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[23]} .original_name {{i_cordichw/angle_q[23]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[23]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[23]} .single_bit_orig_name {i_cordichw/angle_q[23]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[23]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[23]/Q} .original_name {i_cordichw/angle_q[23]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[24]} .original_name {{i_cordichw/angle_q[24]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[24]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[24]} .single_bit_orig_name {i_cordichw/angle_q[24]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[24]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[24]/Q} .original_name {i_cordichw/angle_q[24]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[25]} .original_name {{i_cordichw/angle_q[25]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[25]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[25]} .single_bit_orig_name {i_cordichw/angle_q[25]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[25]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[25]/Q} .original_name {i_cordichw/angle_q[25]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[26]} .original_name {{i_cordichw/angle_q[26]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[26]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[26]} .single_bit_orig_name {i_cordichw/angle_q[26]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[26]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[26]/Q} .original_name {i_cordichw/angle_q[26]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[27]} .original_name {{i_cordichw/angle_q[27]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[27]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[27]} .single_bit_orig_name {i_cordichw/angle_q[27]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[27]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[27]/Q} .original_name {i_cordichw/angle_q[27]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[28]} .original_name {{i_cordichw/angle_q[28]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[28]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[28]} .single_bit_orig_name {i_cordichw/angle_q[28]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[28]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[28]/Q} .original_name {i_cordichw/angle_q[28]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[29]} .original_name {{i_cordichw/angle_q[29]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[29]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[29]} .single_bit_orig_name {i_cordichw/angle_q[29]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[29]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[29]/Q} .original_name {i_cordichw/angle_q[29]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[30]} .original_name {{i_cordichw/angle_q[30]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[30]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[30]} .single_bit_orig_name {i_cordichw/angle_q[30]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[30]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[30]/Q} .original_name {i_cordichw/angle_q[30]/q}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[31]} .original_name {{i_cordichw/angle_q[31]}}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[31]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_angle_q_reg[31]} .single_bit_orig_name {i_cordichw/angle_q[31]}
set_db -quiet {inst:top/i_cordichw_angle_q_reg[31]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_angle_q_reg[31]/Q} .original_name {i_cordichw/angle_q[31]/q}
set_db -quiet inst:top/i_cordichw_busy_q_reg .original_name i_cordichw/busy_q
set_db -quiet inst:top/i_cordichw_busy_q_reg .orig_hdl_instantiated false
set_db -quiet inst:top/i_cordichw_busy_q_reg .single_bit_orig_name i_cordichw/busy_q
set_db -quiet inst:top/i_cordichw_busy_q_reg .gint_phase_inversion false
set_db -quiet pin:top/i_cordichw_busy_q_reg/Q .original_name i_cordichw/busy_q/q
set_db -quiet inst:top/i_cordichw_done_q_reg .original_name i_cordichw/done_q
set_db -quiet inst:top/i_cordichw_done_q_reg .orig_hdl_instantiated false
set_db -quiet inst:top/i_cordichw_done_q_reg .single_bit_orig_name i_cordichw/done_q
set_db -quiet inst:top/i_cordichw_done_q_reg .gint_phase_inversion false
set_db -quiet pin:top/i_cordichw_done_q_reg/Q .original_name i_cordichw/done_q/q
set_db -quiet {inst:top/i_cordichw_id_q_reg[0]} .original_name {{i_cordichw/id_q[0]}}
set_db -quiet {inst:top/i_cordichw_id_q_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_id_q_reg[0]} .single_bit_orig_name {i_cordichw/id_q[0]}
set_db -quiet {inst:top/i_cordichw_id_q_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_id_q_reg[0]/Q} .original_name {i_cordichw/id_q[0]/q}
set_db -quiet {inst:top/i_cordichw_id_q_reg[1]} .original_name {{i_cordichw/id_q[1]}}
set_db -quiet {inst:top/i_cordichw_id_q_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_id_q_reg[1]} .single_bit_orig_name {i_cordichw/id_q[1]}
set_db -quiet {inst:top/i_cordichw_id_q_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_id_q_reg[1]/Q} .original_name {i_cordichw/id_q[1]/q}
set_db -quiet {inst:top/i_cordichw_id_q_reg[2]} .original_name {{i_cordichw/id_q[2]}}
set_db -quiet {inst:top/i_cordichw_id_q_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_id_q_reg[2]} .single_bit_orig_name {i_cordichw/id_q[2]}
set_db -quiet {inst:top/i_cordichw_id_q_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_id_q_reg[2]/Q} .original_name {i_cordichw/id_q[2]/q}
set_db -quiet inst:top/i_cordichw_req_q_reg .original_name i_cordichw/req_q
set_db -quiet inst:top/i_cordichw_req_q_reg .orig_hdl_instantiated false
set_db -quiet inst:top/i_cordichw_req_q_reg .single_bit_orig_name i_cordichw/req_q
set_db -quiet inst:top/i_cordichw_req_q_reg .gint_phase_inversion false
set_db -quiet pin:top/i_cordichw_req_q_reg/Q .original_name i_cordichw/req_q/q
set_db -quiet {inst:top/i_cordichw_sine_q_reg[0]} .original_name {{i_cordichw/sine_q[0]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[0]} .single_bit_orig_name {i_cordichw/sine_q[0]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[0]/Q} .original_name {i_cordichw/sine_q[0]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[1]} .original_name {{i_cordichw/sine_q[1]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[1]} .single_bit_orig_name {i_cordichw/sine_q[1]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[1]/Q} .original_name {i_cordichw/sine_q[1]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[2]} .original_name {{i_cordichw/sine_q[2]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[2]} .single_bit_orig_name {i_cordichw/sine_q[2]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[2]/Q} .original_name {i_cordichw/sine_q[2]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[3]} .original_name {{i_cordichw/sine_q[3]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[3]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[3]} .single_bit_orig_name {i_cordichw/sine_q[3]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[3]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[3]/Q} .original_name {i_cordichw/sine_q[3]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[4]} .original_name {{i_cordichw/sine_q[4]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[4]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[4]} .single_bit_orig_name {i_cordichw/sine_q[4]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[4]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[4]/Q} .original_name {i_cordichw/sine_q[4]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[5]} .original_name {{i_cordichw/sine_q[5]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[5]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[5]} .single_bit_orig_name {i_cordichw/sine_q[5]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[5]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[5]/Q} .original_name {i_cordichw/sine_q[5]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[6]} .original_name {{i_cordichw/sine_q[6]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[6]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[6]} .single_bit_orig_name {i_cordichw/sine_q[6]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[6]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[6]/Q} .original_name {i_cordichw/sine_q[6]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[7]} .original_name {{i_cordichw/sine_q[7]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[7]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[7]} .single_bit_orig_name {i_cordichw/sine_q[7]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[7]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[7]/Q} .original_name {i_cordichw/sine_q[7]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[8]} .original_name {{i_cordichw/sine_q[8]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[8]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[8]} .single_bit_orig_name {i_cordichw/sine_q[8]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[8]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[8]/Q} .original_name {i_cordichw/sine_q[8]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[9]} .original_name {{i_cordichw/sine_q[9]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[9]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[9]} .single_bit_orig_name {i_cordichw/sine_q[9]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[9]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[9]/Q} .original_name {i_cordichw/sine_q[9]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[10]} .original_name {{i_cordichw/sine_q[10]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[10]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[10]} .single_bit_orig_name {i_cordichw/sine_q[10]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[10]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[10]/Q} .original_name {i_cordichw/sine_q[10]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[11]} .original_name {{i_cordichw/sine_q[11]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[11]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[11]} .single_bit_orig_name {i_cordichw/sine_q[11]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[11]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[11]/Q} .original_name {i_cordichw/sine_q[11]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[12]} .original_name {{i_cordichw/sine_q[12]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[12]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[12]} .single_bit_orig_name {i_cordichw/sine_q[12]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[12]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[12]/Q} .original_name {i_cordichw/sine_q[12]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[13]} .original_name {{i_cordichw/sine_q[13]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[13]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[13]} .single_bit_orig_name {i_cordichw/sine_q[13]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[13]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[13]/Q} .original_name {i_cordichw/sine_q[13]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[14]} .original_name {{i_cordichw/sine_q[14]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[14]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[14]} .single_bit_orig_name {i_cordichw/sine_q[14]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[14]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[14]/Q} .original_name {i_cordichw/sine_q[14]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[15]} .original_name {{i_cordichw/sine_q[15]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[15]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[15]} .single_bit_orig_name {i_cordichw/sine_q[15]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[15]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[15]/Q} .original_name {i_cordichw/sine_q[15]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[16]} .original_name {{i_cordichw/sine_q[16]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[16]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[16]} .single_bit_orig_name {i_cordichw/sine_q[16]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[16]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[16]/Q} .original_name {i_cordichw/sine_q[16]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[17]} .original_name {{i_cordichw/sine_q[17]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[17]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[17]} .single_bit_orig_name {i_cordichw/sine_q[17]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[17]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[17]/Q} .original_name {i_cordichw/sine_q[17]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[18]} .original_name {{i_cordichw/sine_q[18]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[18]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[18]} .single_bit_orig_name {i_cordichw/sine_q[18]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[18]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[18]/Q} .original_name {i_cordichw/sine_q[18]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[19]} .original_name {{i_cordichw/sine_q[19]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[19]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[19]} .single_bit_orig_name {i_cordichw/sine_q[19]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[19]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[19]/Q} .original_name {i_cordichw/sine_q[19]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[20]} .original_name {{i_cordichw/sine_q[20]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[20]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[20]} .single_bit_orig_name {i_cordichw/sine_q[20]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[20]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[20]/Q} .original_name {i_cordichw/sine_q[20]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[21]} .original_name {{i_cordichw/sine_q[21]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[21]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[21]} .single_bit_orig_name {i_cordichw/sine_q[21]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[21]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[21]/Q} .original_name {i_cordichw/sine_q[21]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[22]} .original_name {{i_cordichw/sine_q[22]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[22]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[22]} .single_bit_orig_name {i_cordichw/sine_q[22]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[22]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[22]/Q} .original_name {i_cordichw/sine_q[22]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[23]} .original_name {{i_cordichw/sine_q[23]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[23]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[23]} .single_bit_orig_name {i_cordichw/sine_q[23]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[23]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[23]/Q} .original_name {i_cordichw/sine_q[23]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[24]} .original_name {{i_cordichw/sine_q[24]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[24]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[24]} .single_bit_orig_name {i_cordichw/sine_q[24]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[24]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[24]/Q} .original_name {i_cordichw/sine_q[24]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[25]} .original_name {{i_cordichw/sine_q[25]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[25]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[25]} .single_bit_orig_name {i_cordichw/sine_q[25]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[25]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[25]/Q} .original_name {i_cordichw/sine_q[25]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[26]} .original_name {{i_cordichw/sine_q[26]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[26]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[26]} .single_bit_orig_name {i_cordichw/sine_q[26]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[26]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[26]/Q} .original_name {i_cordichw/sine_q[26]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[27]} .original_name {{i_cordichw/sine_q[27]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[27]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[27]} .single_bit_orig_name {i_cordichw/sine_q[27]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[27]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[27]/Q} .original_name {i_cordichw/sine_q[27]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[28]} .original_name {{i_cordichw/sine_q[28]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[28]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[28]} .single_bit_orig_name {i_cordichw/sine_q[28]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[28]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[28]/Q} .original_name {i_cordichw/sine_q[28]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[29]} .original_name {{i_cordichw/sine_q[29]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[29]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[29]} .single_bit_orig_name {i_cordichw/sine_q[29]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[29]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[29]/Q} .original_name {i_cordichw/sine_q[29]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[30]} .original_name {{i_cordichw/sine_q[30]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[30]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[30]} .single_bit_orig_name {i_cordichw/sine_q[30]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[30]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[30]/Q} .original_name {i_cordichw/sine_q[30]/q}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[31]} .original_name {{i_cordichw/sine_q[31]}}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[31]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_sine_q_reg[31]} .single_bit_orig_name {i_cordichw/sine_q[31]}
set_db -quiet {inst:top/i_cordichw_sine_q_reg[31]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_sine_q_reg[31]/Q} .original_name {i_cordichw/sine_q[31]/q}
set_db -quiet inst:top/i_cordichw_start_q_reg .original_name i_cordichw/start_q
set_db -quiet inst:top/i_cordichw_start_q_reg .orig_hdl_instantiated false
set_db -quiet inst:top/i_cordichw_start_q_reg .single_bit_orig_name i_cordichw/start_q
set_db -quiet inst:top/i_cordichw_start_q_reg .gint_phase_inversion false
set_db -quiet pin:top/i_cordichw_start_q_reg/Q .original_name i_cordichw/start_q/q
set_db -quiet inst:top/i_cordichw_w_err_q_reg .original_name i_cordichw/w_err_q
set_db -quiet inst:top/i_cordichw_w_err_q_reg .orig_hdl_instantiated false
set_db -quiet inst:top/i_cordichw_w_err_q_reg .single_bit_orig_name i_cordichw/w_err_q
set_db -quiet inst:top/i_cordichw_w_err_q_reg .gint_phase_inversion false
set_db -quiet pin:top/i_cordichw_w_err_q_reg/Q .original_name i_cordichw/w_err_q/q
set_db -quiet inst:top/i_cordichw_we_q_reg .original_name i_cordichw/we_q
set_db -quiet inst:top/i_cordichw_we_q_reg .orig_hdl_instantiated false
set_db -quiet inst:top/i_cordichw_we_q_reg .single_bit_orig_name i_cordichw/we_q
set_db -quiet inst:top/i_cordichw_we_q_reg .gint_phase_inversion false
set_db -quiet pin:top/i_cordichw_we_q_reg/Q .original_name i_cordichw/we_q/q
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[0]} .original_name {{i_cordichw/word_addr_q[0]}}
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[0]} .single_bit_orig_name {i_cordichw/word_addr_q[0]}
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_word_addr_q_reg[0]/Q} .original_name {i_cordichw/word_addr_q[0]/q}
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[1]} .original_name {{i_cordichw/word_addr_q[1]}}
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[1]} .single_bit_orig_name {i_cordichw/word_addr_q[1]}
set_db -quiet {inst:top/i_cordichw_word_addr_q_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_word_addr_q_reg[1]/Q} .original_name {i_cordichw/word_addr_q[1]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[0]} .original_name {{i_cordichw/cordic_sine_inst/X[0]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[0]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[0]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[0]/Q} .original_name {i_cordichw/cordic_sine_inst/X[0]/q}
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[0]/QN} .original_name {i_cordichw/cordic_sine_inst/X[0]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[1]} .original_name {{i_cordichw/cordic_sine_inst/X[1]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[1]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[1]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[1]/Q} .original_name {i_cordichw/cordic_sine_inst/X[1]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[2]} .original_name {{i_cordichw/cordic_sine_inst/X[2]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[2]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[2]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[2]/Q} .original_name {i_cordichw/cordic_sine_inst/X[2]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[3]} .original_name {{i_cordichw/cordic_sine_inst/X[3]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[3]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[3]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[3]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[3]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[3]/Q} .original_name {i_cordichw/cordic_sine_inst/X[3]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[4]} .original_name {{i_cordichw/cordic_sine_inst/X[4]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[4]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[4]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[4]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[4]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[4]/Q} .original_name {i_cordichw/cordic_sine_inst/X[4]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[5]} .original_name {{i_cordichw/cordic_sine_inst/X[5]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[5]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[5]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[5]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[5]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[5]/Q} .original_name {i_cordichw/cordic_sine_inst/X[5]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[6]} .original_name {{i_cordichw/cordic_sine_inst/X[6]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[6]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[6]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[6]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[6]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[6]/Q} .original_name {i_cordichw/cordic_sine_inst/X[6]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[7]} .original_name {{i_cordichw/cordic_sine_inst/X[7]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[7]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[7]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[7]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[7]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[7]/Q} .original_name {i_cordichw/cordic_sine_inst/X[7]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[8]} .original_name {{i_cordichw/cordic_sine_inst/X[8]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[8]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[8]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[8]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[8]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[8]/Q} .original_name {i_cordichw/cordic_sine_inst/X[8]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[9]} .original_name {{i_cordichw/cordic_sine_inst/X[9]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[9]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[9]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[9]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[9]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[9]/Q} .original_name {i_cordichw/cordic_sine_inst/X[9]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[10]} .original_name {{i_cordichw/cordic_sine_inst/X[10]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[10]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[10]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[10]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[10]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[10]/Q} .original_name {i_cordichw/cordic_sine_inst/X[10]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[11]} .original_name {{i_cordichw/cordic_sine_inst/X[11]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[11]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[11]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[11]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[11]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[11]/Q} .original_name {i_cordichw/cordic_sine_inst/X[11]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[12]} .original_name {{i_cordichw/cordic_sine_inst/X[12]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[12]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[12]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[12]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[12]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[12]/Q} .original_name {i_cordichw/cordic_sine_inst/X[12]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[13]} .original_name {{i_cordichw/cordic_sine_inst/X[13]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[13]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[13]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[13]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[13]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[13]/Q} .original_name {i_cordichw/cordic_sine_inst/X[13]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[14]} .original_name {{i_cordichw/cordic_sine_inst/X[14]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[14]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[14]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[14]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[14]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[14]/Q} .original_name {i_cordichw/cordic_sine_inst/X[14]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[15]} .original_name {{i_cordichw/cordic_sine_inst/X[15]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[15]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[15]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[15]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[15]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[15]/Q} .original_name {i_cordichw/cordic_sine_inst/X[15]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[16]} .original_name {{i_cordichw/cordic_sine_inst/X[16]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[16]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[16]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[16]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[16]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[16]/Q} .original_name {i_cordichw/cordic_sine_inst/X[16]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[17]} .original_name {{i_cordichw/cordic_sine_inst/X[17]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[17]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[17]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[17]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[17]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[17]/Q} .original_name {i_cordichw/cordic_sine_inst/X[17]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[18]} .original_name {{i_cordichw/cordic_sine_inst/X[18]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[18]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[18]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[18]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[18]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[18]/Q} .original_name {i_cordichw/cordic_sine_inst/X[18]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[19]} .original_name {{i_cordichw/cordic_sine_inst/X[19]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[19]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[19]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[19]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[19]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[19]/Q} .original_name {i_cordichw/cordic_sine_inst/X[19]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[20]} .original_name {{i_cordichw/cordic_sine_inst/X[20]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[20]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[20]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[20]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[20]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[20]/Q} .original_name {i_cordichw/cordic_sine_inst/X[20]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[21]} .original_name {{i_cordichw/cordic_sine_inst/X[21]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[21]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[21]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[21]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[21]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[21]/Q} .original_name {i_cordichw/cordic_sine_inst/X[21]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[22]} .original_name {{i_cordichw/cordic_sine_inst/X[22]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[22]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[22]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[22]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[22]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[22]/Q} .original_name {i_cordichw/cordic_sine_inst/X[22]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[23]} .original_name {{i_cordichw/cordic_sine_inst/X[23]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[23]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[23]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[23]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[23]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[23]/Q} .original_name {i_cordichw/cordic_sine_inst/X[23]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[24]} .original_name {{i_cordichw/cordic_sine_inst/X[24]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[24]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[24]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[24]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[24]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[24]/Q} .original_name {i_cordichw/cordic_sine_inst/X[24]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[25]} .original_name {{i_cordichw/cordic_sine_inst/X[25]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[25]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[25]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[25]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[25]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[25]/Q} .original_name {i_cordichw/cordic_sine_inst/X[25]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[26]} .original_name {{i_cordichw/cordic_sine_inst/X[26]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[26]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[26]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[26]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[26]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[26]/Q} .original_name {i_cordichw/cordic_sine_inst/X[26]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[27]} .original_name {{i_cordichw/cordic_sine_inst/X[27]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[27]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[27]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[27]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[27]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[27]/Q} .original_name {i_cordichw/cordic_sine_inst/X[27]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[28]} .original_name {{i_cordichw/cordic_sine_inst/X[28]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[28]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[28]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[28]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[28]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[28]/Q} .original_name {i_cordichw/cordic_sine_inst/X[28]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[29]} .original_name {{i_cordichw/cordic_sine_inst/X[29]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[29]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[29]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[29]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[29]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[29]/Q} .original_name {i_cordichw/cordic_sine_inst/X[29]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[30]} .original_name {{i_cordichw/cordic_sine_inst/X[30]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[30]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[30]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[30]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[30]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[30]/Q} .original_name {i_cordichw/cordic_sine_inst/X[30]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[31]} .original_name {{i_cordichw/cordic_sine_inst/X[31]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[31]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[31]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/X[31]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_X_reg[31]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_X_reg[31]/Q} .original_name {i_cordichw/cordic_sine_inst/X[31]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[0]} .original_name {{i_cordichw/cordic_sine_inst/Y[0]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[0]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[0]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[0]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[0]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[1]} .original_name {{i_cordichw/cordic_sine_inst/Y[1]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[1]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[1]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[1]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[1]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[2]} .original_name {{i_cordichw/cordic_sine_inst/Y[2]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[2]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[2]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[2]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[2]/q}
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[2]/QN} .original_name {i_cordichw/cordic_sine_inst/Y[2]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[3]} .original_name {{i_cordichw/cordic_sine_inst/Y[3]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[3]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[3]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[3]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[3]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[3]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[3]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[4]} .original_name {{i_cordichw/cordic_sine_inst/Y[4]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[4]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[4]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[4]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[4]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[4]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[4]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[5]} .original_name {{i_cordichw/cordic_sine_inst/Y[5]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[5]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[5]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[5]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[5]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[5]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[5]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[6]} .original_name {{i_cordichw/cordic_sine_inst/Y[6]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[6]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[6]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[6]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[6]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[6]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[6]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[7]} .original_name {{i_cordichw/cordic_sine_inst/Y[7]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[7]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[7]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[7]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[7]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[7]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[7]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[8]} .original_name {{i_cordichw/cordic_sine_inst/Y[8]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[8]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[8]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[8]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[8]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[8]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[8]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[9]} .original_name {{i_cordichw/cordic_sine_inst/Y[9]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[9]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[9]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[9]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[9]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[9]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[9]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[10]} .original_name {{i_cordichw/cordic_sine_inst/Y[10]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[10]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[10]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[10]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[10]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[10]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[10]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[11]} .original_name {{i_cordichw/cordic_sine_inst/Y[11]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[11]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[11]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[11]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[11]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[11]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[11]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[12]} .original_name {{i_cordichw/cordic_sine_inst/Y[12]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[12]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[12]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[12]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[12]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[12]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[12]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[13]} .original_name {{i_cordichw/cordic_sine_inst/Y[13]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[13]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[13]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[13]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[13]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[13]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[13]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[14]} .original_name {{i_cordichw/cordic_sine_inst/Y[14]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[14]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[14]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[14]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[14]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[14]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[14]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[15]} .original_name {{i_cordichw/cordic_sine_inst/Y[15]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[15]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[15]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[15]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[15]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[15]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[15]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[16]} .original_name {{i_cordichw/cordic_sine_inst/Y[16]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[16]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[16]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[16]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[16]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[16]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[16]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[17]} .original_name {{i_cordichw/cordic_sine_inst/Y[17]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[17]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[17]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[17]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[17]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[17]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[17]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[18]} .original_name {{i_cordichw/cordic_sine_inst/Y[18]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[18]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[18]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[18]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[18]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[18]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[18]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[19]} .original_name {{i_cordichw/cordic_sine_inst/Y[19]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[19]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[19]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[19]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[19]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[19]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[19]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[20]} .original_name {{i_cordichw/cordic_sine_inst/Y[20]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[20]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[20]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[20]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[20]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[20]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[20]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[21]} .original_name {{i_cordichw/cordic_sine_inst/Y[21]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[21]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[21]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[21]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[21]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[21]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[21]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[22]} .original_name {{i_cordichw/cordic_sine_inst/Y[22]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[22]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[22]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[22]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[22]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[22]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[22]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[23]} .original_name {{i_cordichw/cordic_sine_inst/Y[23]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[23]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[23]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[23]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[23]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[23]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[23]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[24]} .original_name {{i_cordichw/cordic_sine_inst/Y[24]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[24]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[24]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[24]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[24]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[24]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[24]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[25]} .original_name {{i_cordichw/cordic_sine_inst/Y[25]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[25]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[25]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[25]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[25]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[25]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[25]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[26]} .original_name {{i_cordichw/cordic_sine_inst/Y[26]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[26]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[26]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[26]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[26]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[26]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[26]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[27]} .original_name {{i_cordichw/cordic_sine_inst/Y[27]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[27]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[27]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[27]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[27]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[27]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[27]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[28]} .original_name {{i_cordichw/cordic_sine_inst/Y[28]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[28]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[28]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[28]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[28]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[28]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[28]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[29]} .original_name {{i_cordichw/cordic_sine_inst/Y[29]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[29]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[29]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[29]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[29]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[29]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[29]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[30]} .original_name {{i_cordichw/cordic_sine_inst/Y[30]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[30]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[30]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[30]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[30]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[30]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[30]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[31]} .original_name {{i_cordichw/cordic_sine_inst/Y[31]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[31]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[31]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/Y[31]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_Y_reg[31]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_Y_reg[31]/Q} .original_name {i_cordichw/cordic_sine_inst/Y[31]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[0]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[0]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[0]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[0]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[0]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[0]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[1]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[1]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[1]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[1]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[1]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[1]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[2]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[2]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[2]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[2]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[2]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[2]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[3]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[3]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[3]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[3]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[3]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[3]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[3]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[3]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[4]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[4]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[4]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[4]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[4]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[4]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[4]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[4]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[5]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[5]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[5]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[5]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[5]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[5]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[5]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[5]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[6]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[6]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[6]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[6]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[6]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[6]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[6]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[6]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[7]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[7]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[7]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[7]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[7]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[7]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[7]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[7]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[8]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[8]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[8]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[8]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[8]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[8]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[8]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[8]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[9]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[9]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[9]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[9]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[9]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[9]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[9]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[9]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[10]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[10]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[10]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[10]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[10]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[10]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[10]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[10]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[11]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[11]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[11]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[11]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[11]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[11]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[11]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[11]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[12]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[12]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[12]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[12]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[12]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[12]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[12]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[12]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[13]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[13]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[13]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[13]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[13]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[13]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[13]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[13]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[14]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[14]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[14]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[14]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[14]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[14]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[14]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[14]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[15]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[15]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[15]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[15]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[15]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[15]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[15]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[15]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[16]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[16]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[16]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[16]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[16]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[16]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[16]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[16]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[17]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[17]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[17]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[17]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[17]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[17]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[17]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[17]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[18]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[18]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[18]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[18]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[18]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[18]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[18]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[18]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[19]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[19]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[19]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[19]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[19]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[19]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[19]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[19]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[20]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[20]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[20]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[20]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[20]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[20]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[20]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[20]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[21]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[21]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[21]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[21]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[21]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[21]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[21]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[21]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[22]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[22]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[22]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[22]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[22]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[22]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[22]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[22]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[23]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[23]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[23]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[23]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[23]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[23]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[23]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[23]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[24]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[24]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[24]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[24]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[24]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[24]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[24]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[24]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[25]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[25]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[25]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[25]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[25]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[25]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[25]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[25]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[26]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[26]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[26]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[26]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[26]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[26]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[26]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[26]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[27]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[27]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[27]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[27]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[27]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[27]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[27]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[27]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[28]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[28]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[28]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[28]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[28]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[28]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[28]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[28]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[29]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[29]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[29]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[29]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[29]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[29]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[29]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[29]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[30]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[30]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[30]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[30]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[30]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[30]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[30]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[30]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[31]} .original_name {{i_cordichw/cordic_sine_inst/current_angle[31]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[31]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[31]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_angle[31]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_angle_reg[31]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_angle_reg[31]/Q} .original_name {i_cordichw/cordic_sine_inst/current_angle[31]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[0]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[0]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[0]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[0]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[0]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[0]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[1]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[1]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[1]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[1]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[1]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[1]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[2]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[2]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[2]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[2]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[2]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[2]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[3]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[3]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[3]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[3]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[3]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[3]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[3]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[3]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[4]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[4]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[4]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[4]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[4]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[4]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[4]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[4]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[5]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[5]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[5]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[5]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[5]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[5]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[5]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[5]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[6]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[6]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[6]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[6]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[6]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[6]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[6]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[6]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[7]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[7]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[7]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[7]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[7]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[7]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[7]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[7]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[8]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[8]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[8]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[8]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[8]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[8]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[8]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[8]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[9]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[9]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[9]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[9]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[9]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[9]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[9]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[9]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[10]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[10]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[10]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[10]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[10]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[10]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[10]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[10]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[11]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[11]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[11]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[11]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[11]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[11]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[11]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[11]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[12]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[12]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[12]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[12]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[12]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[12]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[12]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[12]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[13]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[13]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[13]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[13]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[13]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[13]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[13]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[13]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[14]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[14]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[14]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[14]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[14]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[14]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[14]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[14]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[15]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[15]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[15]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[15]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[15]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[15]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[15]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[15]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[16]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[16]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[16]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[16]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[16]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[16]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[16]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[16]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[17]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[17]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[17]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[17]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[17]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[17]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[17]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[17]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[18]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[18]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[18]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[18]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[18]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[18]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[18]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[18]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[19]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[19]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[19]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[19]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[19]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[19]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[19]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[19]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[20]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[20]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[20]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[20]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[20]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[20]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[20]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[20]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[21]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[21]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[21]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[21]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[21]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[21]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[21]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[21]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[22]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[22]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[22]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[22]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[22]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[22]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[22]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[22]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[23]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[23]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[23]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[23]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[23]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[23]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[23]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[23]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[24]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[24]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[24]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[24]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[24]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[24]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[24]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[24]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[25]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[25]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[25]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[25]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[25]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[25]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[25]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[25]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[26]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[26]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[26]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[26]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[26]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[26]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[26]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[26]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[27]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[27]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[27]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[27]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[27]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[27]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[27]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[27]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[28]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[28]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[28]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[28]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[28]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[28]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[28]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[28]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[29]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[29]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[29]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[29]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[29]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[29]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[29]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[29]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[30]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[30]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[30]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[30]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[30]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[30]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[30]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[30]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[31]} .original_name {{i_cordichw/cordic_sine_inst/sine_out[31]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[31]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[31]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/sine_out[31]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_sine_out_reg[31]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_sine_out_reg[31]/Q} .original_name {i_cordichw/cordic_sine_inst/sine_out[31]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[0]} .original_name {{i_cordichw/cordic_sine_inst/step[0]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[0]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/step[0]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_step_reg[0]/Q} .original_name {i_cordichw/cordic_sine_inst/step[0]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[1]} .original_name {{i_cordichw/cordic_sine_inst/step[1]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[1]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/step[1]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_step_reg[1]/Q} .original_name {i_cordichw/cordic_sine_inst/step[1]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[2]} .original_name {{i_cordichw/cordic_sine_inst/step[2]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[2]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[2]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/step[2]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[2]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_step_reg[2]/Q} .original_name {i_cordichw/cordic_sine_inst/step[2]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[3]} .original_name {{i_cordichw/cordic_sine_inst/step[3]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[3]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[3]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/step[3]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_step_reg[3]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_step_reg[3]/Q} .original_name {i_cordichw/cordic_sine_inst/step[3]/q}
set_db -quiet inst:top/i_cordichw_cordic_sine_inst_valid_reg .original_name i_cordichw/cordic_sine_inst/valid
set_db -quiet inst:top/i_cordichw_cordic_sine_inst_valid_reg .orig_hdl_instantiated false
set_db -quiet inst:top/i_cordichw_cordic_sine_inst_valid_reg .single_bit_orig_name i_cordichw/cordic_sine_inst/valid
set_db -quiet inst:top/i_cordichw_cordic_sine_inst_valid_reg .gint_phase_inversion false
set_db -quiet pin:top/i_cordichw_cordic_sine_inst_valid_reg/Q .original_name i_cordichw/cordic_sine_inst/valid/q
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[0]} .original_name {{i_cordichw/cordic_sine_inst/current_state[0]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[0]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[0]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_state[0]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[0]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_state_reg[0]/Q} .original_name {i_cordichw/cordic_sine_inst/current_state[0]/q}
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_state_reg[0]/QN} .original_name {i_cordichw/cordic_sine_inst/current_state[0]/q}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[1]} .original_name {{i_cordichw/cordic_sine_inst/current_state[1]}}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[1]} .orig_hdl_instantiated false
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[1]} .single_bit_orig_name {i_cordichw/cordic_sine_inst/current_state[1]}
set_db -quiet {inst:top/i_cordichw_cordic_sine_inst_current_state_reg[1]} .gint_phase_inversion false
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_state_reg[1]/Q} .original_name {i_cordichw/cordic_sine_inst/current_state[1]/q}
set_db -quiet {pin:top/i_cordichw_cordic_sine_inst_current_state_reg[1]/QN} .original_name {i_cordichw/cordic_sine_inst/current_state[1]/q}
# BEGIN PMBIST SECTION
# END PMBIST SECTION
# BEGIN PHYSICAL ANNOTATION SECTION
# END PHYSICAL ANNOTATION SECTION
# BEGIN GLO TBR TABLE
set_db -quiet design:top .set_boundary_change_new {start restore}
set_db -quiet design:top .set_boundary_change_new {finish restore}
# END GLO TBR TABLE
set_db -quiet source_verbose true
#############################################################
#####   FLOW WRITE   ########################################
##
## Written by Genus(TM) Synthesis Solution version 21.19-s055_1
## flowkit v21.12-s019_1
## Written on 17:48:28 22-Nov 2026
#############################################################
#####   Flow Definitions   ##################################

#############################################################
#####   Step Definitions   ##################################


#############################################################
#####   Attribute Definitions   #############################

if {[is_attribute flow_edit_end_steps -obj_type root]} {set_db flow_edit_end_steps {}}
if {[is_attribute flow_edit_start_steps -obj_type root]} {set_db flow_edit_start_steps {}}
if {[is_attribute flow_footer_tcl -obj_type root]} {set_db flow_footer_tcl {}}
if {[is_attribute flow_header_tcl -obj_type root]} {set_db flow_header_tcl {}}
if {[is_attribute flow_metadata -obj_type root]} {set_db flow_metadata {}}
if {[is_attribute flow_setup_config -obj_type root]} {set_db flow_setup_config {HUDDLE {!!map {}}}}
if {[is_attribute flow_step_begin_tcl -obj_type root]} {set_db flow_step_begin_tcl {}}
if {[is_attribute flow_step_check_tcl -obj_type root]} {set_db flow_step_check_tcl {}}
if {[is_attribute flow_step_end_tcl -obj_type root]} {set_db flow_step_end_tcl {}}
if {[is_attribute flow_step_order -obj_type root]} {set_db flow_step_order {}}
if {[is_attribute flow_summary_tcl -obj_type root]} {set_db flow_summary_tcl {}}
if {[is_attribute flow_template_feature_definition -obj_type root]} {set_db flow_template_feature_definition {}}
if {[is_attribute flow_template_type -obj_type root]} {set_db flow_template_type {}}
if {[is_attribute flow_template_tools -obj_type root]} {set_db flow_template_tools {}}
if {[is_attribute flow_template_version -obj_type root]} {set_db flow_template_version {}}
if {[is_attribute flow_user_templates -obj_type root]} {set_db flow_user_templates {}}


#############################################################
#####   Flow History   ######################################

if {[is_attribute flow_user_templates -obj_type root]} {set_db flow_user_templates {}}
if {[is_attribute flow_plugin_steps -obj_type root]} {set_db flow_plugin_steps {}}
if {[is_attribute flow_template_type -obj_type root]} {set_db flow_template_type {}}
if {[is_attribute flow_template_tools -obj_type root]} {set_db flow_template_tools {}}
if {[is_attribute flow_template_version -obj_type root]} {set_db flow_template_version {}}
if {[is_attribute flow_template_feature_definition -obj_type root]} {set_db flow_template_feature_definition {}}
if {[is_attribute flow_remark -obj_type root]} {set_db flow_remark {}}
if {[is_attribute flow_features -obj_type root]} {set_db flow_features {}}
if {[is_attribute flow_feature_values -obj_type root]} {set_db flow_feature_values {}}
if {[is_attribute flow_write_db_args -obj_type root]} {set_db flow_write_db_args {}}
if {[is_attribute flow_write_db_sdc -obj_type root]} {set_db flow_write_db_sdc true}
if {[is_attribute flow_write_db_common -obj_type root]} {set_db flow_write_db_common false}
if {[is_attribute flow_post_db_overwrite -obj_type root]} {set_db flow_post_db_overwrite {}}
if {[is_attribute flow_step_order -obj_type root]} {set_db flow_step_order {}}
if {[is_attribute flow_step_begin_tcl -obj_type root]} {set_db flow_step_begin_tcl {}}
if {[is_attribute flow_step_end_tcl -obj_type root]} {set_db flow_step_end_tcl {}}
if {[is_attribute flow_step_last -obj_type root]} {set_db flow_step_last {}}
if {[is_attribute flow_step_current -obj_type root]} {set_db flow_step_current {}}
if {[is_attribute flow_step_canonical_current -obj_type root]} {set_db flow_step_canonical_current {}}
if {[is_attribute flow_step_next -obj_type root]} {set_db flow_step_next {}}
if {[is_attribute flow_working_directory -obj_type root]} {set_db flow_working_directory .}
if {[is_attribute flow_branch -obj_type root]} {set_db flow_branch {}}
if {[is_attribute flow_caller_data -obj_type root]} {set_db flow_caller_data {}}
if {[is_attribute flow_metrics_snapshot_uuid -obj_type root]} {set_db flow_metrics_snapshot_uuid 00244ba2-031e-4732-90cc-ccec6e902920}
if {[is_attribute flow_starting_db -obj_type root]} {set_db flow_starting_db {}}
if {[is_attribute flow_db_directory -obj_type root]} {set_db flow_db_directory dbs}
if {[is_attribute flow_report_directory -obj_type root]} {set_db flow_report_directory reports}
if {[is_attribute flow_log_directory -obj_type root]} {set_db flow_log_directory logs}
if {[is_attribute flow_mail_to -obj_type root]} {set_db flow_mail_to {}}
if {[is_attribute flow_exit_when_done -obj_type root]} {set_db flow_exit_when_done false}
if {[is_attribute flow_mail_on_error -obj_type root]} {set_db flow_mail_on_error false}
if {[is_attribute flow_summary_tcl -obj_type root]} {set_db flow_summary_tcl {}}
if {[is_attribute flow_history -obj_type root]} {set_db flow_history {}}
if {[is_attribute flow_step_last_status -obj_type root]} {set_db flow_step_last_status not_run}
if {[is_attribute flow_step_last_msg -obj_type root]} {set_db flow_step_last_msg {}}
if {[is_attribute flow_run_tag -obj_type root]} {set_db flow_run_tag {}}
if {[is_attribute flow_current_cache -obj_type root]} {set_db flow_current_cache {}}
if {[is_attribute flow_step_order_cache -obj_type root]} {set_db flow_step_order_cache {}}
if {[is_attribute flow_step_results_cache -obj_type root]} {set_db flow_step_results_cache {}}
if {[is_attribute flow_metadata -obj_type root]} {set_db flow_metadata {}}
if {[is_attribute flow_execute_in_global -obj_type root]} {set_db flow_execute_in_global true}
if {[is_attribute flow_overwrite_db -obj_type root]} {set_db flow_overwrite_db false}
if {[is_attribute flow_print_run_information -obj_type root]} {set_db flow_print_run_information false}
if {[is_attribute flow_verbose -obj_type root]} {set_db flow_verbose true}
if {[is_attribute flow_print_run_information_full -obj_type root]} {set_db flow_print_run_information_full false}
if {[is_attribute flow_header_tcl -obj_type root]} {set_db flow_header_tcl {}}
if {[is_attribute flow_footer_tcl -obj_type root]} {set_db flow_footer_tcl {}}
if {[is_attribute flow_init_header_tcl -obj_type root]} {set_db flow_init_header_tcl {}}
if {[is_attribute flow_init_footer_tcl -obj_type root]} {set_db flow_init_footer_tcl {}}
if {[is_attribute flow_edit_start_steps -obj_type root]} {set_db flow_edit_start_steps {}}
if {[is_attribute flow_edit_end_steps -obj_type root]} {set_db flow_edit_end_steps {}}
if {[is_attribute flow_step_last_number -obj_type root]} {set_db flow_step_last_number 0}
if {[is_attribute flow_autoload_applets -obj_type root]} {set_db flow_autoload_applets false}
if {[is_attribute flow_autoload_dir -obj_type root]} {set_db flow_autoload_dir error}
if {[is_attribute flow_skip_auto_db_save -obj_type root]} {set_db flow_skip_auto_db_save true}
if {[is_attribute flow_skip_auto_generate_metrics -obj_type root]} {set_db flow_skip_auto_generate_metrics false}
if {[is_attribute flow_top -obj_type root]} {set_db flow_top {}}
if {[is_attribute flow_hier_path -obj_type root]} {set_db flow_hier_path {}}
if {[is_attribute flow_schedule -obj_type root]} {set_db flow_schedule {}}
if {[is_attribute flow_step_check_tcl -obj_type root]} {set_db flow_step_check_tcl {}}
if {[is_attribute flow_script -obj_type root]} {set_db flow_script {}}
if {[is_attribute flow_yaml_script -obj_type root]} {set_db flow_yaml_script {}}
if {[is_attribute flow_cla_enabled_features -obj_type root]} {set_db flow_cla_enabled_features {}}
if {[is_attribute flow_cla_inject_tcl -obj_type root]} {set_db flow_cla_inject_tcl {}}
if {[is_attribute flow_error_message -obj_type root]} {set_db flow_error_message {}}
if {[is_attribute flow_error_errorinfo -obj_type root]} {set_db flow_error_errorinfo {}}
if {[is_attribute flow_exclude_time_for_init_flow -obj_type root]} {set_db flow_exclude_time_for_init_flow false}
if {[is_attribute flow_error_write_db -obj_type root]} {set_db flow_error_write_db true}
if {[is_attribute flow_advanced_metric_isolation -obj_type root]} {set_db flow_advanced_metric_isolation flow}
if {[is_attribute flow_yaml_root -obj_type root]} {set_db flow_yaml_root {}}
if {[is_attribute flow_yaml_root_dir -obj_type root]} {set_db flow_yaml_root_dir {}}
if {[is_attribute flow_setup_config -obj_type root]} {set_db flow_setup_config {HUDDLE {!!map {}}}}

#############################################################
#####   User Defined Attributes   ###########################

