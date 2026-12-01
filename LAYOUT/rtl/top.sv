module top  (
	input  wire logic        clk_core,
	input  wire logic        rst_core_n,
	input  wire logic        clk_pix,
	input  wire logic        rst_pix_n,
	// host CSR master
	input  wire logic        host_req,
	output logic             host_gnt,
	input  wire logic        host_we,
	input  wire logic [11:0] host_addr,
	input  wire logic [31:0] host_wdata,
	output logic             host_rvalid,
	output logic [31:0]      host_rdata,
	output logic             irq,
	// CSR window 0x240-0x3FF
	output logic             ext_req,
	output logic             ext_we,
	output logic [11:0]      ext_addr,
	output logic [31:0]      ext_wdata,
	input  wire logic [31:0] ext_rdata,
	// spare port P4
	input  wire logic        p4_req_valid,
	output logic             p4_req_ready,
	input  wire logic        p4_req_we,
	input  wire logic [24:0] p4_req_addr,
	input  wire logic [7:0]  p4_req_len,
	input  wire logic [7:0]  p4_wdata,
	output logic             p4_wready,
	output logic             p4_rvalid,
	output logic             p4_done,
	output logic [7:0]       mem_rdata,
	output logic             mem_ready,
	output logic             boot_done,
	// board controls (tie off on the ASIC)
	input  wire logic        force_bars,
	input  wire logic        btn_pause,
	input  wire logic        btn_step,
	input  wire logic        btn_next,
	// gamepad
	output logic             pad_latch,
	output logic             pad_clk,
	input  wire logic        pad_data,
	// QSPI
	output logic             qspi_sck,
	output logic [2:0]       qspi_cs_n,
	output logic [3:0]       qspi_sd_o,
	output logic [3:0]       qspi_sd_oe,
	input  wire logic [3:0]  qspi_sd_i,
	// VGA (pixel domain)
	output logic             vga_hs_n,
	output logic             vga_vs_n,
	output logic             vga_de,
	output logic [5:0]       vga_rgb,
	// debug
	output logic [71:0]      dbg_ids,
	output logic             dbg_frame_done,
	output logic             dbg_underrun
	);
   
   
	
	crac_top  #(
	  .F_CORE_MHZ (50),
	  .T_PU_US    (160),
	  .ASSERT_NO_UNDERRUN (1'b0),
	  .SHADER_EN  (1'b1),
	  .GEOM_EN    (1'b1),
	  .BOOT_EN    (1'b1),
	  .STAGE_B_EN (1'b1),
	  .PAD_HALF   (F_CORE_MHZ * 3),       // 3 us
	  .PAD_POLL   (F_CORE_MHZ * 1000)     // 1 ms
	) crac_i (
	.clk_core (clk_core),
	.rst_core_n (rst_core_n),
	.clk_pix (clk_pix),
	.rst_pix_n (rst_pix_n),
	// host CSR master
	.host_req (host_req),
	.host_gnt (host_gnt),
	.host_we (host_we),
	.host_addr (host_addr),
	.host_wdata (host_wdata),
	.host_rvalid (host_rvalid),
	.host_rdata (host_rdata),
	.irq (irq),
	// CSR window 0x240-0x3FF
	.ext_req (ext_req),
	.ext_we (ext_we),
	.ext_addr (ext_addr),
	.ext_wdata (ext_wdata),
	.ext_rdata (ext_rdata),
	// spare port P4
	.p4_req_valid (p4_req_valid),
	.p4_req_ready (p4_req_ready),
	.p4_req_we (p4_req_we),
	.p4_req_addr (p4_req_addr),
	.p4_req_len (p4_req_len),
	.p4_wdata (p4_wdata),
	.p4_wready (p4_wready),
	.p4_rvalid (p4_rvalid),
	.p4_done (p4_done),
	.mem_rdata (mem_rdata),
	.mem_ready (mem_ready),
	.boot_done (boot_done),
	// board controls (tie off on the ASIC)
	.force_bars (force_bars),
	.btn_pause (btn_pause),
	.btn_step (btn_step),
	.btn_next (btn_next),
	// gamepad
	.pad_latch (pad_latch),
	.pad_clk (pad_clk),
	.pad_data (pad_data),
	// QSPI
	.qspi_sck (qspi_sck),
	.qspi_cs_n (qspi_cs_n),
	.qspi_sd_o (qspi_sd_o),
	.qspi_sd_oe (qspi_sd_oe),
	.qspi_sd_i (qspi_sd_i),
	// VGA (pixel domain)
	.vga_hs_n (vga_hs_n),
	.vga_vs_n (vga_vs_n),
	.vga_de (vga_de),
	.vga_rgb (vga_rgb),
	// debug
	.dbg_ids (dbg_ids),
	.dbg_frame_done (dbg_frame_done),
	.dbg_underrun (dbg_underrun)
	);

endmodule
