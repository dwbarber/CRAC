// crac_top.sv: full digital GPU top integrating CSR arbiter, boot_fsm, snes_pad, and crac_core.
`default_nettype none
module crac_top #(
  parameter int F_CORE_MHZ = 50,
  parameter int T_PU_US    = 160,
  parameter bit ASSERT_NO_UNDERRUN = 1'b0,
  parameter bit SHADER_EN  = 1'b1,
  parameter bit GEOM_EN    = 1'b1,
  parameter bit BOOT_EN    = 1'b1,
  parameter bit STAGE_B_EN = 1'b1,
  parameter int PAD_HALF   = F_CORE_MHZ * 3,
  parameter int PAD_POLL   = F_CORE_MHZ * 1000,
  parameter int PAL_RGB_BITS = 6,
  parameter bit SCREENDOOR_EN = 1'b0,
  parameter bit PERF_EN       = 1'b0,
  parameter bit TEX_CACHE_EN  = 1'b0,
  parameter bit PSRAM_BUS2_EN = 1'b0,
  parameter bit ANIM_EN       = 1'b0,
  parameter bit CMDPROC_EN    = 1'b0,
  parameter bit COPY_EN       = 1'b0,
  parameter bit COMPUTE_EN    = 1'b0,
  parameter bit TENSOR_EN     = 1'b0,
  parameter bit RT_EN         = 1'b0,
  parameter bit SHADER_MT_EN  = 1'b0,
  parameter bit MIPMAP_EN     = 1'b0,
  parameter bit RT_FRAME_EN   = 1'b0,
  parameter bit OVERLAY_EN    = 1'b0,
  parameter int OVL_BPP       = 2,
  parameter bit OVL_REPLAY    = 1'b1,
  parameter int STAGE         = 0,          // crac_pkg::STAGE_NONE/C/D/E/F: chip iteration profile
  parameter bit NEAR_CLIP_EN  = 1'b0
) (
  input  wire logic        clk_core,
  input  wire logic        rst_core_n,
  input  wire logic        clk_pix,
  input  wire logic        rst_pix_n,
  input  wire logic        host_req,
  output logic             host_gnt,
  input  wire logic        host_we,
  input  wire logic [11:0] host_addr,
  input  wire logic [31:0] host_wdata,
  output logic             host_rvalid,
  output logic [31:0]      host_rdata,
  output logic             irq,
  output logic             ext_req,
  output logic             ext_we,
  output logic [11:0]      ext_addr,
  output logic [31:0]      ext_wdata,
  input  wire logic [31:0] ext_rdata,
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
  input  wire logic        force_bars,
  input  wire logic        btn_pause,
  input  wire logic        btn_step,
  input  wire logic        btn_next,
  output logic             pad_latch,
  output logic             pad_clk,
  input  wire logic        pad_data,
  output logic             qspi_sck,
  output logic [2:0]       qspi_cs_n,
  output logic [3:0]       qspi_sd_o,
  output logic [3:0]       qspi_sd_oe,
  input  wire logic [3:0]  qspi_sd_i,
  output logic             qspi1_sck,
  output logic             qspi1_cs_n,
  output logic [3:0]       qspi1_sd_o,
  output logic [3:0]       qspi1_sd_oe,
  input  wire logic [3:0]  qspi1_sd_i,
  output logic             vga_hs_n,
  output logic             vga_vs_n,
  output logic             vga_de,
  output logic [PAL_RGB_BITS-1:0] vga_rgb,
  output logic [71:0]      dbg_ids,
  output logic             dbg_frame_done,
  output logic             dbg_underrun
);
  // CSR arbiter: boot_fsm (m0) > host (m1)
  logic        b_req, b_gnt, b_we, b_rvalid, c_req, c_gnt, c_we, c_rvalid;
  logic [11:0] b_addr, c_addr;
  logic [31:0] b_wdata, c_wdata, c_rdata, a_rdata;
  csr_arb u_arb (.clk(clk_core), .rst_n(rst_core_n),
    .m0_req(b_req), .m0_we(b_we), .m0_addr(b_addr), .m0_wdata(b_wdata), .m0_gnt(b_gnt), .m0_rvalid(b_rvalid),
    .m1_req(host_req), .m1_we(host_we), .m1_addr(host_addr), .m1_wdata(host_wdata), .m1_gnt(host_gnt),
    .m1_rvalid(host_rvalid), .rdata(a_rdata),
    .s_req(c_req), .s_we(c_we), .s_addr(c_addr), .s_wdata(c_wdata), .s_gnt(c_gnt), .s_rvalid(c_rvalid),
    .s_rdata(c_rdata));
  assign host_rdata = a_rdata;

  // Chip iteration profile: each named stage turns on its features on top of the *_EN parameters
  localparam bit ST_C = (STAGE >= crac_pkg::STAGE_C);
  localparam bit ST_D = (STAGE >= crac_pkg::STAGE_D);
  localparam bit ST_E = (STAGE >= crac_pkg::STAGE_E);
  localparam bit ST_F = (STAGE >= crac_pkg::STAGE_F);
  localparam bit P_SCREENDOOR = SCREENDOOR_EN | ST_C;
  localparam bit P_PERF       = PERF_EN       | ST_C;
  localparam bit P_TEX_CACHE  = TEX_CACHE_EN  | ST_C;
  localparam bit P_MIPMAP     = MIPMAP_EN     | ST_C;
  localparam bit P_ANIM       = ANIM_EN       | ST_C;
  localparam bit P_NEAR_CLIP  = NEAR_CLIP_EN  | ST_C;
  localparam bit P_CMDPROC    = CMDPROC_EN    | ST_D;
  localparam bit P_COPY       = COPY_EN       | ST_D;
  localparam bit P_OVERLAY    = OVERLAY_EN    | ST_D;
  localparam bit P_COMPUTE    = COMPUTE_EN    | ST_E;
  localparam bit P_SHADER_MT  = SHADER_MT_EN  | ST_E;
  localparam bit P_TENSOR     = TENSOR_EN     | ST_E;
  localparam bit P_RT         = RT_EN         | ST_F;
  localparam bit P_RT_FRAME   = RT_FRAME_EN   | ST_F;
  localparam bit P_BUS2       = PSRAM_BUS2_EN;  // needs the bus-2 pads: STAGE_F builds use crac_chip_core_bus2
  localparam int P_OVL_BPP    = ST_F ? 2 : (ST_D ? 1 : OVL_BPP);

  // Flash boot FSM
  logic        bm_valid, bm_ready, bm_we, bm_wready, bm_rvalid, bm_done;
  logic        bm_fcopy_req, bm_fcopy_ack;
  logic [24:0] bm_addr;
  logic [7:0]  bm_len, bm_wdata, boot_status;
  boot_fsm #(.EN(BOOT_EN), .COPY_EN(P_COPY)) u_boot (.clk(clk_core), .rst_n(rst_core_n), .mem_ready, .boot_done,
    .status(boot_status),
    .csr_req(b_req), .csr_gnt(b_gnt), .csr_we(b_we), .csr_addr(b_addr), .csr_wdata(b_wdata), .csr_rvalid(b_rvalid),
    .req_valid(bm_valid), .req_ready(bm_ready), .req_we(bm_we), .req_addr(bm_addr), .req_len(bm_len),
    .wdata(bm_wdata), .wready(bm_wready), .rdata(mem_rdata), .rvalid(bm_rvalid), .mdone(bm_done),
    .fcopy_req(bm_fcopy_req), .fcopy_ack(bm_fcopy_ack));

  // SNES gamepad poller
  logic [11:0] pad_btn;
  logic        pad_present;
  snes_pad #(.HALF(PAD_HALF), .POLL(PAD_POLL)) u_pad (.clk(clk_core), .rst_n(rst_core_n),
    .pad_latch, .pad_clk, .pad_data, .btn(pad_btn), .present(pad_present));

  // Core GPU
  crac_core #(.F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US), .ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN),
              .SHADER_EN(SHADER_EN), .GEOM_EN(GEOM_EN), .STAGE_B_EN(STAGE_B_EN),
              .PAL_RGB_BITS(PAL_RGB_BITS), .SCREENDOOR_EN(P_SCREENDOOR), .PERF_EN(P_PERF),
              .TEX_CACHE_EN(P_TEX_CACHE), .PSRAM_BUS2_EN(P_BUS2), .ANIM_EN(P_ANIM),
              .CMDPROC_EN(P_CMDPROC), .COPY_EN(P_COPY), .COMPUTE_EN(P_COMPUTE), .TENSOR_EN(P_TENSOR), .RT_EN(P_RT),
              .SHADER_MT_EN(P_SHADER_MT), .MIPMAP_EN(P_MIPMAP), .RT_FRAME_EN(P_RT_FRAME),
              .OVERLAY_EN(P_OVERLAY), .OVL_BPP(P_OVL_BPP), .OVL_REPLAY(OVL_REPLAY),
              .NEAR_CLIP_EN(P_NEAR_CLIP)) u_core (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .csr_req(c_req), .csr_gnt(c_gnt), .csr_we(c_we), .csr_addr(c_addr), .csr_wdata(c_wdata),
    .csr_rvalid(c_rvalid), .csr_rdata(c_rdata), .irq,
    .ext_req, .ext_we, .ext_addr, .ext_wdata, .ext_rdata,
    .boot_done, .boot_status, .pad_btn, .pad_present,
    .boot_req_valid(bm_valid), .boot_req_ready(bm_ready), .boot_req_we(bm_we), .boot_req_addr(bm_addr),
    .boot_req_len(bm_len), .boot_wdata(bm_wdata), .boot_wready(bm_wready), .boot_rvalid(bm_rvalid),
    .boot_mdone(bm_done), .boot_fcopy_req(bm_fcopy_req), .boot_fcopy_ack(bm_fcopy_ack), .mem_ready,
    .p4_req_valid, .p4_req_ready, .p4_req_we, .p4_req_addr, .p4_req_len, .p4_wdata, .p4_wready,
    .p4_rvalid, .p4_done, .mem_rdata,
    .force_bars, .btn_pause, .btn_step, .btn_next,
    .qspi_sck, .qspi_cs_n, .qspi_sd_o, .qspi_sd_oe, .qspi_sd_i,
    .qspi1_sck, .qspi1_cs_n, .qspi1_sd_o, .qspi1_sd_oe, .qspi1_sd_i,
    .vga_hs_n, .vga_vs_n, .vga_de, .vga_rgb, .dbg_ids, .dbg_frame_done, .dbg_underrun);
endmodule
`default_nettype wire
