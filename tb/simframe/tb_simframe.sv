// tb_simframe.sv: simulation top for frame capture + golden checking.
// crac_core (GPU only, no boot FSM / geometry) + QSPI memories. The host side of the CSR bus
// is this testbench: it parses a scene file and pushes raster records through RASTER_PUSH with
// CTRL.scene_owner = 1, then
//   backdoor: dumps the finished back buffer from the memory model array (fb_dump.svh)
//   scanout:  waits for the buffer swap and captures +FRAMES VGA frames (vga_capture.sv)
//   both:     both of the above
//
// Memory models (`define TIMING_MODEL or not):
//   With Icarus 12 + -DTIMING_MODEL: APS6404L timing model (third_party/psram_model qspi_pmod) + W25Q128
//   Without it (for Verilator 5.020): zero-delay sim/verilator/qspi_fake.sv (Verilator can't run the timing model)
//
// Scene file (+SCENE=), one item per line; '#' starts a comment line, blank lines are ignored:
//   x0 y0 x1 y1 x2 y2 color          flat triangle, palette index 0..15
//   gtri x0 y0 x1 y1 x2 y2 i0 i1 i2 pal_base ramp_log2 dither    Gouraud triangle, I = 0..255
//   clear c                          clear colour (palette index, default 0)
// Coordinates are in the 320x240 source frame, X = floor(x*16 + 0.5) in s11.4 (1/16 px).
// Records: Z test off, Z write off, no culling, draw in file order (checkpoint 0 decision 2);
// scripts/ref_raster.py builds exactly the same records.
//
// Plusargs: +SCENE=<file> +MODE=backdoor|scanout|both +FRAMES=N (scanout, default 1) +VERBOSE
//           +OUT=<dir> (default ".") +TIMEOUT_MS=<simulated ms> (default 200)
// Last line printed: "SIMFRAME DONE ..." or "SIMFRAME FAIL ...".
`timescale 1ns/1ps
`default_nettype none
`ifdef TIMING_MODEL
  `define FB_MEM pmod.ram_a.mem
`else
  `define FB_MEM u_a.mem
`endif
module tb_simframe #(
  parameter real    T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0,
  parameter integer DELAY_MODE = 0
);
  // ---------------------------------------------------------------- clocks and reset
  // 50 MHz core, 25.157 MHz pixel (the FPGA MMCM rate; tb/core, tb/vsim use the same).
  // Reset follows the RTL: asynchronous assert, release synchronized per domain (rst_sync).
  logic clk_core = 1'b0, clk_pix = 1'b0, rst_n = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;
  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  // ---------------------------------------------------------------- DUT
  logic        csr_req = 1'b0, csr_we = 1'b0, csr_gnt, csr_rvalid, mem_ready;
  logic [11:0] csr_addr = '0;
  logic [31:0] csr_wdata = '0, csr_rdata;
  logic        sck, hs_n, vs_n, de, frame_done, underrun;
  logic [2:0]  cs_n;
  logic [3:0]  sd_o, sd_oe, sd_i;
  logic [5:0]  rgb;
  logic [71:0] ids;

  crac_core #(.SCREENDOOR_EN(1'b1)) dut (.clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .csr_req, .csr_gnt, .csr_we, .csr_addr, .csr_wdata, .csr_rvalid, .csr_rdata, .irq(),
    .ext_req(), .ext_we(), .ext_addr(), .ext_wdata(), .ext_rdata(32'd0),
    .boot_done(1'b1), .boot_status(8'd0), .pad_btn(12'd0), .pad_present(1'b0),
    .boot_req_valid(1'b0), .boot_req_ready(), .boot_req_we(1'b0), .boot_req_addr(25'd0),
    .boot_req_len(8'd0), .boot_wdata(8'd0), .boot_wready(), .boot_rvalid(), .boot_mdone(),
    .boot_fcopy_req(), .boot_fcopy_ack(1'b0), .mem_ready,
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0), .p4_req_len(8'd0),
    .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(),
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun(underrun));

  // ---------------------------------------------------------------- memories
`ifdef TIMING_MODEL
  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1)) pmod (.sck, .cs_n, .sd_o, .sd_oe, .sd_i);
  w25q128 #(.QE(1'b1)) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));
  function automatic int model_errors(); return pmod.ram_a.err_total + pmod.ram_b.err_total; endfunction
