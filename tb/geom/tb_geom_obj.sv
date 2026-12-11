// tb_geom_obj.sv: testbench wrapping obj_reg_block + geom_engine for B1a verification
// (mid-frame shadow write latched only at vsync_latch, per-object pos/scale, Stage A parity).
`timescale 1ns/1ps
`default_nettype none
module tb_geom_obj #(parameter MODEL = "model.mem") (
  input wire logic        rst_n,
  input wire logic        en,
  input wire logic        obj_en,
  input wire logic        vsync_latch,
  input wire logic        obj_wr,
  input wire logic [2:0]  obj_idx,
  input wire logic [31:0] obj_wdata,
  input wire logic        g_wr,
  input wire logic [3:0]  g_idx,
  input wire logic [31:0] g_wdata
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  logic req_valid, req_ready, rvalid, done, push, wready, busy, obj_done;
  logic [24:0] req_addr;
  logic [7:0]  req_len, rdata;
  logic [31:0] push_data, reg_rdata, obj_csr_rdata;
  logic [3:0]  count;
  integer nframes = 0;

  mem_fake #(.SIZE(1 << 16), .BASE(25'h104_0000), .JITTER(3)) mem (.clk, .rst_n, .req_valid, .req_ready,
    .req_we(1'b0), .req_addr, .req_len, .wdata(8'd0), .wready, .rdata, .rvalid, .done);
  initial $readmemh(MODEL, mem.mem);

  logic [24:0]      obj_model_base, obj_tex_base;
  logic [11:0]      obj_ntri;
  logic             obj_visible, obj_pad_en, obj_spin_en, obj_gouraud_ovr, obj_textured, obj_pal_ovr;
  logic [7:0]       obj_pal_offset, obj_ax, obj_ay, obj_az, obj_sp_ax, obj_sp_ay, obj_sp_az, obj_shader_sel;
  logic signed [15:0] obj_pos_x, obj_pos_y, obj_pos_z;
  logic [15:0]      obj_scale;

  obj_reg_block u_blk (
    .clk, .rst_n,
    .csr_wr(obj_wr), .csr_idx(obj_idx), .csr_wdata(obj_wdata), .csr_rdata(obj_csr_rdata),
    .vsync_latch, .walker_en(1'b0), .walk_wr(1'b0), .walk_idx(3'd0), .walk_wdata(32'd0),
    .obj_model_base, .obj_ntri, .obj_visible, .obj_pad_en, .obj_spin_en,
    .obj_gouraud_ovr, .obj_textured, .obj_pal_ovr, .obj_pal_offset,
    .obj_pos_x, .obj_pos_y, .obj_pos_z, .obj_scale,
    .obj_ax, .obj_ay, .obj_az, .obj_sp_ax, .obj_sp_ay, .obj_sp_az,
    .obj_tex_base, .obj_shader_sel
  );

  geom_engine dut (
    .clk, .rst_n, .en, .busy,
    .obj_en, .obj_ext_ctrl(1'b0), .obj_start(1'b0), .obj_frame_begin(1'b1), .obj_emit_eof(1'b1),
    .obj_done,
    .obj_model_base, .obj_ntri, .obj_visible, .obj_pad_en, .obj_spin_en,
    .obj_gouraud_ovr, .obj_textured, .obj_pal_ovr, .obj_pal_offset,
    .obj_pos_x, .obj_pos_y, .obj_pos_z, .obj_scale,
    .obj_ax, .obj_ay, .obj_sp_ax, .obj_sp_ay,
    .reg_wr(g_wr), .reg_idx(g_idx), .reg_wdata(g_wdata), .reg_rdata,
    .pad_btn(12'd0), .pad_present(1'b0),
    .rf_full(count == 4'd8), .push, .push_data,
    .req_valid, .req_ready, .req_addr, .req_len, .rdata, .rvalid, .done
  );

  logic [31:0] lfsr = 32'hCAFE;
  always @(posedge clk) begin
    lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
    if (!rst_n) count <= 0;
    else count <= count + (push ? 1 : 0) - ((count != 0 && lfsr[1:0] == 0) ? 1 : 0);
  end

  integer fd;
  initial fd = $fopen("words.txt", "w");
  always @(posedge clk) if (push) begin
    $fwrite(fd, "%08x\n", push_data); $fflush(fd);
    if (push_data == 32'h2000_0001) nframes <= nframes + 1;
  end
endmodule
`default_nettype wire
