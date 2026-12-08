// crac_chip_core_bus2.sv: additive ASIC core inside the pad ring with second QSPI PSRAM bus.
// Preserves crac_chip_core.sv port list so partner-owned chip.sv remains untouched.
`default_nettype none
module crac_chip_core_bus2 #(
  parameter int F_CORE_MHZ    = 50,
  parameter int T_PU_US       = 160,
  parameter bit STAGE_B_EN    = 1'b1,
  parameter int PAD_HALF      = F_CORE_MHZ * 3,
  parameter int PAD_POLL      = F_CORE_MHZ * 1000,
  parameter bit SCREENDOOR_EN = 1'b0,
  parameter int PAL_RGB_BITS  = 12,
  parameter bit PERF_EN       = 1'b0,
  parameter bit TEX_CACHE_EN  = 1'b0,
  parameter bit PSRAM_BUS2_EN = 1'b1,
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
  parameter int STAGE         = 0,          // crac_pkg::STAGE_* profile (see crac_top)
  parameter bit NEAR_CLIP_EN  = 1'b0
) (
  input  wire logic       clk_core,
  input  wire logic       rst_n,
  input  wire logic       clk_pix,
  input  wire logic       scan_mode,
  input  wire logic       scan_en,
  input  wire logic       tdi,
  output logic            tdo,
  output logic            irq,
  input  wire logic       spi_sck,
  input  wire logic       spi_cs_n,
  input  wire logic       spi_mosi,
  output logic            spi_miso,
  output logic            pad_latch,
  output logic            pad_clk,
  input  wire logic       pad_data,
  output logic            qspi_sck,
  output logic [2:0]      qspi_cs_n,
  output logic [3:0]      qspi_sd_o,
  output logic [3:0]      qspi_sd_oe,
  input  wire logic [3:0] qspi_sd_i,
  output logic            qspi1_sck,
  output logic            qspi1_cs_n,
  output logic [3:0]      qspi1_sd_o,
  output logic [3:0]      qspi1_sd_oe,
  input  wire logic [3:0] qspi1_sd_i,
  output logic            vga_hs_n,
  output logic            vga_vs_n,
  output logic [PAL_RGB_BITS-1:0] vga_rgb
);
  logic rc_n, rp_n, rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rc_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rp_n));
  assign rst_core_n = scan_mode ? rst_n : rc_n;
  assign rst_pix_n  = scan_mode ? rst_n : rp_n;
  assign tdo = scan_mode & tdi;

  logic        h_req, h_gnt, h_we, h_rvalid;
  logic [11:0] h_addr;
  logic [31:0] h_wdata, h_rdata;
  spi_csr u_spi (.clk(clk_core), .rst_n(rst_core_n), .spi_sck, .spi_cs_n, .spi_mosi, .spi_miso,
    .req(h_req), .gnt(h_gnt), .we(h_we), .addr(h_addr), .wdata(h_wdata), .rvalid(h_rvalid), .rdata(h_rdata));

  logic        ext_req, ext_we, de, mem_ready, boot_done, frame_done, underrun;
  logic [11:0] ext_addr;
  logic [31:0] ext_wdata;
  logic [71:0] ids;
  crac_top #(.F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US), .STAGE_B_EN(STAGE_B_EN),
             .PAD_HALF(PAD_HALF), .PAD_POLL(PAD_POLL), .PAL_RGB_BITS(PAL_RGB_BITS),
             .SCREENDOOR_EN(SCREENDOOR_EN), .PERF_EN(PERF_EN), .TEX_CACHE_EN(TEX_CACHE_EN),
             .PSRAM_BUS2_EN(PSRAM_BUS2_EN), .ANIM_EN(ANIM_EN), .CMDPROC_EN(CMDPROC_EN), .COPY_EN(COPY_EN), .COMPUTE_EN(COMPUTE_EN), .TENSOR_EN(TENSOR_EN), .RT_EN(RT_EN), .SHADER_MT_EN(SHADER_MT_EN), .MIPMAP_EN(MIPMAP_EN), .RT_FRAME_EN(RT_FRAME_EN),
             .OVERLAY_EN(OVERLAY_EN), .OVL_BPP(OVL_BPP), .OVL_REPLAY(OVL_REPLAY), .STAGE(STAGE),
             .NEAR_CLIP_EN(NEAR_CLIP_EN)) u_top (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .host_req(h_req), .host_gnt(h_gnt), .host_we(h_we), .host_addr(h_addr), .host_wdata(h_wdata),
    .host_rvalid(h_rvalid), .host_rdata(h_rdata), .irq,
    .ext_req, .ext_we, .ext_addr, .ext_wdata, .ext_rdata(32'd0),
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0), .p4_req_len(8'd0),
    .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(), .mem_ready, .boot_done,
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .pad_latch, .pad_clk, .pad_data,
    .qspi_sck, .qspi_cs_n, .qspi_sd_o, .qspi_sd_oe, .qspi_sd_i,
    .qspi1_sck, .qspi1_cs_n, .qspi1_sd_o, .qspi1_sd_oe, .qspi1_sd_i,
    .vga_hs_n, .vga_vs_n, .vga_de(de), .vga_rgb, .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun(underrun));

  logic unused;
  assign unused = ^{scan_en, ext_req, ext_we, ext_addr, ext_wdata, de, mem_ready, boot_done, frame_done, underrun, ids};
endmodule
`default_nettype wire
