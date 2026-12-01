// shader_core.sv: scalar 4-register pixel shader executing up to 32-byte programs at 1 instruction/clock.
// Evaluates per-pixel color from shade, x/y, z8, u/v, texel, tri_id, and frame while inputs remain stable.
`default_nettype none
module shader_core (
  input  wire logic         clk,
  input  wire logic         rst_n,
  input  wire logic         start,          // pulse: run the program for this pixel
  input  wire logic [255:0] prog,           // byte i = prog[8i +: 8]
  input  wire logic [5:0]   len,            // instructions to execute, 1..32
  input  wire logic [3:0]   shade,
  input  wire logic [7:0]   x, y, z8, tri_id, frame,
  input  wire logic [7:0]   u, v,           // U16 >> 8, V16 >> 8 of this pixel
  input  wire logic [3:0]   texel,          // 4 bpp texel from tex_fetch
  output logic              busy,
  output logic              done,           // pulse: color valid
  output logic [3:0]        color
);
  logic [7:0] r [0:3];
  logic       mask;
  logic [5:0] pc;
  logic [7:0] ins;
  logic [1:0] a, b;
  assign ins = prog[{pc[4:0], 3'b000} +: 8];
  assign a   = ins[1:0];
  assign b   = ins[3:2];

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      busy <= 1'b0; done <= 1'b0; color <= '0; mask <= 1'b0; pc <= '0;
      for (int k = 0; k < 4; k++) r[k] <= '0;
    end else begin
      done <= 1'b0;
      if (start) begin
        for (int k = 0; k < 4; k++) r[k] <= '0;
        mask <= 1'b0; color <= shade; pc <= '0; busy <= (len != 6'd0); done <= (len == 6'd0);
      end else if (busy) begin
        case (ins[7:6])
          2'b00: case (ins[5:4])
                   2'b01: r[0][3:0] <= ins[3:0];
                   2'b10: r[0][7:4] <= ins[3:0];
                   2'b11: if (ins[3:2] == 2'b00) r[a] <= z8;
                          else if (ins[3:2] == 2'b01) r[a] <= {4'd0, r[a][7:4]};
                   default: ;
                 endcase
          2'b01: case (ins[5:4])
                   2'b00: if (!mask) r[a] <= r[b];
                   2'b01: r[a] <= r[b];
                   2'b10: r[a] <= r[a] + r[b];
                   default: r[a] <= r[a] & r[b];
                 endcase
          2'b10: case (ins[5:4])
                   2'b00: r[a] <= r[a] | r[b];
                   2'b01: r[a] <= ~r[b];
                   2'b10: r[a] <= r[a] ^ r[b];
                   default: r[a] <= r[a] - r[b];
                 endcase
          default: case (ins[5:2])
                   4'd0:  color <= r[a][3:0];
                   4'd1:  r[a][3:0] <= texel;                // 4 bpp texel input
                   4'd2:  r[a] <= frame;
                   4'd3:  r[a] <= tri_id;
                   4'd4:  r[a][3:0] <= shade;
                   4'd5:  r[a] <= x;
                   4'd6:  r[a] <= y;
                   4'd7:  r[a] <= u;
                   4'd8:  r[a] <= v;
                   4'd9:  r[a] <= {r[a][6:0], 1'b0};
                   4'd10: r[a] <= {1'b0, r[a][7:1]};
                   4'd11: r[a] <= 8'd0;
                   4'd12: mask <= (r[a] == r[0]);
                   4'd13: mask <= (r[a] != r[0]);
                   4'd14: mask <= (r[a] >= r[0]);
                   default: mask <= (r[a] < r[0]);
                 endcase
        endcase
        pc <= pc + 1'b1;
        if (pc + 6'd1 == len) begin busy <= 1'b0; done <= 1'b1; end
      end
    end
endmodule
`default_nettype wire
