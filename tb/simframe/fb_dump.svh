// fb_dump.svh: back-door framebuffer dump. Included inside
// tb_simframe. Reads the 320x240 4 bpp colour buffer straight out of the memory model's array
// (`FB_MEM = the APS6404L timing model's pmod.ram_a.mem with Icarus, or qspi_fake u_a.mem with
// the zero-delay fakes; no model change needed) and writes:
//   <name>.ppm  P6, 320x240, palette index -> RGB222 (crac_pkg::PALETTE_DEFAULT) -> 2-bit x 85
//   <name>.idx  320*240 raw palette indices, one hex digit per pixel, one row per line
// Layout: crac_mem_pkg::fb_addr (256 B row stride, even x = low nibble).
// Returns the number of X/Z nibbles found (they are written as index 0).

function automatic logic [5:0] fbd_rgb222(input logic [3:0] idx);
  logic [95:0] pal;
  pal = crac_pkg::PALETTE_DEFAULT;
  return pal[6 * idx +: 6];
endfunction

task automatic fb_dump(input logic [24:0] base, input string name, output int nx);
  int fd, fi;
  logic [7:0] b;
  logic [3:0] idx;
  logic [5:0] c;
  nx = 0;
  fd = $fopen({name, ".ppm"}, "wb");
  fi = $fopen({name, ".idx"}, "w");
  $fwrite(fd, "P6\n%0d %0d\n255\n", crac_pkg::SRC_W, crac_pkg::SRC_H);
  for (int y = 0; y < crac_pkg::SRC_H; y++) begin
    for (int x = 0; x < crac_pkg::SRC_W; x++) begin
      b = `FB_MEM[crac_mem_pkg::fb_addr(base, 9'(x), 8'(y))];
      idx = x[0] ? b[7:4] : b[3:0];
      if ($isunknown(idx)) begin nx++; idx = 4'd0; end
      c = fbd_rgb222(idx);
      $fwrite(fd, "%c%c%c", 8'(c[5:4] * 85), 8'(c[3:2] * 85), 8'(c[1:0] * 85));
      $fwrite(fi, "%h", idx);
    end
    $fwrite(fi, "\n");
  end
  $fclose(fd); $fclose(fi);
endtask
