# Makefile for Genus Logic Synthesis with/without scan chain
# Copyright (c) 2025 Worcester Polytechnic Institute
# Patrick Schaumont and Dillibabu Shanmugam

TOP=crac_chip_core
RTLFLIST=flist.txt

include ../make.lib

SDC=../constraints/constraints_clk.sdc

all:
	@echo "Targets are:"
	@echo "   syn:     Logic synthesis and physical database generation"
	@echo "   clean:   Remove intermediate results"

syn:
	TOP=$(TOP) \
	CLOCKPERIOD=$(CHIPCLK_NS) \
	RTLFLIST=$(RTLFLIST) \
	TIMINGLIBS='$(STD_CELL_LIB)' \
	SDC=$(SDC) \
	LEF='$(CELL_LEF)' \
    QRC=$(QRC) \
	genus -f run_genus.tcl

clean:
	rm -rf  syn_output *AllScanChains transcript work outputs reports wave.do genus.log* genus.cmd* *.vcd *.wlf *~ fv



