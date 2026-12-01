// tb_top_raster.sv: Verilator simulation testbench for fpga/basys3/top_raster.sv.
// Connects zero-delay QSPI fakes to Pmod JB[7:0] and captures VGA output via vga_capture.
// Plusargs:
//   +SCENE_ID=<0..7>   initial SW[2:0] scene (default 0)
//   +SWITCH_TO=<0..7>  optional second scene after first frame completes
//   +OUT=<dir>         output directory for frame_%03d.ppm (passed to vga_capture)
`timescale 1ns/1ps
`default_nettype none
module tb_top_raster;
  logic       clk = 1'b0;
  always #5 clk = ~clk;  // 100 MHz

  logic       btnC = 1'b1;
  logic [8:0] sw   = 9'd0;
  logic [7:0] led;
  wire  [7:0] JB;
  logic [3:0] vgaRed, vgaGreen, vgaBlue;
  logic       Hsync, Vsync;

  top_raster #(.F_CORE_MHZ(50), .T_PU_US(2)) dut (
    .clk, .btnC, .sw, .led, .JB, .vgaRed, .vgaGreen, .vgaBlue, .Hsync, .Vsync);

  // ---------------- QSPI fakes on JB[7:0] = {CS2, CS1, SD3, SD2, SCK, SD1, SD0, CS0}
  logic [3:0] d_f, d_a, d_b, oe_f, oe_a, oe_b;
  assign JB[1]  = oe_f[0] ? d_f[0] : (oe_a[0] ? d_a[0] : (oe_b[0] ? d_b[0] : 1'bz));
  assign JB[2]  = oe_f[1] ? d_f[1] : (oe_a[1] ? d_a[1] : (oe_b[1] ? d_b[1] : 1'bz));
  assign JB[4]  = oe_f[2] ? d_f[2] : (oe_a[2] ? d_a[2] : (oe_b[2] ? d_b[2] : 1'bz));
  assign JB[5]  = oe_f[3] ? d_f[3] : (oe_a[3] ? d_a[3] : (oe_b[3] ? d_b[3] : 1'bz));
  wire [3:0] sd_to_fake = {JB[5], JB[4], JB[2], JB[1]};

  qspi_fake #(.KIND(1), .AW(19), .QE(1'b0)) u_flash (
    .clk(dut.clk_core), .sck(JB[3]), .cs_n(JB[0]), .din(sd_to_fake), .dout(d_f), .doe(oe_f));
  qspi_fake #(.KIND(0), .AW(19)) u_ram_a (
    .clk(dut.clk_core), .sck(JB[3]), .cs_n(JB[6]), .din(sd_to_fake), .dout(d_a), .doe(oe_a));
  qspi_fake #(.KIND(0), .AW(19)) u_ram_b (
    .clk(dut.clk_core), .sck(JB[3]), .cs_n(JB[7]), .din(sd_to_fake), .dout(d_b), .doe(oe_b));

  // ---------------- VGA capture monitor
  logic cap_en = 1'b0;
  int   cap_frames, cap_errors;
  vga_capture #(.MAX_FRAMES(0), .FINISH_AT_MAX(1'b0)) u_cap (
    .clk(dut.clk_pix), .rst_n(dut.rst_pix_n), .enable(cap_en),
    .hs(Hsync), .vs(Vsync), .de(dut.vga_de),
    .rgb({vgaRed[3:2], vgaGreen[3:2], vgaBlue[3:2]}),
    .frames(cap_frames), .errors(cap_errors));

  int scene_id, switch_to, has_switch;
  initial begin
    if (!$value$plusargs("SCENE_ID=%d", scene_id)) scene_id = 0;
    has_switch = $value$plusargs("SWITCH_TO=%d", switch_to);
    sw[2:0] = scene_id[2:0];

    repeat (20) @(posedge clk);
    btnC = 1'b0;

    // Wait for initial render + swap complete (led[1] = scene_done, led[2] = mem_ready, led[3] = ram_a_ok)
    wait (led[1] === 1'b1);
    if (!led[2] || !led[3]) begin
      $display("TOP_RASTER FAIL: mem_ready=%b ram_a_ok=%b", led[2], led[3]);
      $fatal(1);
    end

    cap_en = 1'b1;
    wait (u_cap.capturing === 1'b1);
    cap_en = 1'b0;
    wait (cap_frames == 1);

    if (has_switch) begin
      @(posedge clk);
      sw[2:0] = switch_to[2:0];
      wait (led[1] === 1'b0);
      wait (led[1] === 1'b1);
      cap_en = 1'b1;
      wait (u_cap.capturing === 1'b1);
      cap_en = 1'b0;
      wait (cap_frames == 2);
    end

    $display("TOP_RASTER DONE  scene=%0d switch=%0d frames=%0d errors=%0d underrun=%0b",
             scene_id, has_switch ? switch_to : -1, cap_frames, cap_errors, led[4]);
    if (cap_errors != 0 || led[4]) $fatal(1);
    $finish;
  end

  initial begin
    #120_000_000;
    $display("TOP_RASTER TIMEOUT  led=%b cap_frames=%0d", led, cap_frames);
    $fatal(1);
  end
endmodule
`default_nettype wire
