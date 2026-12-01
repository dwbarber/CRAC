// obj_reg_block.sv: 32 B (8-word) object parameter block with shadow and active register banks.
// Shadow bank accepts CSR writes at 0x240..0x25C and latches on vsync when !walker_en; obj_walker loads active directly when walker_en=1.
`default_nettype none
module obj_reg_block (
  input  wire logic        clk,
  input  wire logic        rst_n,
  // Host CSR window 0x240..0x25C (shadow bank)
  input  wire logic        csr_wr,
  input  wire logic [2:0]  csr_idx,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,
  // Shadow -> active controls
  input  wire logic        vsync_latch,
  input  wire logic        walker_en,
  input  wire logic        walk_wr,
  input  wire logic [2:0]  walk_idx,
  input  wire logic [31:0] walk_wdata,
  // Unpacked active object fields
  output logic [24:0]      obj_model_base,
  output logic [11:0]      obj_ntri,
  output logic             obj_visible,
  output logic             obj_pad_en,
  output logic             obj_spin_en,
  output logic             obj_gouraud_ovr,
  output logic             obj_textured,
  output logic             obj_pal_ovr,
  output logic [7:0]       obj_pal_offset,
  output logic signed [15:0] obj_pos_x,
  output logic signed [15:0] obj_pos_y,
  output logic signed [15:0] obj_pos_z,
  output logic [15:0]      obj_scale,
  output logic [7:0]       obj_ax,
  output logic [7:0]       obj_ay,
  output logic [7:0]       obj_az,
  output logic [7:0]       obj_sp_ax,
  output logic [7:0]       obj_sp_ay,
  output logic [7:0]       obj_sp_az,
  output logic [24:0]      obj_tex_base,
  output logic [7:0]       obj_shader_sel
);
  logic [31:0] sh_w  [0:7];
  logic [31:0] act_w [0:7];

  assign csr_rdata = sh_w[csr_idx];

  integer i;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      for (i = 0; i < 8; i = i + 1) begin
        sh_w[i]  <= 32'd0;
        act_w[i] <= 32'd0;
      end
      // Reset active & shadow to default single-object parameters
      sh_w[0]  <= {7'd0, crac_mem_pkg::TRI_DEFAULT};
      sh_w[1]  <= 32'h0001_0000;   // flags[0] = visible = 1
      sh_w[3]  <= 32'h0100_0000;   // scale = 0x0100 (1.0 Q8.8)
      sh_w[4]  <= {8'd1, 8'd0, 8'd0, 8'd24};
      sh_w[5]  <= {16'd0, 8'd0, 8'd3};
      act_w[0] <= {7'd0, crac_mem_pkg::TRI_DEFAULT};
      act_w[1] <= 32'h0001_0000;
      act_w[3] <= 32'h0100_0000;
      act_w[4] <= {8'd1, 8'd0, 8'd0, 8'd24};
      act_w[5] <= {16'd0, 8'd0, 8'd3};
    end else begin
      if (csr_wr) sh_w[csr_idx] <= csr_wdata;
      if (walker_en) begin
        if (walk_wr) act_w[walk_idx] <= walk_wdata;
      end else if (vsync_latch) begin
        for (i = 0; i < 8; i = i + 1) act_w[i] <= sh_w[i];
      end
    end

  assign obj_model_base  = act_w[0][24:0];
  assign obj_ntri        = act_w[1][11:0];
  assign obj_visible     = act_w[1][16];
  assign obj_pad_en      = act_w[1][17];
  assign obj_spin_en     = act_w[1][18];
  assign obj_gouraud_ovr = act_w[1][19];
  assign obj_textured    = act_w[1][20];
  assign obj_pal_ovr     = act_w[1][21];
  assign obj_pal_offset  = act_w[1][31:24];
  assign obj_pos_x       = $signed(act_w[2][15:0]);
  assign obj_pos_y       = $signed(act_w[2][31:16]);
  assign obj_pos_z       = $signed(act_w[3][15:0]);
  assign obj_scale       = act_w[3][31:16];
  assign obj_ax          = act_w[4][7:0];
  assign obj_ay          = act_w[4][15:8];
  assign obj_az          = act_w[4][23:16];
  assign obj_sp_ax       = act_w[4][31:24];
  assign obj_sp_ay       = act_w[5][7:0];
  assign obj_sp_az       = act_w[5][15:8];
  assign obj_tex_base    = crac_mem_pkg::TEX_DEFAULT + {2'b00, act_w[5][31:16], 7'd0};
  assign obj_shader_sel  = act_w[6][7:0];
endmodule
`default_nettype wire
