// psram_ctrl + timing model. P0: latency probe (scanout-like 16 B reads), P1: cocotb,
// P2: idle, P3/P4: prbs_soak on RAM A / RAM B.
`timescale 1ns/1ps
`default_nettype none
module tb_psram_ctrl #(
  parameter real    T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0,
  parameter integer DELAY_MODE = 0,
  parameter integer PROBE_PERIOD = 400
) (
  input  wire logic        rst_n,
  input  wire logic [3:0]  sck_div, sample_dly,
  input  wire logic        flash_quad, soak_en, probe_en, solo_b,
  // P1 (cocotb)
  input  wire logic        p1_req_valid, p1_req_we,
  output logic             p1_req_ready,
  input  wire logic [24:0] p1_req_addr,
  input  wire logic [7:0]  p1_req_len, p1_wdata,
  output logic             p1_wready, p1_rvalid, p1_done,
  output logic [7:0]       rdata,
  // raw
  input  wire logic        raw_go,
  output logic [31:0]      raw_rx,
  output logic             raw_busy
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  localparam int NP = 5;
  logic [NP-1:0] req_valid, req_ready, req_we, wready, rvalid, done;
  logic [NP*25-1:0] req_addr;
  logic [NP*8-1:0]  req_len, wdata;
  logic        mem_ready, sck;
  logic [23:0] flash_jedec;
  logic [7:0]  flash_sr1, flash_sr2, cap_eff;
  logic [15:0] ram_a_id, ram_b_id;
  logic [2:0]  cs_n;
  logic [3:0]  sd_o, sd_oe, sd_i;

  psram_ctrl #(.NP(NP)) dut (.clk, .rst_n, .sck_div, .sample_dly, .cs_gap(4'd1), .burst_cap(8'd0),
    .flash_quad, .cap_eff, .req_valid, .req_ready, .req_we, .req_addr, .req_len, .wdata, .wready,
    .rdata, .rdata1(), .rvalid, .rvalid_bus1(), .done,
    .raw_go, .raw_cs(2'd0), .raw_cmd(8'h9F), .raw_cmd_q(1'b0), .raw_addr_en(1'b0), .raw_addr_q(1'b0),
    .raw_mode_en(1'b0), .raw_data_q(1'b0), .raw_we(1'b0), .raw_addr(24'd0), .raw_mode(8'd0),
    .raw_dummy(4'd0), .raw_nbytes(3'd3), .raw_tx(32'd0), .raw_rx, .raw_busy,
    .mem_ready, .flash_jedec, .flash_sr1, .flash_sr2, .ram_a_id, .ram_b_id,
    .sck, .cs_n, .sd_o, .sd_oe, .sd_i,
    .sck1(), .cs1_n(), .sd1_o(), .sd1_oe(), .sd1_i(4'd0), .dbg_port_busy());

  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1)) pmod (.sck, .cs_n, .sd_o, .sd_oe, .sd_i);
  w25q128 #(.INIT_FILE("flash.mem"), .QE(1'b1)) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));

  // P1 <- cocotb
  assign req_valid[1] = p1_req_valid; assign req_we[1] = p1_req_we;
  assign req_addr[1*25 +: 25] = p1_req_addr; assign req_len[1*8 +: 8] = p1_req_len; assign wdata[1*8 +: 8] = p1_wdata;
  assign p1_req_ready = req_ready[1]; assign p1_wready = wready[1]; assign p1_rvalid = rvalid[1]; assign p1_done = done[1];
  // P2 idle
  assign req_valid[2] = 1'b0; assign req_we[2] = 1'b0; assign req_addr[2*25 +: 25] = '0;
  assign req_len[2*8 +: 8] = '0; assign wdata[2*8 +: 8] = '0;

  // P3 / P4: soak engines
  logic [31:0] passes_a, errors_a, passes_b, errors_b;
  logic [24:0] fe_a, fe_b;
  prbs_soak u_soak_a (.clk, .rst_n, .en(soak_en && mem_ready && !solo_b), .base(25'h101_0000), .size(24'd2048), .burst(8'd64),
    .req_valid(req_valid[3]), .req_ready(req_ready[3]), .req_we(req_we[3]), .req_addr(req_addr[3*25 +: 25]),
    .req_len(req_len[3*8 +: 8]), .wdata(wdata[3*8 +: 8]), .wready(wready[3]), .rdata, .rvalid(rvalid[3]),
    .done(done[3]), .passes(passes_a), .errors(errors_a), .first_err_addr(fe_a));
  prbs_soak u_soak_b (.clk, .rst_n, .en(soak_en && mem_ready), .base(25'h180_0300), .size(24'd2000), .burst(8'd200),
    .req_valid(req_valid[4]), .req_ready(req_ready[4]), .req_we(req_we[4]), .req_addr(req_addr[4*25 +: 25]),
    .req_len(req_len[4*8 +: 8]), .wdata(wdata[4*8 +: 8]), .wready(wready[4]), .rdata, .rvalid(rvalid[4]),
    .done(done[4]), .passes(passes_b), .errors(errors_b), .first_err_addr(fe_b));

  // P0: latency probe, a 16 B read every PROBE_PERIOD clocks; max cycles request -> first byte
  logic [15:0] t, lat, max_lat;
  logic        p0_v, p0_wait, p0_got;
  logic [31:0] probes;
  assign req_valid[0] = p0_v; assign req_we[0] = 1'b0; assign req_addr[0*25 +: 25] = 25'h100_0000;
  assign req_len[0*8 +: 8] = 8'd15; assign wdata[0*8 +: 8] = '0;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin t <= '0; p0_v <= 1'b0; p0_wait <= 1'b0; p0_got <= 1'b0; lat <= '0; max_lat <= '0; probes <= '0; end
    else begin
      t <= t + 1'b1;
      if (p0_wait) lat <= lat + 1'b1;
      if (probe_en && mem_ready && !p0_v && !p0_wait && t >= 16'(PROBE_PERIOD)) begin p0_v <= 1'b1; p0_wait <= 1'b1; p0_got <= 1'b0; lat <= '0; t <= '0; end
      if (p0_v && req_ready[0]) p0_v <= 1'b0;
      if (p0_wait && rvalid[0] && !p0_got) begin p0_got <= 1'b1; if (lat > max_lat) max_lat <= lat; end
      if (p0_wait && done[0]) begin p0_wait <= 1'b0; probes <= probes + 1'b1; end
    end
endmodule
`default_nettype wire
