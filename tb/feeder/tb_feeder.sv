// tri_feeder + mem_fake; a randomly-paced drain of the raster FIFO side. Each END_FRAME
// appends the frame's tri_id to frames.txt.
`timescale 1ns/1ps
`default_nettype none
module tb_feeder #(parameter WORDS = "bake.mem") (
  input wire logic rst_n, input wire logic en, pause, step, next_anim, restart);
  logic clk = 1'b0;
  always #10 clk = ~clk;
  logic req_valid, req_ready, rvalid, done, push, wready;
  logic [24:0] req_addr;
  logic [7:0] req_len, rdata;
  logic [31:0] push_data;
  logic [3:0] count;
  mem_fake #(.SIZE(1 << 16), .BASE(25'h104_0000), .JITTER(4)) mem (.clk, .rst_n, .req_valid, .req_ready,
    .req_we(1'b0), .req_addr, .req_len, .wdata(8'd0), .wready, .rdata, .rvalid, .done);
  initial $readmemh(WORDS, mem.mem);
  tri_feeder dut (.clk, .rst_n, .en, .feed_base(25'h104_0000), .pause, .step, .next_anim, .restart,
    .rf_free(4'd8 - count), .push, .push_data, .req_valid, .req_ready, .req_addr, .req_len,
    .rdata, .rvalid, .done);
  // 8-word FIFO model drained at a random rate
  logic [31:0] lfsr = 32'hACE1;
  always @(posedge clk) begin
    lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
    if (!rst_n) count <= 0;
    else count <= count + (push ? 1 : 0) - ((count != 0 && lfsr[2:0] == 0) ? 1 : 0);
    if (rst_n && push && count == 8 && !(lfsr[2:0] == 0)) $fatal(1, "feeder pushed into a full FIFO");
  end
  integer fd, nframes = 0;
  logic [11:0] last_id;
  initial fd = $fopen("frames.txt", "w");
  always @(posedge clk) if (push) begin
    if (push_data[31:28] == 4'd1) last_id <= push_data[11:0];
    if (push_data[31:28] == 4'd2) begin $fwrite(fd, "%0d\n", last_id); $fflush(fd); nframes <= nframes + 1; end
  end
endmodule
`default_nettype wire
