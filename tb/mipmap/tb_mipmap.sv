// tb_mipmap.sv: raster_top (UV + TEX) -> tex_fetch -> texture mem_fake, with MIPMAP_EN and mip_cfg
// as parameters. Framebuffer/Z traffic goes to a fast mem_fake preloaded with FB = 0, Z = 0xFF
// (hardware clears off, they dominate sim time); every texture burst is logged to
// texreqs.log ("addr len") and counted, so the bench can compare PSRAM texel traffic.
`timescale 1ns/1ps
`default_nettype none
module tb_mipmap #(
  parameter        WORDS = "words.mem",
  parameter int    NWORDS = 1,
  parameter        TEX_FILE = "tex.mem",
  parameter logic [255:0] SHPROG = '0,
  parameter int    SHLEN = 0,
  parameter bit    MIPMAP_EN = 1'b1,
  parameter logic [5:0] MIP_CFG = 6'd0,
  parameter bit    TEX_CACHE_EN = 1'b0,
  parameter bit    TILED = 1'b0,
  parameter logic [24:0] TEX_BASE = 25'h104_0000,
  parameter int    JITTER = 0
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
  logic tex_frame_clear, tex_req_valid, tex_resp_valid, tex_busy;
  logic [7:0] tex_u, tex_v;
  logic [1:0] tex_lod;
  logic [3:0] tex_data;
  integer nframe = 0;

  raster_top #(.UV_EN(1'b1), .TEX_EN(1'b1), .MIPMAP_EN(MIPMAP_EN)) dut (
    .clk, .rst_n, .run(1'b1), .swap_ack, .frame_done, .busy, .at_hdr(), .dbg_sh_active(), .cycles,
    .shader_prog(SHPROG), .shader_len(6'(SHLEN)), .frame_num(8'(nframe)),
    .back_base(front ? 25'h100_0000 : 25'h101_0000), .z_base(25'h102_0000),
    .clear_color_en(1'b0), .clear_z_en(1'b0), .clear_color(4'd0), .clear_z(8'hFF),
    .bayer2_en(1'b0), .tex_jitter_en(1'b0), .sd_cfg(21'd0), .mip_cfg(MIP_CFG),
    .rf_valid, .rf_data(rom[rp < NWORDS ? rp : 0]), .rf_ready,
    .tex_frame_clear, .tex_req_valid, .tex_u, .tex_v, .tex_lod, .tex_resp_valid, .tex_data,
    .req_valid, .req_ready, .req_we, .req_addr, .req_len, .wdata, .wready, .rdata, .rvalid, .done);

  mem_fake #(.JITTER(JITTER)) mem (.clk, .rst_n, .req_valid, .req_ready, .req_we, .req_addr,
    .req_len, .wdata, .wready, .rdata, .rvalid, .done);
  // Hardware clears are off (they dominate sim time): preload FB0/FB1 = 0 and Z = 0xFF instead
  initial begin
    for (int i = 32'h00000; i < 32'h20000; i++) mem.mem[i] = 8'h00;
    for (int i = 32'h20000; i < 32'h40000; i++) mem.mem[i] = 8'hFF;
  end

  logic        m_req_valid, m_req_ready, m_rvalid, m_done;
  logic [24:0] m_req_addr;
  logic [7:0]  m_req_len, m_rdata;

  tex_fetch #(.TEX_CACHE_EN(TEX_CACHE_EN), .MIPMAP_EN(MIPMAP_EN)) u_tex (
    .clk, .rst_n, .frame_clear(tex_frame_clear), .tiled_en(TILED),
    .req_valid(tex_req_valid), .tex_base(TEX_BASE), .req_u(tex_u), .req_v(tex_v), .req_lod(tex_lod),
    .resp_valid(tex_resp_valid), .texel_data(tex_data), .busy(tex_busy),
    .m_req_valid, .m_req_ready, .m_req_addr, .m_req_len,
    .m_rvalid, .m_rdata, .m_done);

  mem_fake #(.SIZE(1 << 16), .BASE(TEX_BASE), .LAT(2), .BYTE_CYC(1), .JITTER(JITTER)) tmem (
    .clk, .rst_n, .req_valid(m_req_valid), .req_ready(m_req_ready), .req_we(1'b0),
    .req_addr(m_req_addr), .req_len(m_req_len), .wdata(8'd0), .wready(),
    .rdata(m_rdata), .rvalid(m_rvalid), .done(m_done));
  initial $readmemh(TEX_FILE, tmem.mem);

  // Texture traffic and LOD statistics (per run; frame 0 only is used by the bench)
  logic [31:0] tex_bursts, tex_bytes, tex_px;
  logic [31:0] lod_px0, lod_px1, lod_px2, lod_px3;
  integer tlog;
  initial tlog = $fopen("texreqs.log", "w");
  always @(posedge clk) begin
    if (!rst_n) begin
      tex_bursts <= 32'd0; tex_bytes <= 32'd0; tex_px <= 32'd0;
      lod_px0 <= 32'd0; lod_px1 <= 32'd0; lod_px2 <= 32'd0; lod_px3 <= 32'd0;
    end else begin
      if (m_req_valid && m_req_ready) begin
        tex_bursts <= tex_bursts + 32'd1;
        tex_bytes  <= tex_bytes + 32'(m_req_len) + 32'd1;
        $fwrite(tlog, "%07x %0d\n", m_req_addr, m_req_len);
        $fflush(tlog);
      end
      if (tex_req_valid) begin
        tex_px <= tex_px + 32'd1;
        case (tex_lod)
          2'd0: lod_px0 <= lod_px0 + 32'd1;
          2'd1: lod_px1 <= lod_px1 + 32'd1;
          2'd2: lod_px2 <= lod_px2 + 32'd1;
          default: lod_px3 <= lod_px3 + 32'd1;
        endcase
      end
    end
  end

  always @(posedge clk) begin
    swap_ack <= 1'b0;
    if (frame_done) begin
      if (front) $writememh($sformatf("frame_%0d.mem", nframe), mem.mem, 32'h00000, 32'h0EFFF);
      else       $writememh($sformatf("frame_%0d.mem", nframe), mem.mem, 32'h10000, 32'h1EFFF);
      $display("frame %0d done, %0d cycles, tex px %0d bursts %0d bytes %0d lod %0d/%0d/%0d/%0d",
               nframe, cycles, tex_px, tex_bursts, tex_bytes, lod_px0, lod_px1, lod_px2, lod_px3);
      nframe = nframe + 1;
      front <= ~front;
      swap_ack <= 1'b1;
    end
  end
endmodule
`default_nettype wire
