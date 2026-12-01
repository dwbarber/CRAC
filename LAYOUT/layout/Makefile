# Makefile for Innovus Layout
# Copyright (c) 2025 Worcester Polytechnic Institute
# Patrick Schaumont and Dillibabu Shanmugam

TOP=top

include ../make.lib

CHIPIO_PADFRAME=../chip/block.io
QUANTUS_LAYERMAP=../stdcelllib/tsmc180.layermap
STREAMOUT_MAPFILE=../stdcelllib/streamOut.tsmc.map

info:
	@echo "Targets are"
	@echo "  layout   - place and route with innovus"
	@echo "  save     - backup current run and drc to ../results" 
	@echo "  clean    - remove intermeduate results"
	@echo " "
	@echo "Design configuration"
	@echo "Standard Cell GDS:     $(STD_CELL_GDS)"
	@echo "QRC:                   $(QRC)"
	@echo "Standard Cell Spice:   $(STD_CELL_SPI)"

layout:
	TOP=$(TOP) \
	MERGEGDS='$(STD_CELL_GDS)' \
	CHIPIO_PADFRAME=$(CHIPIO_PADFRAME) \
	SYN_TCL_SETUP=../syn/syn_output/db/top.invs_setup.tcl \
	QUANTUS_LAYERMAP=$(QUANTUS_LAYERMAP) \
	STREAMOUT_MAP=$(STREAMOUT_MAPFILE) \
	innovus -stylus -no_gui -files run_innovus.tcl

layoutg:
	TOP=$(TOP) \
	MERGEGDS='$(STD_CELL_GDS)' \
	CHIPIO_PADFRAME=$(CHIPIO_PADFRAME) \
	SYN_TCL_SETUP=../syn/syn_output/db/top.invs_setup.tcl \
	QUANTUS_LAYERMAP=$(QUANTUS_LAYERMAP) \
	STREAMOUT_MAP=$(STREAMOUT_MAPFILE) \
	innovus -stylus  -files run_innovus.tcl

results_dir := ../results
timestamp := $(shell date +"%Y%m%d_%H%M%S")
run_dir := $(results_dir)/run_$(timestamp)

save:
	@mkdir -p $(run_dir)/
	@rsync -a ./ $(run_dir)/
	@rsync -a ../finishing $(run_dir)/
	@echo "Saved results to: $(run_dir)"

clean:
	rm -rf mp_data* *.gds innovus.cmd* innovus.log* out reports pin* addRing.log* fp_details.txt *.rpt* rc_model.bin streamOut.map qrc*.log 
	rm -rf *~ .~
