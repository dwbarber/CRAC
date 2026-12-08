// perf_counters.sv: 9 x 24-bit saturating hardware performance counters (CSR 0x1C0..0x1E4).
// Zero shadow flops: auto_freeze halts counting on frame_done until software clears or disables.
`default_nettype none
module perf_counters (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,
  input  wire logic        evt_raster_busy,
  input  wire logic        evt_geom_busy,
  input  wire logic        evt_tex_stall,
  input  wire logic        evt_shader_busy,
  input  wire logic [4:0]  evt_link_busy,
  input  wire logic        evt_frame_done
);
  localparam logic [23:0] SAT24 = 24'hFF_FFFF;

  logic        en, auto_freeze, frozen;
  logic [23:0] cnt [0:8];
  logic [8:0]  ev;
  assign ev = {evt_link_busy[4:0], evt_shader_busy, evt_tex_stall, evt_geom_busy, evt_raster_busy};

  logic wr_ctrl;
  assign wr_ctrl = csr_wr && (csr_addr == crac_pkg::CSR_PERF_CTRL);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      en          <= 1'b0;
      auto_freeze <= 1'b0;
      frozen      <= 1'b0;
      for (int i = 0; i < 9; i++) cnt[i] <= 24'd0;
    end else if (wr_ctrl) begin
      en          <= csr_wdata[0];
      auto_freeze <= csr_wdata[2];
      if (csr_wdata[1]) begin
        for (int i = 0; i < 9; i++) cnt[i] <= 24'd0;
        frozen <= 1'b0;
      end else if (!csr_wdata[0]) begin
        frozen <= 1'b0;
      end
    end else if (en && !frozen) begin
      for (int i = 0; i < 9; i++) begin
        if (ev[i] && (cnt[i] != SAT24)) cnt[i] <= cnt[i] + 24'd1;
      end
      if (auto_freeze && evt_frame_done) frozen <= 1'b1;
    end
  end

  always @(*) begin
    csr_rdata = 32'd0;
    case (csr_addr)
      crac_pkg::CSR_PERF_CTRL:        csr_rdata = {28'd0, frozen, auto_freeze, 1'b0, en};
      crac_pkg::CSR_PERF_RASTER_CYC:  csr_rdata = {8'd0, cnt[0]};
      crac_pkg::CSR_PERF_GEOM_CYC:    csr_rdata = {8'd0, cnt[1]};
      crac_pkg::CSR_PERF_TEX_STALL:   csr_rdata = {8'd0, cnt[2]};
      crac_pkg::CSR_PERF_SHADER_BUSY: csr_rdata = {8'd0, cnt[3]};
      crac_pkg::CSR_PERF_LINK_P0:     csr_rdata = {8'd0, cnt[4]};
      crac_pkg::CSR_PERF_LINK_P1:     csr_rdata = {8'd0, cnt[5]};
      crac_pkg::CSR_PERF_LINK_P2:     csr_rdata = {8'd0, cnt[6]};
      crac_pkg::CSR_PERF_LINK_P3:     csr_rdata = {8'd0, cnt[7]};
      crac_pkg::CSR_PERF_LINK_P4:     csr_rdata = {8'd0, cnt[8]};
      default:                        csr_rdata = 32'd0;
    endcase
  end

  logic unused;
  assign unused = ^{csr_wdata[31:3]};
endmodule
`default_nettype wire
