// mem_init.sv: power-up initialization FSM for flash (CS0) and PSRAM A/B (CS1/CS2).
// Waits >=150 us, resets flash (66h/99h) and reads JEDEC/SR1/SR2, resets RAM A/B,
// reads MFID/KGD (9Fh), switches RAM A/B to QPI (35h), and asserts mem_ready.
`default_nettype none
module mem_init #(
  parameter int F_CORE_MHZ = 50,
  parameter int T_PU_US    = 160,    // > 150 us
  parameter int T_FRST_US  = 40     // > 30 us
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  // descriptor master (to qpi_phy, through psram_ctrl's mux)
  output logic             d_valid,
  input  wire logic        d_ready,
  output logic [1:0]       d_cs,
  output logic [7:0]       d_cmd,
  output logic             d_addr_en,
  output logic [8:0]       d_nbytes,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        done,
  // results
  output logic             mem_ready,
  output logic [23:0]      flash_jedec,
  output logic [7:0]       flash_sr1,
  output logic [7:0]       flash_sr2,
  output logic [15:0]      ram_a_id,     // {MFID, KGD}
  output logic [15:0]      ram_b_id
);
  localparam int PU_CYC   = T_PU_US * F_CORE_MHZ;
  localparam int FRST_CYC = T_FRST_US * F_CORE_MHZ;

  logic [4:0]  step;
  logic [23:0] wait_cnt;
  logic        waiting, in_flight;

  // Descriptor step ROM: {cs, cmd, addr_en, nbytes}; cs 0=flash, 1=RAM A, 2=RAM B.
  logic [1:0] t_cs; logic [7:0] t_cmd; logic t_addr; logic [8:0] t_n; logic t_last;
  always_comb begin
    t_cs = 2'd0; t_cmd = 8'h00; t_addr = 1'b0; t_n = 9'd0; t_last = 1'b0;
    case (step)
      5'd0:  begin t_cs = 2'd0; t_cmd = 8'h66; end
      5'd1:  begin t_cs = 2'd0; t_cmd = 8'h99; end
      5'd2:  begin t_cs = 2'd0; t_cmd = 8'h9F; t_n = 9'd3; end
      5'd3:  begin t_cs = 2'd0; t_cmd = 8'h05; t_n = 9'd1; end
      5'd4:  begin t_cs = 2'd0; t_cmd = 8'h35; t_n = 9'd1; end
      5'd5:  begin t_cs = 2'd1; t_cmd = 8'h66; end
      5'd6:  begin t_cs = 2'd1; t_cmd = 8'h99; end
      5'd7:  begin t_cs = 2'd2; t_cmd = 8'h66; end
      5'd8:  begin t_cs = 2'd2; t_cmd = 8'h99; end
      5'd9:  begin t_cs = 2'd1; t_cmd = 8'h9F; t_addr = 1'b1; t_n = 9'd2; end
      5'd10: begin t_cs = 2'd2; t_cmd = 8'h9F; t_addr = 1'b1; t_n = 9'd2; end
      5'd11: begin t_cs = 2'd1; t_cmd = 8'h35; end
      5'd12: begin t_cs = 2'd2; t_cmd = 8'h35; t_last = 1'b1; end
      default: ;
    endcase
  end
  assign d_cs = t_cs; assign d_cmd = t_cmd; assign d_addr_en = t_addr; assign d_nbytes = t_n;
  assign d_valid = rst_n && !mem_ready && !waiting && !in_flight;

  logic [1:0] rcnt;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      step <= '0; wait_cnt <= 24'(PU_CYC); waiting <= 1'b1; in_flight <= 1'b0; mem_ready <= 1'b0;
      flash_jedec <= '0; flash_sr1 <= '0; flash_sr2 <= '0; ram_a_id <= '0; ram_b_id <= '0; rcnt <= '0;
    end else begin
      if (waiting) begin
        if (wait_cnt == 24'd0) waiting <= 1'b0;
        else wait_cnt <= wait_cnt - 1'b1;
      end
      if (d_valid && d_ready) begin in_flight <= 1'b1; rcnt <= '0; end
      if (in_flight && rvalid) begin
        rcnt <= rcnt + 1'b1;
        case (step)
          5'd2:  flash_jedec <= {flash_jedec[15:0], rdata};
          5'd3:  flash_sr1   <= rdata;
          5'd4:  flash_sr2   <= rdata;
          5'd9:  ram_a_id    <= {ram_a_id[7:0], rdata};
          5'd10: ram_b_id    <= {ram_b_id[7:0], rdata};
          default: ;
        endcase
      end
      if (in_flight && done) begin
        in_flight <= 1'b0;
        if (t_last) mem_ready <= 1'b1;
        else begin
          step <= step + 1'b1;
          if (step == 5'd1) begin waiting <= 1'b1; wait_cnt <= 24'(FRST_CYC); end
        end
      end
    end
  logic unused;
  assign unused = ^rcnt;
endmodule
`default_nettype wire
