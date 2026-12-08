// tb_psram_bus2.sv: psram_ctrl with two APS6404L timing models (Bus 0 + Bus 1).
`timescale 1ns/1ps
`default_nettype none
module tb_psram_bus2 #(
  parameter bit     PSRAM_BUS2_EN = 1'b1,
  parameter real    T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0,
  parameter integer DELAY_MODE = 0
) (
  input  wire logic        rst_n,
  input  wire logic        p1_req_valid,
  output logic             p1_req_ready,
  input  wire logic        p1_req_we,
  input  wire logic [24:0] p1_req_addr,
  input  wire logic [7:0]  p1_req_len,
  input  wire logic [7:0]  p1_wdata,
  output logic             p1_wready,
  output logic             p1_rvalid,
  output logic             p1_done,
  output logic [7:0]       p1_rdata,
  input  wire logic        p2_req_valid,
  output logic             p2_req_ready,
  input  wire logic        p2_req_we,
  input  wire logic [24:0] p2_req_addr,
  input  wire logic [7:0]  p2_req_len,
  input  wire logic [7:0]  p2_wdata,
  output logic             p2_wready,
  output logic             p2_rvalid,
  output logic             p2_done,
  output logic [7:0]       p2_rdata,
  output logic             mem_ready,
  output logic [15:0]      ram_a_id,
  output logic [15:0]      ram_b_id,
  output logic [31:0]      cyc_cnt
);
  localparam int NP = 5;
  logic clk = 1'b0;
  always #10 clk = ~clk;

  logic [NP-1:0]    req_valid, req_ready, req_we, wready, rvalid, rvalid_bus1, done;
  logic [NP*25-1:0] req_addr;
  logic [NP*8-1:0]  req_len, wdata;
  logic [7:0]       rdata, rdata1;
  logic             sck, sck1, cs1_n;
  logic [2:0]       cs_n;
  logic [3:0]       sd_o, sd_oe, sd_i, sd1_o, sd1_oe, sd1_i;

  assign req_valid = {2'b00, p2_req_valid, p1_req_valid, 1'b0};
  assign req_we    = {2'b00, p2_req_we,    p1_req_we,    1'b0};
  assign req_addr  = {50'd0, p2_req_addr,  p1_req_addr,  25'd0};
  assign req_len   = {16'd0, p2_req_len,   p1_req_len,   8'd0};
  assign wdata     = {16'd0, p2_wdata,     p1_wdata,     8'd0};

  assign p1_req_ready = req_ready[1]; assign p1_wready = wready[1];
  assign p1_rvalid = rvalid[1]; assign p1_done = done[1];
  assign p1_rdata  = (PSRAM_BUS2_EN && rvalid_bus1[1]) ? rdata1 : rdata;

  assign p2_req_ready = req_ready[2]; assign p2_wready = wready[2];
  assign p2_rvalid = rvalid[2]; assign p2_done = done[2];
  assign p2_rdata  = (PSRAM_BUS2_EN && rvalid_bus1[2]) ? rdata1 : rdata;

  psram_ctrl #(.NP(NP), .F_CORE_MHZ(50), .T_PU_US(160), .PSRAM_BUS2_EN(PSRAM_BUS2_EN)) dut (
    .clk, .rst_n, .sck_div(4'd1), .sample_dly(4'd3), .cs_gap(4'd1), .burst_cap(8'd0),
    .flash_quad(1'b0), .cap_eff(),
    .req_valid, .req_ready, .req_we, .req_addr, .req_len, .wdata, .wready,
    .rdata, .rdata1, .rvalid, .rvalid_bus1, .done,
    .raw_go(1'b0), .raw_cs(2'd0), .raw_cmd(8'd0), .raw_cmd_q(1'b0), .raw_addr_en(1'b0), .raw_addr_q(1'b0),
    .raw_mode_en(1'b0), .raw_data_q(1'b0), .raw_we(1'b0), .raw_addr(24'd0), .raw_mode(8'd0),
    .raw_dummy(4'd0), .raw_nbytes(3'd0), .raw_tx(32'd0), .raw_rx(), .raw_busy(),
    .mem_ready, .flash_jedec(), .flash_sr1(), .flash_sr2(), .ram_a_id, .ram_b_id,
    .sck, .cs_n, .sd_o, .sd_oe, .sd_i,
    .sck1, .cs1_n, .sd1_o, .sd1_oe, .sd1_i, .dbg_port_busy());

  // Bus 0: Flash + RAM A + RAM B (RAM B used when PSRAM_BUS2_EN=0)
  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1)) pmod0 (.sck, .cs_n, .sd_o, .sd_oe, .sd_i);
  w25q128 #(.QE(1'b1)) flash0 (.cs_n(pmod0.cs_p[0]), .sck(pmod0.sck_p), .io(pmod0.bus));

  // Bus 1: dedicated APS6404L on CS1 of pmod1 (other CS tied high)
  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1)) pmod1 (
    .sck(sck1), .cs_n({1'b1, cs1_n, 1'b1}), .sd_o(sd1_o), .sd_oe(sd1_oe), .sd_i(sd1_i));

  always @(posedge clk)
    if (!rst_n) cyc_cnt <= 32'd0;
    else cyc_cnt <= cyc_cnt + 32'd1;
endmodule
`default_nettype wire
