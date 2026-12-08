// ovl_dma.sv: core-domain overlay row fetch for the overlay plane (display_top, OVERLAY_EN).
// Starts one clock after frame_evt (the shadow inputs update on frame_evt) and fetches n_rows rows of RB = 40*OVL_BPP bytes (128 B stride)
// in 16 B bursts into the overlay async FIFO; OVL_REPLAY=0 fetches every row twice (one per VGA
// line). Requests outstanding at frame_evt are aborted (bytes dropped), the same as scanout_dma.
// The DMA stops at the start of the pixel-side drain window so no byte leaks into the next frame.
`default_nettype none
module ovl_dma #(
  parameter int  OVL_BPP    = 2,
  parameter bit  OVL_REPLAY = 1'b1,
  parameter int  DEPTH      = 64,
  localparam int AW         = $clog2(DEPTH)
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        frame_evt,
  input  wire logic        drain,         // pixel-domain drain window, synchronised
  input  wire logic        cfg_en,        // frame shadow: en && scan_en
  input  wire logic [24:7] cfg_base,      // frame shadow, stable while running
  input  wire logic [7:0]  cfg_nrows,     // frame shadow, already clamped to 240 - y0
  input  wire logic [AW:0] fifo_level,
  output logic             fifo_wr_en,
  output logic [7:0]       fifo_wdata,
  output logic             want,
  output logic [24:0]      addr,
  output logic [7:0]       len,
  input  wire logic        acc,
  input  wire logic        rvalid,
  input  wire logic [7:0]  rdata,
  input  wire logic        done,
  output logic             running
);
  localparam int RB       = 40 * OVL_BPP;
  localparam int NCH      = (RB + 15) / 16;
  localparam int LAST_LEN = RB - 16 * (NCH - 1);

  logic [7:0]  row;
  logic [2:0]  chunk;
  logic        pass, drain_d, start;
  logic [6:0]  inflight;
  logic [1:0]  n_open, n_abort;

  logic       last_chunk, last_pass;
  logic [4:0] n;
  assign last_chunk = (chunk == 3'(NCH - 1));
  assign last_pass  = OVL_REPLAY ? 1'b1 : pass;
  assign n          = last_chunk ? 5'(LAST_LEN) : 5'd16;

  logic issue, push;
  assign issue = running && !want && (n_abort == 2'd0) && !drain
              && ({{(7 - AW){1'b0}}, fifo_level} + {1'b0, inflight} + 8'd16 <= 8'(DEPTH));
  assign push       = rvalid && (n_abort == 2'd0);
  assign fifo_wr_en = push;
  assign fifo_wdata = rdata;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      running <= 1'b0; want <= 1'b0; addr <= '0; len <= '0;
      row <= '0; chunk <= '0; pass <= 1'b0; drain_d <= 1'b0; start <= 1'b0;
      inflight <= '0; n_open <= '0; n_abort <= '0;
    end else begin
      drain_d <= drain;
      start   <= frame_evt;
      if (acc) want <= 1'b0;

      n_open <= n_open + {1'b0, issue && !frame_evt} - {1'b0, done};

      if (frame_evt) begin
        running  <= 1'b0;
        row      <= '0;
        chunk    <= '0;
        pass     <= 1'b0;
        inflight <= '0;
        n_abort  <= n_open - {1'b0, done};
      end else begin
        if (done && n_abort != 2'd0) n_abort <= n_abort - 1'b1;
        inflight <= inflight + (issue ? {2'b0, n} : 7'd0) - {6'd0, push};
        if (start)                  running <= cfg_en && (cfg_nrows != 8'd0);
        else if (drain && !drain_d) running <= 1'b0;
        if (issue) begin
          want <= 1'b1;
          addr <= {cfg_base + {10'd0, row}, chunk, 4'b0000};
          len  <= {3'd0, n - 5'd1};
          if (last_chunk) begin
            chunk <= '0;
            if (!last_pass) begin
              pass <= 1'b1;
            end else begin
              pass <= 1'b0;
              if (row == cfg_nrows - 8'd1) running <= 1'b0;
              else row <= row + 8'd1;
            end
          end else begin
            chunk <= chunk + 3'd1;
          end
        end
      end
    end

`ifndef SYNTHESIS
  /* verilator lint_off SYNCASYNCNET */
  always @(posedge clk)
    if (rst_n && fifo_wr_en && (fifo_level == (AW + 1)'(DEPTH)))
      $fatal(1, "ovl_dma: push into a full overlay FIFO (request rule violated)");
  /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
