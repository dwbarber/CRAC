// raster_top + mem_fake + word ROM feeding the raster FIFO + automatic buffer swaps.
// After each frame_done the back buffer is written to frame_<n>.mem (and optionally z_<n>.mem).
`timescale 1ns/1ps
`default_nettype none
module tb_raster #(
  parameter        WORDS = "words.mem",
  parameter int    NWORDS = 1,
  parameter int    JITTER = 0,
  parameter bit    CLR_C = 1'b1,
  parameter bit    CLR_Z = 1'b1,
  parameter logic [255:0] SHPROG = '0,
  parameter int    SHLEN = 0,
  parameter bit    UV_EN = 1'b0,
  parameter bit    BAYER2_EN = 1'b0,
  parameter bit    TEX_JITTER_EN = 1'b0,
  parameter bit    SCREENDOOR_EN = 1'b0,
  parameter logic [20:0] SD_CFG = 21'd0,
  parameter bit    TEX_RESP = 1'b0,                 // ideal 1-cycle texel ROM (TEX_FILE) on the raster tex port
  parameter        TEX_FILE = "tex.mem",
  parameter bit    DUMP_Z = 1'b0,
  parameter bit    TEX_EN = 1'b0,                   // raster_top TEX_EN + tex_fetch + texture memory
  parameter        TEXFILE = "tex.mem",
  parameter int    TEX_OFF = 0                      // texture byte offset inside the texture memory
) (input wire logic rst_n);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  logic [31:0] rom [0:NWORDS-1];
  initial $readmemh(WORDS, rom);
  integer rp = 0;
  logic rf_valid, rf_ready;
  assign rf_valid = (rp < NWORDS);
  always @(posedge clk) if (rst_n && rf_valid && rf_ready) rp <= rp + 1;

  logic front = 1'b0, swap_ack = 1'b0, frame_done, busy;
  logic [31:0] cycles;
  logic req_valid, req_ready, req_we, wready, rvalid, done;
  logic [24:0] req_addr;
  logic [7:0] req_len, wdata, rdata;
  logic tex_req_valid, tex_resp_valid;
  logic [7:0] tex_u, tex_v;
  logic [3:0] tex_data;
  logic [31:0] tex_req_cnt;

  generate if (TEX_RESP) begin : g_texrom
    logic [7:0] tex_rom [0:32767];
    initial $readmemh(TEX_FILE, tex_rom);
    logic [7:0] tb_byte;
    always @(posedge clk) begin
      tex_resp_valid <= 1'b0;
      if (!rst_n) begin
        tex_data <= 4'd0;
        tex_req_cnt <= 32'd0;
      end else if (tex_req_valid) begin
        tex_req_cnt <= tex_req_cnt + 32'd1;
        tb_byte = tex_rom[{tex_v, tex_u[7:1]}];
        tex_data <= tex_u[0] ? tb_byte[7:4] : tb_byte[3:0];
        tex_resp_valid <= 1'b1;
      end
    end
  end else begin : g_notexrom
    assign tex_resp_valid = 1'b0;
    assign tex_data = 4'd0;
    assign tex_req_cnt = 32'd0;
  end endgenerate

  integer nframe = 0;
  // Parameters are overridden only when set, so the default case also instantiates a synthesized
  // netlist (no parameters) for the gate-level tests
