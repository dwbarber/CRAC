// geom_engine + mem_fake (model at TRI_DEFAULT) + a randomly drained 8-word raster FIFO.
// pads.mem[f] = {present, buttons[11:0]} is what the pad shows while frame f is set up.
// Every pushed word goes to words.txt.
`timescale 1ns/1ps
`default_nettype none
module tb_geom #(parameter MODEL = "model.mem", parameter PADS = "pads.mem") (
  input wire logic rst_n, input wire logic en,
  input wire logic reg_wr, input wire logic [3:0] reg_idx, input wire logic [31:0] reg_wdata);
  logic clk = 1'b0;
  always #10 clk = ~clk;
  logic req_valid, req_ready, rvalid, done, push, wready, busy;
  logic [24:0] req_addr;
  logic [7:0] req_len, rdata;
  logic [31:0] push_data, reg_rdata;
  logic [3:0] count;
  logic [12:0] pads [0:255];
  integer nframes = 0;
  initial $readmemh(PADS, pads);
  mem_fake #(.SIZE(1 << 16), .BASE(25'h104_0000), .JITTER(5)) mem (.clk, .rst_n, .req_valid, .req_ready,
    .req_we(1'b0), .req_addr, .req_len, .wdata(8'd0), .wready, .rdata, .rvalid, .done);
  initial $readmemh(MODEL, mem.mem);
  logic obj_done;
  geom_engine dut (.clk, .rst_n, .en, .busy,
    .obj_en(1'b0), .obj_ext_ctrl(1'b0), .obj_start(1'b0), .obj_frame_begin(1'b0), .obj_emit_eof(1'b0),
    .obj_done(obj_done), .obj_model_base(25'd0), .obj_ntri(12'd0), .obj_visible(1'b0),
    .obj_pad_en(1'b0), .obj_spin_en(1'b0), .obj_gouraud_ovr(1'b0), .obj_textured(1'b0), .obj_pal_ovr(1'b0),
    .obj_pal_offset(8'd0), .obj_pos_x(16'sd0), .obj_pos_y(16'sd0), .obj_pos_z(16'sd0),
    .obj_scale(16'd256), .obj_ax(8'd0), .obj_ay(8'd0), .obj_sp_ax(8'd0), .obj_sp_ay(8'd0),
    .reg_wr, .reg_idx, .reg_wdata, .reg_rdata,
    .pad_btn(pads[nframes][11:0]), .pad_present(pads[nframes][12]),
    .rf_full(count == 4'd8), .push, .push_data, .req_valid, .req_ready, .req_addr, .req_len,
    .rdata, .rvalid, .done);
  logic [31:0] lfsr = 32'hBEEF;
  always @(posedge clk) begin
    lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
    if (!rst_n) count <= 0;
    else count <= count + (push ? 1 : 0) - ((count != 0 && lfsr[1:0] == 0) ? 1 : 0);
    if (rst_n && push && count == 8) $fatal(1, "geom pushed into a full FIFO");
  end
  integer fd;
  initial fd = $fopen("words.txt", "w");
  integer rem = 0;                 // words left in the current record (record-aware framing)
  always @(posedge clk) if (push) begin
    $fwrite(fd, "%08x\n", push_data); $fflush(fd);
    if (rem != 0) rem <= rem - 1;
    else if (push_data[31:28] == 4'd1) rem <= 6;
    else if (push_data[31:28] == 4'd2) nframes <= nframes + 1;
  end
  // sin_rom check port
  logic [7:0] sa;
  logic signed [15:0] ss;
  sin_rom u_sin (.a(sa), .s(ss));
endmodule
`default_nettype wire
