// crac_croc_top.sv: additive integration top pairing crac_croc_bridge with crac_top.
// Drop-in subordinate for Croc user_domain (0x2000_1000..0x2000_1FFF) with async CDC,
// SPI host arbitration, and croc_rst_strap standalone isolation.
`default_nettype none
module crac_croc_top #(
  parameter int          F_CORE_MHZ    = 50,
  parameter int          T_PU_US       = 160,
  parameter bit          BOOT_EN       = 1'b1,
  parameter int          PAL_RGB_BITS  = 6,
  parameter bit          SCREENDOOR_EN = 1'b0,
  parameter bit          PERF_EN       = 1'b0,
  parameter bit          TEX_CACHE_EN  = 1'b0,
  parameter bit          PSRAM_BUS2_EN = 1'b0,
  parameter bit          ANIM_EN       = 1'b0,
  parameter bit          CMDPROC_EN    = 1'b1,
  parameter bit          COPY_EN       = 1'b0,
  parameter bit          COMPUTE_EN    = 1'b0,
  parameter bit          TENSOR_EN     = 1'b0,
  parameter bit          RT_EN         = 1'b0,
  parameter bit          SHADER_MT_EN  = 1'b0,
  parameter bit          MIPMAP_EN     = 1'b0,
  parameter bit          RT_FRAME_EN   = 1'b0,
  parameter bit          OVERLAY_EN    = 1'b0,
  parameter int          OVL_BPP       = 2,
  parameter bit          OVL_REPLAY    = 1'b1,
  parameter int          STAGE         = 0,      // crac_pkg::STAGE_* profile (see crac_top)
  parameter logic [31:0] BASE_ADDR     = 32'h2000_1000,
  parameter int          ID_W          = 4,
  parameter bit          ASYNC_CDC     = 1'b1
) (
  // Croc CPU domain
  input  wire logic            clk_cpu,
  input  wire logic            rst_cpu_n,
  input  wire logic            croc_rst_strap,
  input  wire logic            obi_req,
  output logic                 obi_gnt,
  input  wire logic            obi_we,
  input  wire logic [3:0]      obi_be,
  input  wire logic [31:0]     obi_addr,
  input  wire logic [31:0]     obi_wdata,
  input  wire logic [ID_W-1:0] obi_aid,
  output logic                 obi_rvalid,
  output logic [31:0]          obi_rdata,
  output logic [ID_W-1:0]      obi_rid,
  output logic                 obi_err,
  output logic                 cpu_irq,

  // GPU core & pixel domains
  input  wire logic            clk_core,
  input  wire logic            rst_core_n,
  input  wire logic            clk_pix,
  input  wire logic            rst_pix_n,

  // External SPI/UART host CSR port
  input  wire logic            spi_req,
  output logic                 spi_gnt,
  input  wire logic            spi_we,
  input  wire logic [11:0]     spi_addr,
  input  wire logic [31:0]     spi_wdata,
  output logic                 spi_rvalid,
  output logic [31:0]          spi_rdata,
  output logic                 gpu_irq,

  // Memory / display / pad pins
  output logic                 mem_ready,
  output logic                 boot_done,
  input  wire logic            force_bars,
  input  wire logic            btn_pause,
  input  wire logic            btn_step,
  input  wire logic            btn_next,
  output logic                 pad_latch,
  output logic                 pad_clk,
  input  wire logic            pad_data,
  output logic                 qspi_sck,
  output logic [2:0]           qspi_cs_n,
  output logic [3:0]           qspi_sd_o,
  output logic [3:0]           qspi_sd_oe,
  input  wire logic [3:0]      qspi_sd_i,
  output logic                 qspi1_sck,
  output logic                 qspi1_cs_n,
  output logic [3:0]           qspi1_sd_o,
  output logic [3:0]           qspi1_sd_oe,
  input  wire logic [3:0]      qspi1_sd_i,
  output logic                 vga_hs_n,
  output logic                 vga_vs_n,
  output logic                 vga_de,
  output logic [PAL_RGB_BITS-1:0] vga_rgb,
  output logic [71:0]          dbg_ids,
  output logic                 dbg_frame_done,
  output logic                 dbg_underrun
);
  logic        h_req, h_gnt, h_we, h_rvalid;
  logic [11:0] h_addr;
  logic [31:0] h_wdata, h_rdata;
  logic        u_ext_req, u_ext_we, u_p4_ready, u_p4_wready, u_p4_rvalid, u_p4_done;
  logic [11:0] u_ext_addr;
  logic [31:0] u_ext_wdata;
  logic [7:0]  u_mem_rdata;

  crac_croc_bridge #(.BASE_ADDR(BASE_ADDR), .ID_W(ID_W), .ASYNC_CDC(ASYNC_CDC)) u_bridge (
    .clk_cpu, .rst_cpu_n, .croc_rst_strap,
    .obi_req, .obi_gnt, .obi_we, .obi_be, .obi_addr, .obi_wdata, .obi_aid,
    .obi_rvalid, .obi_rdata, .obi_rid, .obi_err, .cpu_irq,
    .clk_core, .rst_core_n,
    .spi_req, .spi_gnt, .spi_we, .spi_addr, .spi_wdata, .spi_rvalid, .spi_rdata,
    .gpu_req(h_req), .gpu_gnt(h_gnt), .gpu_we(h_we), .gpu_addr(h_addr), .gpu_wdata(h_wdata),
    .gpu_rvalid(h_rvalid), .gpu_rdata(h_rdata), .gpu_irq
  );

  crac_top #(
    .F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US), .BOOT_EN(BOOT_EN),
    .PAL_RGB_BITS(PAL_RGB_BITS), .SCREENDOOR_EN(SCREENDOOR_EN), .PERF_EN(PERF_EN),
    .TEX_CACHE_EN(TEX_CACHE_EN), .PSRAM_BUS2_EN(PSRAM_BUS2_EN),
    .ANIM_EN(ANIM_EN), .CMDPROC_EN(CMDPROC_EN), .COPY_EN(COPY_EN), .COMPUTE_EN(COMPUTE_EN), .TENSOR_EN(TENSOR_EN), .RT_EN(RT_EN), .SHADER_MT_EN(SHADER_MT_EN), .MIPMAP_EN(MIPMAP_EN), .RT_FRAME_EN(RT_FRAME_EN),
    .OVERLAY_EN(OVERLAY_EN), .OVL_BPP(OVL_BPP), .OVL_REPLAY(OVL_REPLAY), .STAGE(STAGE)
  ) u_gpu (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .host_req(h_req), .host_gnt(h_gnt), .host_we(h_we), .host_addr(h_addr),
    .host_wdata(h_wdata), .host_rvalid(h_rvalid), .host_rdata(h_rdata), .irq(gpu_irq),
    .ext_req(u_ext_req), .ext_we(u_ext_we), .ext_addr(u_ext_addr), .ext_wdata(u_ext_wdata), .ext_rdata(32'd0),
    .p4_req_valid(1'b0), .p4_req_ready(u_p4_ready), .p4_req_we(1'b0), .p4_req_addr(25'd0),
    .p4_req_len(8'd0), .p4_wdata(8'd0), .p4_wready(u_p4_wready), .p4_rvalid(u_p4_rvalid),
    .p4_done(u_p4_done), .mem_rdata(u_mem_rdata),
    .mem_ready, .boot_done,
    .force_bars, .btn_pause, .btn_step, .btn_next,
    .pad_latch, .pad_clk, .pad_data,
    .qspi_sck, .qspi_cs_n, .qspi_sd_o, .qspi_sd_oe, .qspi_sd_i,
    .qspi1_sck, .qspi1_cs_n, .qspi1_sd_o, .qspi1_sd_oe, .qspi1_sd_i,
    .vga_hs_n, .vga_vs_n, .vga_de, .vga_rgb,
    .dbg_ids, .dbg_frame_done, .dbg_underrun
  );
  logic unused_croc_top;
  assign unused_croc_top = ^{u_ext_req, u_ext_we, u_ext_addr, u_ext_wdata,
                             u_p4_ready, u_p4_wready, u_p4_rvalid, u_p4_done, u_mem_rdata};
endmodule
`default_nettype wire
