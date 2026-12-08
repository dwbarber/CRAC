// tb_near_clip.sv: testbench for geom_engine near-plane clipping (Stage A + Stage B textured + feature-off).
`timescale 1ns/1ps
`default_nettype none
module tb_near_clip #(
  parameter bit NEAR_CLIP_EN = 1'b1,
  parameter     MODEL        = "model.mem",
  parameter     PADS         = "pads.mem"
) (
  input  wire logic               rst_n,
  input  wire logic               en,
  input  wire logic               reg_wr,
  input  wire logic [3:0]         reg_idx,
  input  wire logic [31:0]        reg_wdata,
  output logic      [31:0]        reg_rdata,
  input  wire logic               obj_en,
  input  wire logic               obj_textured,
  input  wire logic [11:0]        obj_ntri,
  input  wire logic               obj_visible,
  input  wire logic               obj_pad_en,
  input  wire logic               obj_spin_en,
  input  wire logic               obj_gouraud_ovr,
  input  wire logic               obj_pal_ovr,
  input  wire logic [7:0]         obj_pal_offset,
  input  wire logic signed [15:0] obj_pos_x,
  input  wire logic signed [15:0] obj_pos_y,
  input  wire logic signed [15:0] obj_pos_z,
  input  wire logic [15:0]        obj_scale,
  input  wire logic [7:0]         obj_ax,
  input  wire logic [7:0]         obj_ay,
  input  wire logic [7:0]         obj_sp_ax,
  input  wire logic [7:0]         obj_sp_ay
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  logic        req_valid, req_ready, rvalid, done, push, wready, busy, obj_done;
  logic [24:0] req_addr;
  logic [7:0]  req_len, rdata;
  logic [31:0] push_data;
  logic [3:0]  count;
  logic [12:0] pads [0:255];
  integer      nframes = 0;

  initial $readmemh(PADS, pads);

  mem_fake #(.SIZE(1 << 16), .BASE(25'h104_0000), .JITTER(3)) mem (
    .clk, .rst_n, .req_valid, .req_ready,
    .req_we(1'b0), .req_addr, .req_len, .wdata(8'd0), .wready, .rdata, .rvalid, .done
  );
  initial $readmemh(MODEL, mem.mem);

  geom_engine #(.NEAR_CLIP_EN(NEAR_CLIP_EN)) dut (
    .clk, .rst_n, .en, .busy,
    .obj_en, .obj_ext_ctrl(1'b0), .obj_start(1'b0), .obj_frame_begin(1'b1), .obj_emit_eof(1'b1),
    .obj_done, .obj_model_base(25'h104_0000), .obj_ntri, .obj_visible,
    .obj_pad_en, .obj_spin_en, .obj_gouraud_ovr, .obj_textured, .obj_pal_ovr, .obj_pal_offset,
    .obj_pos_x, .obj_pos_y, .obj_pos_z, .obj_scale,
    .obj_ax, .obj_ay, .obj_sp_ax, .obj_sp_ay,
    .reg_wr, .reg_idx, .reg_wdata, .reg_rdata,
    .pad_btn(pads[nframes][11:0]), .pad_present(pads[nframes][12]),
    .rf_full(count == 4'd8), .push, .push_data,
    .req_valid, .req_ready, .req_addr, .req_len, .rdata, .rvalid, .done
  );

  logic [31:0] lfsr = 32'hCAFE_BABE;
  always @(posedge clk) begin
    lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
    if (!rst_n) count <= 4'd0;
    else count <= count + (push ? 4'd1 : 4'd0) - ((count != 4'd0 && lfsr[1:0] == 2'd0) ? 4'd1 : 4'd0);
    if (rst_n && push && count == 4'd8) $fatal(1, "geom pushed into a full FIFO");
  end

  integer fd;
  initial fd = $fopen("words.txt", "w");
  integer rem = 0;
  always @(posedge clk) if (push) begin
    $fwrite(fd, "%08x\n", push_data);
    $fflush(fd);
    if (rem != 0) rem <= rem - 1;
    else if (push_data[31:28] == 4'd1) rem <= push_data[21] ? 9 : 6;
    else if (push_data[31:28] == 4'd2) nframes <= nframes + 1;
  end
endmodule
`default_nettype wire
