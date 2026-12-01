// psram_ctrl.sv: 5-port memory arbiter, per-port tCEM/page burst splitters, and QPI PHY wrapper.
// P0 (scanout) has strict top priority; P1..P4 arbitrate round-robin per sub-burst; mem_init and raw CSR descriptors preempt until idle.
`default_nettype none
module psram_ctrl #(
  parameter int NP         = 5,
  parameter int F_CORE_MHZ = 50,
  parameter int T_PU_US    = 160
) (
  input  wire logic           clk,
  input  wire logic           rst_n,
  // config (CSR)
  input  wire logic [3:0]     sck_div,
  input  wire logic [3:0]     sample_dly,
  input  wire logic [3:0]     cs_gap,
  input  wire logic [7:0]     burst_cap,
  input  wire logic           flash_quad,
  output logic [7:0]          cap_eff,
  // ports (flattened, port i at [i*W +: W])
  input  wire logic [NP-1:0]      req_valid,
  output logic [NP-1:0]           req_ready,
  input  wire logic [NP-1:0]      req_we,
  input  wire logic [NP*25-1:0]   req_addr,
  input  wire logic [NP*8-1:0]    req_len,
  input  wire logic [NP*8-1:0]    wdata,
  output logic [NP-1:0]           wready,      // pulse: byte on wdata[i] taken
  output logic [7:0]              rdata,       // shared
  output logic [NP-1:0]           rvalid,
  output logic [NP-1:0]           done,
  // raw debug descriptor (CSR RAW_*)
  input  wire logic           raw_go,
  input  wire logic [1:0]     raw_cs,
  input  wire logic [7:0]     raw_cmd,
  input  wire logic           raw_cmd_q, raw_addr_en, raw_addr_q, raw_mode_en, raw_data_q, raw_we,
  input  wire logic [23:0]    raw_addr,
  input  wire logic [7:0]     raw_mode,
  input  wire logic [3:0]     raw_dummy,
  input  wire logic [2:0]     raw_nbytes,      // 0..4
  input  wire logic [31:0]    raw_tx,          // byte 0 = [7:0]
  output logic [31:0]         raw_rx,
  output logic                raw_busy,
  // power-up results
  output logic                mem_ready,
  output logic [23:0]         flash_jedec,
  output logic [7:0]          flash_sr1,
  output logic [7:0]          flash_sr2,
  output logic [15:0]         ram_a_id,
  output logic [15:0]         ram_b_id,
  // pins
  output logic                sck,
  output logic [2:0]          cs_n,
  output logic [3:0]          sd_o,
  output logic [3:0]          sd_oe,
  input  wire logic [3:0]     sd_i
);
  // ------------------------------------------------------------ cap_eff (50 MHz core, tCEM < 8 us)
  // CE# low = (16 + 2n) SCK + PHY overhead must remain under 8 us.
  logic [7:0] cap_max;
  always_comb begin
    case ((sck_div == 4'd0) ? 4'd1 : sck_div)
      4'd1, 4'd2: cap_max = 8'd32;     // 25 / 12.5 MHz
      4'd3:       cap_max = 8'd24;     // 8.3 MHz
      4'd4:       cap_max = 8'd16;
      4'd5:       cap_max = 8'd11;
      4'd6:       cap_max = 8'd8;
      4'd7:       cap_max = 8'd5;
      default:    cap_max = 8'd4;      // 8+ (CSR clamps SCK_DIV to <= 8)
    endcase
  end
  assign cap_eff = (burst_cap == 8'd0 || burst_cap > cap_max) ? cap_max : burst_cap;

  // ------------------------------------------------------------ splitters
  logic [NP-1:0]     s_valid, s_ready, s_we, s_done;
  logic [NP*25-1:0]  s_addr;
  logic [NP*8-1:0]   s_len;
  genvar gi;
  generate for (gi = 0; gi < NP; gi++) begin : g_split
    mem_port_split u_split (
      .clk, .rst_n, .cap_eff,
      .c_req_valid(req_valid[gi]), .c_req_ready(req_ready[gi]), .c_req_we(req_we[gi]),
      .c_req_addr(req_addr[gi*25 +: 25]), .c_req_len(req_len[gi*8 +: 8]), .c_done(done[gi]),
      .s_req_valid(s_valid[gi]), .s_req_ready(s_ready[gi]), .s_req_we(s_we[gi]),
      .s_req_addr(s_addr[gi*25 +: 25]), .s_req_len(s_len[gi*8 +: 8]), .s_done(s_done[gi]));
  end endgenerate

  // ------------------------------------------------------------ PHY + source mux
  logic        d_valid, d_ready, d_cmd_q, d_addr_en, d_addr_q, d_mode_en, d_data_q, d_we;
  logic [1:0]  d_cs;
  logic [7:0]  d_cmd, d_mode, phy_wdata, phy_rdata;
  logic [23:0] d_addr;
  logic [3:0]  d_dummy;
  logic [8:0]  d_nbytes;
  logic        w_take, phy_rvalid, phy_done;

  qpi_phy u_phy (.clk, .rst_n, .sck_div, .sample_dly, .cs_gap,
    .d_valid, .d_ready, .d_cs, .d_cmd, .d_cmd_q, .d_addr_en, .d_addr, .d_addr_q, .d_mode_en, .d_mode,
    .d_dummy, .d_data_q, .d_we, .d_nbytes, .wdata(phy_wdata), .w_take, .rdata(phy_rdata),
    .rvalid(phy_rvalid), .done(phy_done), .sck, .cs_n, .sd_o, .sd_oe, .sd_i);

  // mem_init
  logic       i_valid, i_addr_en;
  logic [1:0] i_cs;
  logic [7:0] i_cmd;
  logic [8:0] i_n;
  mem_init #(.F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US)) u_init (
    .clk, .rst_n, .d_valid(i_valid), .d_ready(d_ready && !mem_ready), .d_cs(i_cs), .d_cmd(i_cmd),
    .d_addr_en(i_addr_en), .d_nbytes(i_n), .rdata(phy_rdata), .rvalid(phy_rvalid && !mem_ready),
    .done(phy_done && !mem_ready), .mem_ready, .flash_jedec, .flash_sr1, .flash_sr2, .ram_a_id, .ram_b_id);

  // owner of the PHY transaction in progress
  localparam logic [1:0] O_NONE = 2'd0, O_RAW = 2'd1, O_PORT = 2'd2;
  logic [1:0] owner;
  logic [2:0] own_port;
  logic       raw_pend;
  logic [2:0] raw_bcnt;

  // arbiter: P0 first, then round-robin over P1..NP-1 starting after the last one granted
  logic [2:0] sel, rr_last;
  logic [3:0] cand4;
  logic       any;
  always @(*) begin
    sel = 3'd0; any = 1'b0; cand4 = 4'd0;
    // scan j = NP-1 .. 1 so the nearest port after rr_last is the last (winning) assignment.
    // The loop runs on every path (a loop inside only one branch infers a latch on j in Yosys).
    for (int j = NP - 1; j >= 1; j--) begin
      cand4 = {1'b0, rr_last} + 4'(j);                   // 4 bits: rr_last + j reaches 8
      if (cand4 > 4'(NP - 1)) cand4 = cand4 - 4'(NP - 1);
      if (s_valid[cand4[2:0]]) begin sel = cand4[2:0]; any = 1'b1; end
    end
    if (s_valid[0]) begin sel = 3'd0; any = 1'b1; end   // P0 (scanout) always wins
  end
  logic        a_we;
  logic [24:0] a_addr;
  logic [7:0]  a_len;
  assign a_we   = s_we[sel];
  assign a_addr = s_addr[sel*25 +: 25];
  assign a_len  = s_len[sel*8 +: 8];

  logic grant_raw, grant_port;
  assign grant_raw  = mem_ready && owner == O_NONE && raw_pend;
  assign grant_port = mem_ready && owner == O_NONE && !raw_pend && any;

  always @(*) begin   // not always_comb: Icarus 12 constant-select limitation
    // defaults: arbiter-built descriptor
    d_valid = grant_raw || grant_port || (!mem_ready && i_valid);
    d_cs = 2'd0; d_cmd = 8'h00; d_cmd_q = 1'b0; d_addr_en = 1'b0; d_addr = '0; d_addr_q = 1'b0;
    d_mode_en = 1'b0; d_mode = 8'h00; d_dummy = 4'd0; d_data_q = 1'b0; d_we = 1'b0; d_nbytes = 9'd0;
    if (!mem_ready) begin
      d_cs = i_cs; d_cmd = i_cmd; d_addr_en = i_addr_en; d_nbytes = i_n;
    end else if (raw_pend) begin
      d_cs = raw_cs; d_cmd = raw_cmd; d_cmd_q = raw_cmd_q; d_addr_en = raw_addr_en; d_addr = raw_addr;
      d_addr_q = raw_addr_q; d_mode_en = raw_mode_en; d_mode = raw_mode; d_dummy = raw_dummy;
      d_data_q = raw_data_q; d_we = raw_we; d_nbytes = {6'd0, raw_nbytes};
    end else if (a_addr[24]) begin                              // PSRAM: QPI EBh / 38h
      d_cs = a_addr[23] ? 2'd2 : 2'd1;
      d_cmd = a_we ? 8'h38 : 8'hEB; d_cmd_q = 1'b1;
      d_addr_en = 1'b1; d_addr = {1'b0, a_addr[22:0]}; d_addr_q = 1'b1;
      d_dummy = a_we ? 4'd0 : 4'd6; d_data_q = 1'b1; d_we = a_we;
      d_nbytes = {1'b0, a_len} + 9'd1;
    end else begin                                              // flash read
      d_cs = 2'd0; d_addr_en = 1'b1; d_addr = a_addr[23:0]; d_nbytes = {1'b0, a_len} + 9'd1;
      if (flash_quad) begin
        d_cmd = 8'hEB; d_addr_q = 1'b1; d_mode_en = 1'b1; d_mode = 8'h00; d_dummy = 4'd4; d_data_q = 1'b1;
      end else begin
        d_cmd = 8'h0B; d_dummy = 4'd8;
      end
    end
  end

  // routing (always @(*): Icarus 12 constant-select limitation)
  always @(*) begin
    s_ready = '0;
    if (grant_port && d_ready) s_ready[sel] = 1'b1;
    wready = '0; rvalid = '0; s_done = '0;
    if (owner == O_PORT) begin
      wready[own_port] = w_take;
      rvalid[own_port] = phy_rvalid;
      s_done[own_port] = phy_done;
    end
    phy_wdata = (owner == O_RAW) ? raw_tx[raw_bcnt*8 +: 8] : wdata[own_port*8 +: 8];
  end
  assign rdata    = phy_rdata;
  assign raw_busy = raw_pend || owner == O_RAW;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      owner <= O_NONE; own_port <= '0; raw_pend <= 1'b0; raw_bcnt <= '0; raw_rx <= '0; rr_last <= 3'd1;
    end else begin
      if (raw_go && !raw_busy) begin raw_pend <= 1'b1; raw_rx <= '0; end
      if (grant_raw && d_ready)  begin owner <= O_RAW;  raw_pend <= 1'b0; raw_bcnt <= '0; end
      if (grant_port && d_ready) begin
        owner <= O_PORT; own_port <= sel;
        if (sel != 3'd0) rr_last <= sel;
      end
      if (owner == O_RAW) begin
        if (w_take) raw_bcnt <= raw_bcnt + 1'b1;
        if (phy_rvalid) begin raw_rx[raw_bcnt*8 +: 8] <= phy_rdata; raw_bcnt <= raw_bcnt + 1'b1; end
      end
      if (phy_done && owner != O_NONE) owner <= O_NONE;
    end

`ifndef SYNTHESIS
  /* verilator lint_off SYNCASYNCNET */
  always @(posedge clk)
    if (rst_n && grant_port && d_ready && a_we && !a_addr[24])
      $fatal(1, "psram_ctrl: write to flash space %h (unsupported)", a_addr);
  /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