`else
  logic [3:0] fo, foe, ao, aoe, bo, boe;
  qspi_fake #(.KIND(1), .AW(16)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(19)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(16)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);
  function automatic int model_errors(); return 0; endfunction
`endif

  `include "fb_dump.svh"
  int unsigned n_csr_calls = 0, n_csr_accepts = 0;
  bit verbose;
  initial verbose = $test$plusargs("VERBOSE");

  // ---------------------------------------------------------------- VGA capture
  logic cap_en = 1'b0;
  int   cap_frames, cap_errors;
  vga_capture #(.MAX_FRAMES(0), .FINISH_AT_MAX(1'b0)) u_cap (.clk(clk_pix), .rst_n(rst_pix_n), .enable(cap_en),
    .hs(hs_n), .vs(vs_n), .de, .rgb, .frames(cap_frames), .errors(cap_errors));

  // +VERBOSE: every raster FIFO write and pop (cross-checks the RASTER_PUSH handshake)
  always @(posedge clk_core) if (verbose && rst_core_n) begin
    if (dut.u_rfifo.wr_en && !dut.u_rfifo.full) $display("[tb_simframe %0t] rfifo push %h", $time, dut.u_rfifo.wdata);
    if (csr_req && csr_gnt) $display("[tb_simframe %0t] csr gnt addr %h data %h", $time, csr_addr, csr_wdata);
    if (dut.rf_pop && !dut.rf_empty)            $display("[tb_simframe %0t] rfifo pop  %h", $time, dut.rf_rdata);
  end

  int unsigned underruns = 0;
  always @(posedge clk_core) if (rst_core_n && underrun) underruns++;

  // ---------------------------------------------------------------- CSR host task
  // Drive on the falling edge. gnt is combinational in req, so it is read 1 ns after req is set
  // (reading it in the same time step returns a stale 0, the request then stays up for a second
  // accept window and the write lands twice: harmless for plain registers, but RASTER_PUSH
  // would get every word twice). Exactly one rising edge sees req && gnt.
  // RASTER_PUSH holds gnt low while the raster FIFO is full (crac_csr.sv:4).
  task automatic csr_write(input logic [11:0] a, input logic [31:0] d);
    n_csr_calls++;
    @(negedge clk_core); csr_req = 1'b1; csr_we = 1'b1; csr_addr = a; csr_wdata = d;
    #1;
    while (!csr_gnt) begin @(negedge clk_core); #1; end
    @(posedge clk_core);                              // accepted here
    @(negedge clk_core); csr_req = 1'b0;
    while (!csr_rvalid) @(negedge clk_core);
  endtask
  // Count accepted CSR writes: each csr_write must be exactly one accept (checked at the end).
  always @(posedge clk_core) if (rst_core_n && csr_req && csr_gnt) n_csr_accepts++;

  // ---------------------------------------------------------------- scene -> records
  function automatic logic [15:0] fx(input real v);    // s11.4, round half up
    return 16'($rtoi($floor(v * 16.0 + 0.5)));
  endfunction

  int ntri = 0, nwords = 0;
  real        x[3], y[3];      // current triangle (filled by the scene parser)
  logic [7:0] iv[3];
  task automatic push_tri(input logic [3:0] pal, input logic [1:0] ramp, input bit gouraud, input bit dither);
    // header: op=TRI [31:28], pal_base [27:24], ramp_log2 [23:22], gouraud [20], dither [17],
    // z_test = z_write = shader = cull_back = has_uv = 0, tri_id [11:0] = file order
    csr_write(crac_pkg::CSR_RASTER_PUSH, {4'd1, pal, ramp, 1'b0, gouraud, 2'b00, dither, 1'b0, 1'b0, 3'd0, 12'(ntri)});
    for (int k = 0; k < 3; k++) begin
      if (verbose) $display("[tb_simframe] tri %0d v%0d: x %f y %f -> XY %h, I %0d", ntri, k, x[k], y[k], {fx(y[k]), fx(x[k])}, iv[k]);
      csr_write(crac_pkg::CSR_RASTER_PUSH, {fx(y[k]), fx(x[k])});
      csr_write(crac_pkg::CSR_RASTER_PUSH, {16'd0, iv[k], 8'd0});     // Z = 0, I
    end
    ntri++; nwords += 7;
  endtask

  string scene, mode, out;
  // Icarus 12 needs a reg (not a string) for $fgets; Verilator 5.020 only parses a string line.
`ifdef VERILATOR
  string line, kw;
  `define LINE_CLEAR ""
  function automatic logic [7:0] first_char(input string w);
    return (w.len() > 0) ? w[0] : 8'd0;
  endfunction
`else
  reg [8*256-1:0] line, kw;                    // right-justified, zero-padded
  `define LINE_CLEAR 0
  function automatic logic [7:0] first_char(input reg [8*256-1:0] w);
    first_char = 8'd0;
    for (int b = 0; b < 256; b++) if (w[8*b +: 8] != 8'd0) first_char = w[8*b +: 8];
  endfunction
`endif
  int    fd_s, n, timeout_ms, nframes, nx, clear_c, lineno;
  int    c, i0, i1, i2, ramp, dith, sd_m, sd_p, sd_rc;
  bit    do_backdoor, do_scanout, got_done, have_sd;
  logic [31:0] sd_csr;
  logic [24:0] back_base;
  time   t_render0, t_render1;

  initial begin
    if (!$value$plusargs("SCENE=%s", scene)) begin $display("SIMFRAME FAIL no +SCENE="); $finish; end
    if (!$value$plusargs("MODE=%s", mode)) mode = "backdoor";
    if (!$value$plusargs("OUT=%s", out)) out = ".";
    if (!$value$plusargs("FRAMES=%d", nframes)) nframes = 1;
    if (!$value$plusargs("TIMEOUT_MS=%d", timeout_ms)) timeout_ms = 200;
    do_backdoor = (mode == "backdoor") || (mode == "both");
    do_scanout  = (mode == "scanout")  || (mode == "both");
    if (!do_backdoor && !do_scanout) begin $display("SIMFRAME FAIL bad +MODE=%s", mode); $finish; end
    fd_s = $fopen(scene, "r");
    if (fd_s == 0) begin $display("SIMFRAME FAIL cannot open %s", scene); $finish; end

    #200 rst_n = 1'b1;
    #1000;
    wait (mem_ready);
    $display("[tb_simframe %0t] mem_ready, ids %h", $time, ids);

    // first pass: clear colour and optional screendoor CSR (first line of each wins)
    clear_c = -1;
    have_sd = 1'b0;
    sd_csr  = 32'd0;
    while (!$feof(fd_s)) begin
      line = `LINE_CLEAR;
      n = $fgets(line, fd_s);
      if (n > 0) begin
        if (clear_c < 0 && $sscanf(line, "clear %d", c) == 1) clear_c = c;
        if (!have_sd) begin
          sd_rc = $sscanf(line, "screendoor 0x%x %d", sd_m, sd_p);
          if (sd_rc == 0) sd_rc = $sscanf(line, "screendoor 0X%x %d", sd_m, sd_p);
          if (sd_rc == 0) sd_rc = $sscanf(line, "screendoor %d %d", sd_m, sd_p);
          if (sd_rc == 2) begin
            sd_csr  = {11'd0, 1'b1, sd_p[3:0], sd_m[15:0]};
            have_sd = 1'b1;
          end else if (sd_rc == 1) begin
            sd_csr  = {11'd0, 1'b0, 4'd0, sd_m[15:0]};
            have_sd = 1'b1;
          end
        end
      end
    end
    if (clear_c < 0) clear_c = 0;
    $fclose(fd_s);
    fd_s = $fopen(scene, "r");

    if (have_sd) csr_write(crac_pkg::CSR_SCREENDOOR, sd_csr);

    // CTRL: run, scene_owner, scanout_en (scanout modes only), clear_color_en, clear_color,
    // clear_z_en = 0 (Z is not used), clear_z = 0xFF
    csr_write(crac_pkg::CSR_CTRL, 32'h00FF_0000 | (32'(clear_c & 15) << 12) | 32'h10
                                  | (do_scanout ? 32'h4 : 32'h0) | 32'h3);
    t_render0 = $time;

    lineno = 0;
    while (!$feof(fd_s)) begin
      line = `LINE_CLEAR;
      n = $fgets(line, fd_s);
      lineno++;
      kw = `LINE_CLEAR;
      if (n > 0) void'($sscanf(line, "%s", kw));
      if (first_char(kw) == 8'h00 || first_char(kw) == 8'h23 || kw == "clear" || kw == "screendoor") begin
        // blank, comment, clear, or screendoor line: nothing to push
      end else if (kw == "gtri") begin
        if ($sscanf(line, "gtri %f %f %f %f %f %f %d %d %d %d %d %d",
                    x[0], y[0], x[1], y[1], x[2], y[2], i0, i1, i2, c, ramp, dith) != 12) begin
          $display("SIMFRAME FAIL %s:%0d: bad gtri line: %s", scene, lineno, line); $finish;
        end
        iv[0] = 8'(i0); iv[1] = 8'(i1); iv[2] = 8'(i2);
        push_tri(4'(c), 2'(ramp), 1'b1, dith != 0);
      end else if ($sscanf(line, "%f %f %f %f %f %f %d", x[0], y[0], x[1], y[1], x[2], y[2], c) == 7) begin
        iv[0] = 8'd0; iv[1] = 8'd0; iv[2] = 8'd0;
        push_tri(4'(c), 2'd0, 1'b0, 1'b0);
      end else begin
        $display("SIMFRAME FAIL %s:%0d: cannot parse: %s", scene, lineno, line); $finish;
      end
    end
    $fclose(fd_s);
    csr_write(crac_pkg::CSR_RASTER_PUSH, {4'd2, 16'd0, 12'd1});   // END_FRAME, present
    $display("[tb_simframe %0t] pushed %0d triangles (%0d words + END_FRAME)", $time, ntri, nwords);

    wait (got_done);
    if (do_backdoor) begin
      fb_dump(back_base, $sformatf("%s/fb_000", out), nx);
      if (nx != 0) $display("[tb_simframe] ERROR: %0d X/Z pixels in the framebuffer", nx);
      $display("[tb_simframe %0t] backdoor dump %s/fb_000.ppm (base %h)", $time, out, back_base);
    end
    if (do_scanout) begin
      // the finished buffer becomes the front at the next vsync; capture from the vsync after that
      wait (dut.front == (back_base == 25'h10000));
      $display("[tb_simframe %0t] buffers swapped, capturing %0d frame(s)", $time, nframes);
      cap_en = 1'b1;
      wait (cap_frames >= nframes);
    end
    finish_run();
  end

  always @(posedge clk_core) if (frame_done && !got_done) begin
    back_base = dut.front ? 25'h00000 : 25'h10000;      // tb/vsim: back = front ? FB0 : FB1
    t_render1 = $time;
    got_done  = 1'b1;
    $display("[tb_simframe %0t] frame_done: render %0d ns, raster %0d core cycles",
             $time, t_render1 - t_render0, dut.u_raster.cyc);
  end
  initial got_done = 1'b0;

  task automatic finish_run();
    int errs;
    errs = cap_errors + model_errors() + (do_backdoor ? nx : 0) + int'(underruns != 0 && do_scanout)
         + int'(n_csr_calls != n_csr_accepts);
    if (n_csr_calls != n_csr_accepts)
      $display("[tb_simframe] ERROR: %0d csr_write calls but %0d bus accepts", n_csr_calls, n_csr_accepts);
    $display("SIMFRAME %s mode=%s tris=%0d render_ns=%0d frames=%0d capture_errors=%0d model_errors=%0d x_pixels=%0d underrun_cycles=%0d",
             errs == 0 ? "DONE" : "FAIL", mode, ntri, t_render1 - t_render0, cap_frames, cap_errors,
             model_errors(), do_backdoor ? nx : 0, underruns);
    $finish;
  endtask

  initial begin
    int t;
    if (!$value$plusargs("TIMEOUT_MS=%d", t)) t = 200;
    repeat (t) #1_000_000;
    $display("SIMFRAME FAIL TIMEOUT after %0d ms simulated (got_done=%0d, frames=%0d)", t, got_done, cap_frames);
    $finish;
  end
endmodule
`default_nettype wire
