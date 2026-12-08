// ovl_port_mux.sv: P0 request mux between scanout_dma (main) and ovl_dma (overlay), core domain.
// The overlay request is presented (osel) only when the main DMA is not requesting and the main
// occupancy (FIFO level + bytes in flight) is above both wm and 48 B; the decision is registered.
// A 1-entry tag records the owner of the accepted request and routes rvalid/done back to it
// (mem_port_split accepts one request at a time, so at most one is outstanding on P0).
`default_nettype none
module ovl_port_mux (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic [6:0]  f_level,       // main scanout FIFO write level
  input  wire logic [6:0]  wm,
  // Main (scanout_dma)
  input  wire logic        main_req_valid,
  output logic             main_req_ready,
  input  wire logic        main_req_we,
  input  wire logic [24:0] main_req_addr,
  input  wire logic [7:0]  main_req_len,
  output logic             main_rvalid,
  output logic             main_done,
  // Overlay (ovl_dma)
  input  wire logic        ovl_want,
  input  wire logic [24:0] ovl_addr,
  input  wire logic [7:0]  ovl_len,
  output logic             ovl_acc,
  output logic             ovl_rvalid,
  output logic             ovl_done,
  // P0 port
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  input  wire logic        rvalid,
  input  wire logic        done
);
  logic osel, tag_ovl, gate, acc;
  logic [7:0] m_left;     // main bytes accepted on P0 and not yet returned
  logic [7:0] m_occ;      // main FIFO level + main bytes in flight (= scanout_dma occupancy)
  assign m_occ = {1'b0, f_level} + m_left;

  // Gate on main occupancy, not on the arrived level alone: P0 has strict priority and a P0 burst
  // in flight blocks every other port, so an overlay request queued behind a main (or overlay)
  // burst is granted at its done; the main then waits <= 96 + 96 + 36 clk from occupancy >= 49 B.
  // With P0 idle the worst main wait is raster burst + overlay + first byte (160 + 96 + 36 clk).
  assign gate = !osel && ovl_want && !main_req_valid
             && (m_occ > {1'b0, wm}) && (m_occ >= 8'd48);
  assign acc  = req_valid && req_ready;

  assign req_valid      = osel || main_req_valid;
  assign req_we         = osel ? 1'b0 : main_req_we;
  assign req_addr       = osel ? ovl_addr : main_req_addr;
  assign req_len        = osel ? ovl_len  : main_req_len;
  assign main_req_ready = !osel && req_ready;
  assign ovl_acc        = osel && req_ready;

  assign main_rvalid = rvalid && !tag_ovl;
  assign main_done   = done   && !tag_ovl;
  assign ovl_rvalid  = rvalid && tag_ovl;
  assign ovl_done    = done   && tag_ovl;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      osel <= 1'b0; tag_ovl <= 1'b0; m_left <= '0;
    end else begin
      if (ovl_acc)   osel <= 1'b0;
      else if (gate) osel <= 1'b1;
      if (acc) tag_ovl <= osel;    // owner of the accepted request (accept at done wins)
      if (acc && !osel)     m_left <= {1'b0, main_req_len[6:0]} + 8'd1;
      else if (main_rvalid) m_left <= m_left - 8'd1;
    end

`ifndef SYNTHESIS
  /* verilator lint_off SYNCASYNCNET */
  logic osel_d;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) osel_d <= 1'b0; else osel_d <= osel;
  always @(posedge clk)
    if (rst_n && osel && !osel_d && main_req_valid)
      $fatal(1, "ovl_port_mux: overlay request raised while the main DMA is requesting");
  /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
