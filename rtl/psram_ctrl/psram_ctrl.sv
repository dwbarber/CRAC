// psram_ctrl.sv: 5-port memory arbiter, per-port tCEM/page burst splitter, init sequencer, and QPI PHY.
// P0 has strict top priority; P1..P4 arbitrate round-robin per sub-burst.
// Optional PSRAM_BUS2_EN=1 adds a second independent QSPI PSRAM bus for RAM B (addr[24:23]==2'b11),
// allowing Bus 0 (scanout/raster on RAM A) and Bus 1 (models/textures/compute on RAM B) to run in parallel.
`default_nettype none
module psram_ctrl #(
  parameter int NP            = 5,
  parameter int F_CORE_MHZ    = 50,
  parameter int T_PU_US       = 160,
  parameter bit PSRAM_BUS2_EN = 1'b0
) (
  input  wire logic           clk,
  input  wire logic           rst_n,
  input  wire logic [3:0]     sck_div,
  input  wire logic [3:0]     sample_dly,
  input  wire logic [3:0]     cs_gap,
  input  wire logic [7:0]     burst_cap,
  input  wire logic           flash_quad,
  output logic [7:0]          cap_eff,
  input  wire logic [NP-1:0]      req_valid,
  output logic [NP-1:0]           req_ready,
  input  wire logic [NP-1:0]      req_we,
  input  wire logic [NP*25-1:0]   req_addr,
  input  wire logic [NP*8-1:0]    req_len,
  input  wire logic [NP*8-1:0]    wdata,
  output logic [NP-1:0]           wready,
  output logic [7:0]              rdata,
  output logic [7:0]              rdata1,
  output logic [NP-1:0]           rvalid,
  output logic [NP-1:0]           rvalid_bus1,
  output logic [NP-1:0]           done,
  input  wire logic           raw_go,
  input  wire logic [1:0]     raw_cs,
  input  wire logic [7:0]     raw_cmd,
  input  wire logic           raw_cmd_q, raw_addr_en, raw_addr_q, raw_mode_en, raw_data_q, raw_we,
  input  wire logic [23:0]    raw_addr,
  input  wire logic [7:0]     raw_mode,
  input  wire logic [3:0]     raw_dummy,
  input  wire logic [2:0]     raw_nbytes,
  input  wire logic [31:0]    raw_tx,
  output logic [31:0]         raw_rx,
  output logic                raw_busy,
  output logic                mem_ready,
  output logic [23:0]         flash_jedec,
  output logic [7:0]          flash_sr1,
  output logic [7:0]          flash_sr2,
  output logic [15:0]         ram_a_id,
  output logic [15:0]         ram_b_id,
  output logic                sck,
  output logic [2:0]          cs_n,
  output logic [3:0]          sd_o,
  output logic [3:0]          sd_oe,
  input  wire logic [3:0]     sd_i,
  output logic                sck1,
  output logic                cs1_n,
  output logic [3:0]          sd1_o,
  output logic [3:0]          sd1_oe,
  input  wire logic [3:0]     sd1_i,
  output logic [NP-1:0]       dbg_port_busy
);
  // tCEM <= 8 us burst length cap scaled by SCK divider
  logic [7:0] cap_max;
  always_comb begin
    case ((sck_div == 4'd0) ? 4'd1 : sck_div)
      4'd1, 4'd2: cap_max = 8'd32;     // 25 / 12.5 MHz
      4'd3:       cap_max = 8'd24;     // 8.3 MHz
      4'd4:       cap_max = 8'd16;
      4'd5:       cap_max = 8'd11;
      4'd6:       cap_max = 8'd8;
      4'd7:       cap_max = 8'd5;
      default:    cap_max = 8'd4;
    endcase
  end
  assign cap_eff = (burst_cap == 8'd0 || burst_cap > cap_max) ? cap_max : burst_cap;

  // Per-port burst splitters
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

  // Bus routing: when PSRAM_BUS2_EN=1, addr[24:23]==2'b11 (RAM B) goes to Bus 1
  logic [NP-1:0] is_bus1, s_valid0, s_valid1;
  always @(*) begin
    for (int k = 0; k < NP; k++) begin
      is_bus1[k]  = PSRAM_BUS2_EN && s_valid[k] && (s_addr[k*25 + 23 +: 2] == 2'b11);
      s_valid0[k] = s_valid[k] && !is_bus1[k];
      s_valid1[k] = is_bus1[k];
    end
  end

  // ------------------------------------------------------------------ Bus 0 (Flash + RAM A, or all when BUS2 off)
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

  logic        i_valid, i_addr_en, mem0_ready;
  logic [1:0]  i_cs;
  logic [7:0]  i_cmd;
  logic [8:0]  i_n;
  logic [15:0] ram_b0_id;
  mem_init #(.F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US)) u_init (
    .clk, .rst_n, .d_valid(i_valid), .d_ready(d_ready && !mem0_ready), .d_cs(i_cs), .d_cmd(i_cmd),
    .d_addr_en(i_addr_en), .d_nbytes(i_n), .rdata(phy_rdata), .rvalid(phy_rvalid && !mem0_ready),
    .done(phy_done && !mem0_ready), .mem_ready(mem0_ready), .flash_jedec, .flash_sr1, .flash_sr2,
    .ram_a_id, .ram_b_id(ram_b0_id));

  localparam logic [1:0] O_NONE = 2'd0, O_RAW = 2'd1, O_PORT = 2'd2;
  logic [1:0] owner;
  logic [2:0] own_port;
  logic       raw_pend;
  logic [2:0] raw_bcnt;

  // Bus 0 arbiter: P0 strict priority, P1..NP-1 round-robin
  logic [2:0] sel, rr_last;
  logic [3:0] cand4;
  logic       any;
  always @(*) begin
    sel = 3'd0; any = 1'b0; cand4 = 4'd0;
    for (int j = NP - 1; j >= 1; j--) begin
      cand4 = {1'b0, rr_last} + 4'(j);
      if (cand4 > 4'(NP - 1)) cand4 = cand4 - 4'(NP - 1);
      if (s_valid0[cand4[2:0]]) begin sel = cand4[2:0]; any = 1'b1; end
    end
    if (s_valid0[0]) begin sel = 3'd0; any = 1'b1; end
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

  always @(*) begin
    d_valid = grant_raw || grant_port || (!mem0_ready && i_valid);
    d_cs = 2'd0; d_cmd = 8'h00; d_cmd_q = 1'b0; d_addr_en = 1'b0; d_addr = '0; d_addr_q = 1'b0;
    d_mode_en = 1'b0; d_mode = 8'h00; d_dummy = 4'd0; d_data_q = 1'b0; d_we = 1'b0; d_nbytes = 9'd0;
    if (!mem0_ready) begin
      d_cs = i_cs; d_cmd = i_cmd; d_addr_en = i_addr_en; d_nbytes = i_n;
    end else if (raw_pend) begin
      d_cs = raw_cs; d_cmd = raw_cmd; d_cmd_q = raw_cmd_q; d_addr_en = raw_addr_en; d_addr = raw_addr;
      d_addr_q = raw_addr_q; d_mode_en = raw_mode_en; d_mode = raw_mode; d_dummy = raw_dummy;
      d_data_q = raw_data_q; d_we = raw_we; d_nbytes = {6'd0, raw_nbytes};
    end else if (a_addr[24]) begin                              // PSRAM: QPI EBh read / 38h write
      d_cs = a_addr[23] ? 2'd2 : 2'd1;
      d_cmd = a_we ? 8'h38 : 8'hEB; d_cmd_q = 1'b1;
      d_addr_en = 1'b1; d_addr = {1'b0, a_addr[22:0]}; d_addr_q = 1'b1;
      d_dummy = a_we ? 4'd0 : 4'd6; d_data_q = 1'b1; d_we = a_we;
      d_nbytes = {1'b0, a_len} + 9'd1;
    end else begin                                              // Flash: quad EBh or 1-bit 0Bh read
      d_cs = 2'd0; d_addr_en = 1'b1; d_addr = a_addr[23:0]; d_nbytes = {1'b0, a_len} + 9'd1;
      if (flash_quad) begin
        d_cmd = 8'hEB; d_addr_q = 1'b1; d_mode_en = 1'b1; d_mode = 8'h00; d_dummy = 4'd4; d_data_q = 1'b1;
      end else begin
        d_cmd = 8'h0B; d_dummy = 4'd8;
      end
    end
  end

  logic [NP-1:0] s_ready0, wready0, rvalid0, s_done0, port_busy0;
  always @(*) begin
    s_ready0 = '0;
    if (grant_port && d_ready) s_ready0[sel] = 1'b1;
    wready0 = '0; rvalid0 = '0; s_done0 = '0; port_busy0 = '0;
    if (owner == O_PORT) begin
      wready0[own_port]    = w_take;
      rvalid0[own_port]    = phy_rvalid;
      s_done0[own_port]    = phy_done;
      port_busy0[own_port] = 1'b1;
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

  // ------------------------------------------------------------------ Bus 1 (optional dedicated RAM B bus)
  logic          mem1_ready;
  logic [15:0]   ram_b1_id;
  logic [NP-1:0] s_ready1, wready1, rvalid1, s_done1, port_busy1;

  generate if (PSRAM_BUS2_EN) begin : g_bus2
    localparam int PU1_CYC = T_PU_US * F_CORE_MHZ;

    logic        d1_valid, d1_ready, d1_cmd_q, d1_addr_en, d1_addr_q, d1_data_q, d1_we;
    logic [7:0]  d1_cmd, phy1_wdata, phy1_rdata;
    logic [23:0] d1_addr;
    logic [3:0]  d1_dummy;
    logic [8:0]  d1_nbytes;
    logic        w1_take, phy1_rvalid, phy1_done;
    logic [2:0]  cs1_bus;

    qpi_phy u_phy1 (.clk, .rst_n, .sck_div, .sample_dly, .cs_gap,
      .d_valid(d1_valid), .d_ready(d1_ready), .d_cs(2'd0), .d_cmd(d1_cmd), .d_cmd_q(d1_cmd_q),
      .d_addr_en(d1_addr_en), .d_addr(d1_addr), .d_addr_q(d1_addr_q),
      .d_mode_en(1'b0), .d_mode(8'h00), .d_dummy(d1_dummy), .d_data_q(d1_data_q),
      .d_we(d1_we), .d_nbytes(d1_nbytes), .wdata(phy1_wdata), .w_take(w1_take),
      .rdata(phy1_rdata), .rvalid(phy1_rvalid), .done(phy1_done),
      .sck(sck1), .cs_n(cs1_bus), .sd_o(sd1_o), .sd_oe(sd1_oe), .sd_i(sd1_i));
    assign cs1_n  = cs1_bus[0];
    assign rdata1 = phy1_rdata;

    // Bus 1 APS6404L init: wait >=150us -> 66h -> 99h -> 9Fh (2B ID) -> 35h (QPI)
    logic [1:0]  i1_step;
    logic [23:0] i1_wcnt;
    logic        i1_wait, i1_flight;
    logic [7:0]  i1_cmd;
    logic        i1_addr_en, i1_last;
    logic [8:0]  i1_n;
    always @(*) begin
      i1_cmd = 8'h66; i1_addr_en = 1'b0; i1_n = 9'd0; i1_last = 1'b0;
      case (i1_step)
        2'd0: i1_cmd = 8'h66;
        2'd1: i1_cmd = 8'h99;
        2'd2: begin i1_cmd = 8'h9F; i1_addr_en = 1'b1; i1_n = 9'd2; end
        default: begin i1_cmd = 8'h35; i1_last = 1'b1; end
      endcase
    end
    logic i1_valid;
    assign i1_valid = rst_n && !mem1_ready && !i1_wait && !i1_flight;

    always_ff @(posedge clk or negedge rst_n)
      if (!rst_n) begin
        i1_step <= 2'd0; i1_wcnt <= 24'(PU1_CYC); i1_wait <= 1'b1; i1_flight <= 1'b0;
        mem1_ready <= 1'b0; ram_b1_id <= 16'd0;
      end else begin
        if (i1_wait) begin
          if (i1_wcnt == 24'd0) i1_wait <= 1'b0;
          else i1_wcnt <= i1_wcnt - 24'd1;
        end
        if (i1_valid && d1_ready) i1_flight <= 1'b1;
        if (i1_flight && phy1_rvalid && (i1_step == 2'd2))
          ram_b1_id <= {ram_b1_id[7:0], phy1_rdata};
        if (i1_flight && phy1_done) begin
          i1_flight <= 1'b0;
          if (i1_last) mem1_ready <= 1'b1;
          else i1_step <= i1_step + 2'd1;
        end
      end

    // Bus 1 round-robin arbiter across ports targeting RAM B
    logic       own1_busy;
    logic [2:0] own1_port, sel1, rr1_last;
    logic [3:0] cand1;
    logic       any1;
    always @(*) begin
      sel1 = 3'd0; any1 = 1'b0; cand1 = 4'd0;
      for (int j = NP; j >= 1; j--) begin
        cand1 = {1'b0, rr1_last} + 4'(j);
        if (cand1 >= 4'(NP)) cand1 = cand1 - 4'(NP);
        if (s_valid1[cand1[2:0]]) begin sel1 = cand1[2:0]; any1 = 1'b1; end
      end
    end

    logic        a1_we;
    logic [24:0] a1_addr;
    logic [7:0]  a1_len;
    assign a1_we   = s_we[sel1];
    assign a1_addr = s_addr[sel1*25 +: 25];
    assign a1_len  = s_len[sel1*8 +: 8];

    logic grant1;
    assign grant1 = mem_ready && !own1_busy && any1;

    always @(*) begin
      d1_valid = grant1 || (!mem1_ready && i1_valid);
      d1_cmd = 8'h00; d1_cmd_q = 1'b0; d1_addr_en = 1'b0; d1_addr = 24'd0;
      d1_addr_q = 1'b0; d1_dummy = 4'd0; d1_data_q = 1'b0; d1_we = 1'b0; d1_nbytes = 9'd0;
      if (!mem1_ready) begin
        d1_cmd = i1_cmd; d1_addr_en = i1_addr_en; d1_nbytes = i1_n;
      end else begin
        d1_cmd = a1_we ? 8'h38 : 8'hEB; d1_cmd_q = 1'b1;
        d1_addr_en = 1'b1; d1_addr = {1'b0, a1_addr[22:0]}; d1_addr_q = 1'b1;
        d1_dummy = a1_we ? 4'd0 : 4'd6; d1_data_q = 1'b1; d1_we = a1_we;
        d1_nbytes = {1'b0, a1_len} + 9'd1;
      end
    end

    always @(*) begin
      s_ready1 = '0;
      if (grant1 && d1_ready) s_ready1[sel1] = 1'b1;
      wready1 = '0; rvalid1 = '0; s_done1 = '0; port_busy1 = '0;
      if (own1_busy) begin
        wready1[own1_port]    = w1_take;
        rvalid1[own1_port]    = phy1_rvalid;
        s_done1[own1_port]    = phy1_done;
        port_busy1[own1_port] = 1'b1;
      end
      phy1_wdata = wdata[own1_port*8 +: 8];
    end

    always_ff @(posedge clk or negedge rst_n)
      if (!rst_n) begin
        own1_busy <= 1'b0; own1_port <= 3'd0; rr1_last <= 3'd0;
      end else begin
        if (grant1 && d1_ready) begin
          own1_busy <= 1'b1; own1_port <= sel1; rr1_last <= sel1;
        end
        if (phy1_done && own1_busy) own1_busy <= 1'b0;
      end

    logic unused_b1;
    assign unused_b1 = ^{cs1_bus[2:1], a1_addr[24:23], ram_b0_id};
  end else begin : g_nobus2
    assign sck1       = 1'b0;
    assign cs1_n      = 1'b1;
    assign sd1_o      = 4'd0;
    assign sd1_oe     = 4'd0;
    assign rdata1     = 8'd0;
    assign mem1_ready = 1'b1;
    assign ram_b1_id  = ram_b0_id;
    assign s_ready1   = '0;
    assign wready1    = '0;
    assign rvalid1    = '0;
    assign s_done1    = '0;
    assign port_busy1 = '0;
    logic unused_nob2;
    assign unused_nob2 = ^{sd1_i, s_valid1};
  end endgenerate

  assign mem_ready     = mem0_ready && mem1_ready;
  assign ram_b_id      = PSRAM_BUS2_EN ? ram_b1_id : ram_b0_id;
  assign s_ready       = s_ready0 | s_ready1;
  assign wready        = wready0 | wready1;
  assign rvalid        = rvalid0 | rvalid1;
  assign rvalid_bus1   = rvalid1;
  assign s_done        = s_done0 | s_done1;
  assign dbg_port_busy = port_busy0 | port_busy1;

`ifndef SYNTHESIS
  /* verilator lint_off SYNCASYNCNET */
  always @(posedge clk)
    if (rst_n && grant_port && d_ready && a_we && !a_addr[24])
      $fatal(1, "psram_ctrl: write to flash space %h (unsupported)", a_addr);
  /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