`define RT_PORTS (.clk, .rst_n, .run(1'b1), .swap_ack, .frame_done, .busy, .at_hdr(), .dbg_sh_active(), .cycles, \
  .shader_prog(SHPROG), .shader_len(6'(SHLEN)), .frame_num(8'(nframe)), \
  .back_base(front ? 25'h100_0000 : 25'h101_0000), .z_base(25'h102_0000), \
  .clear_color_en(CLR_C), .clear_z_en(CLR_Z), .clear_color(4'd0), .clear_z(8'hFF), \
  .bayer2_en(BAYER2_EN), .tex_jitter_en(TEX_JITTER_EN), .sd_cfg(SD_CFG), .mip_cfg(6'd0), \
  .rf_valid, .rf_data(rom[rp < NWORDS ? rp : 0]), .rf_ready, \
  .tex_frame_clear(), .tex_req_valid, .tex_u, .tex_v, .tex_lod(), .tex_resp_valid, .tex_data, \
  .req_valid, .req_ready, .req_we, .req_addr, .req_len, .wdata, .wready, .rdata, .rvalid, .done);
  generate if (TEX_EN) begin : g_tex
    logic        tfc, treq, tresp, tm_valid, tm_ready, tm_rvalid, tm_done;
    logic [7:0]  tu, tv, tm_len, tm_rdata, tm_wdata_unused;
    logic [3:0]  tdata;
    logic [24:0] tm_addr;
    logic        tm_wready_unused;
    raster_top #(.UV_EN(1'b1), .TEX_EN(1'b1), .SCREENDOOR_EN(SCREENDOOR_EN)) dut (.clk, .rst_n, .run(1'b1), .swap_ack, .frame_done, .busy,
      .at_hdr(), .cycles, .shader_prog(SHPROG), .shader_len(6'(SHLEN)), .frame_num(8'(nframe)),
      .back_base(front ? 25'h100_0000 : 25'h101_0000), .z_base(25'h102_0000),
      .clear_color_en(CLR_C), .clear_z_en(CLR_Z), .clear_color(4'd0), .clear_z(8'hFF),
      .bayer2_en(BAYER2_EN), .tex_jitter_en(TEX_JITTER_EN), .sd_cfg(SD_CFG),
      .rf_valid, .rf_data(rom[rp < NWORDS ? rp : 0]), .rf_ready,
      .tex_frame_clear(tfc), .tex_req_valid(treq), .tex_u(tu), .tex_v(tv), .tex_lod(), .tex_resp_valid(tresp), .tex_data(tdata),
      .req_valid, .req_ready, .req_we, .req_addr, .req_len, .wdata, .wready, .rdata, .rvalid, .done);
    tex_fetch u_tex (.clk, .rst_n, .frame_clear(tfc), .tiled_en(1'b0), .req_valid(treq), .tex_base(25'h180_0000 + 25'(TEX_OFF)),
      .req_u(tu), .req_v(tv), .req_lod(2'd0), .resp_valid(tresp), .texel_data(tdata), .busy(),
      .m_req_valid(tm_valid), .m_req_ready(tm_ready), .m_req_addr(tm_addr), .m_req_len(tm_len),
      .m_rvalid(tm_rvalid), .m_rdata(tm_rdata), .m_done(tm_done));
    assign tm_wdata_unused = 8'd0;
    mem_fake #(.SIZE(1 << 16), .BASE(25'h180_0000), .LAT(4), .BYTE_CYC(1), .JITTER(JITTER)) texmem (.clk, .rst_n,
      .req_valid(tm_valid), .req_ready(tm_ready), .req_we(1'b0), .req_addr(tm_addr), .req_len(tm_len),
      .wdata(tm_wdata_unused), .wready(tm_wready_unused), .rdata(tm_rdata), .rvalid(tm_rvalid), .done(tm_done));
    initial $readmemh(TEXFILE, texmem.mem);
  end else if (UV_EN || SCREENDOOR_EN || TEX_RESP) begin : g_param
    raster_top #(.UV_EN(UV_EN), .TEX_EN(TEX_RESP), .SCREENDOOR_EN(SCREENDOOR_EN)) dut `RT_PORTS
  end else begin : g_rt
    raster_top dut `RT_PORTS
  end endgenerate
`undef RT_PORTS

  mem_fake #(.JITTER(JITTER)) mem (.clk, .rst_n, .req_valid, .req_ready, .req_we, .req_addr,
    .req_len, .wdata, .wready, .rdata, .rvalid, .done);

  string fname, zname;
  always @(posedge clk) begin
    swap_ack <= 1'b0;
    if (frame_done) begin
      fname = $sformatf("frame_%0d.mem", nframe);
      if (front) $writememh(fname, mem.mem, 32'h00000, 32'h0EFFF);
      else       $writememh(fname, mem.mem, 32'h10000, 32'h1EFFF);
      if (DUMP_Z) begin
        zname = $sformatf("z_%0d.mem", nframe);
        $writememh(zname, mem.mem, 32'h20000, 32'h3DFFF);
      end
      $display("frame %0d done, %0d cycles, tex_reqs %0d", nframe, cycles, tex_req_cnt);
      nframe = nframe + 1;
      front <= ~front;
      swap_ack <= 1'b1;
    end
  end
endmodule
`default_nettype wire
