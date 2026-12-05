# Makefile for RTL and Gate Level simulation using Modelsim
# Copyright (c) 2025 Worcester Polytechnic Institute
# Patrick Schaumont and Dillibabu Shanmugam

all:
	@echo "Targets are: "
	@echo "   top_sim_rtl:    Simulate top-level module RTL"
	@echo "   chip_sim_rtl:   Simulate top-level module RTL with pads"
	@echo "   chip_sim_gtl:   Simulate top-level module NETLIST (gate-level) with pads"
	@echo "   clean:          Remove intermediate results"

RTLTOP   = ../rtl/top.v
RTLCHIP  = ../rtl/chip.v ../rtl/top.v

NETLIST  = ../syn/syn_output/chip_netlist.v
SDFFILE  = ../syn/syn_output/chip_delays.sdf

TOP_LIB=/opt/libraries/tsmc/tsmc18

CELLS    = $(TOP_LIB)/digital/Front_End/verilog/tcb018gbwp7t_270a/tcb018gbwp7t.v \
           $(TOP_LIB)/digital/Front_End/verilog/tpd018nv_260a/tpd018nv.v

VLOG_ARGS = -svinputport=compat
VSIM_ARGS = -t 1ns -voptargs=+acc

top_sim_rtl:
	rm -rf vsim/work
	vlog $(VLOG_ARGS) $(CELLS)
	vlog $(VLOG_ARGS) $(RTLTOP) tbtop.v
	vsim -c tbtop $(VSIM_ARGS) -do "run -all; quit;"

chip_sim_rtl:
	rm -rf vsim/work
	vlog $(VLOG_ARGS) $(CELLS)
	vlog $(VLOG_ARGS) $(RTLCHIP) tbchip.v
	vsim -c tbchip $(VSIM_ARGS) -do "run -all; quit;"

chip_sim_gtl:
	rm -rf vsim/work
	vlog $(VLOG_ARGS) $(CELLS)
	vlog $(VLOG_ARGS) +define+GATELEVEL $(NETLIST) +define+SDFFILE=\"$(SDFFILE)\" tbchip.v
	vsim -c +define+GATELEVEL \
        +notimingchecks\
        -sdfnoerror -sdfnowarn\
         -sdfmax /tbchip/gcd_chip=$(SDFFILE) \
         -do "run -all; quit;" work.tbchip $(VSIM_ARGS)


clean:
	rm -rf transcript work vsim outputs reports genus.log* genus.cmd* \
               *.vcd *.wlf *~ fv input.txt output*.txt
