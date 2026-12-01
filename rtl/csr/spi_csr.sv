// spi_csr.sv: SPI Mode 0 slave -> CSR master (MSB-first; write=6 bytes, read=2-byte header then 0xA5 + 4 B rdata).
// Pins are 2-flop synced into clk; frames starting while a prior access is pending are dropped.
`default_nettype none
module spi_csr (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        spi_sck,
  input  wire logic        spi_cs_n,
  input  wire logic        spi_mosi,
  output logic             spi_miso,
  output logic             req,
  input  wire logic        gnt,
  output logic             we,
  output logic [11:0]      addr,
  output logic [31:0]      wdata,
  input  wire logic        rvalid,
  input  wire logic [31:0] rdata
);
  logic sck_s, cs_s, mosi_s, sck_q;
  sync2 #(.W(3)) u_sync (.clk, .rst_n, .d({spi_sck, spi_cs_n, spi_mosi}), .q({sck_s, cs_s, mosi_s}));
  logic rise, fall;
  assign rise = sck_s && !sck_q;
  assign fall = !sck_s && sck_q;

  logic [2:0]  bitc;
  logic [2:0]  bytec;             // bytes received this frame (saturates at 7)
  logic [7:0]  sh;
  logic [39:0] tx;                // {marker, rdata} shifted out MSB first
  logic        drop, waitr, have;
  logic [5:0]  txc;               // bits of tx left

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      sck_q <= 1'b0; bitc <= '0; bytec <= '0; sh <= '0; tx <= '0; drop <= 1'b0; waitr <= 1'b0;
      have <= 1'b0; txc <= '0; req <= 1'b0; we <= 1'b0; addr <= '0; wdata <= '0; spi_miso <= 1'b0;
    end else begin
      sck_q <= sck_s;
      if (req && gnt) begin req <= 1'b0; waitr <= 1'b1; end
      if (waitr && rvalid) begin
        waitr <= 1'b0;
        if (!we) begin tx <= {8'hA5, rdata}; have <= 1'b1; end
      end
      if (cs_s) begin
        bitc <= '0; bytec <= '0; txc <= '0; have <= 1'b0; drop <= 1'b0; spi_miso <= 1'b0;
      end else begin
        if (rise) begin
          sh <= {sh[6:0], mosi_s};
          bitc <= bitc + 1'b1;
          if (bitc == 3'd7) begin
            if (bytec != 3'd7) bytec <= bytec + 1'b1;
            if (bytec == 3'd0 && (req || waitr)) drop <= 1'b1;
            if (!(drop || (bytec == 3'd0 && (req || waitr))))
            case (bytec)
              3'd0: begin we <= sh[6]; addr[11:8] <= {sh[2:0], mosi_s}; end
              3'd1: begin
                addr[7:0] <= {sh[6:0], mosi_s};
                if (!we) req <= 1'b1;                              // read: issue now
              end
              3'd2: wdata[31:24] <= {sh[6:0], mosi_s};
              3'd3: wdata[23:16] <= {sh[6:0], mosi_s};
              3'd4: wdata[15:8]  <= {sh[6:0], mosi_s};
              3'd5: begin
                wdata[7:0] <= {sh[6:0], mosi_s};
                if (we) req <= 1'b1;
              end
              default: ;
            endcase
          end
        end
        if (fall) begin
          // MISO: zeros until the read data is in, then marker + data
          if (have && txc == 6'd0 && bitc == 3'd0) txc <= 6'd40;
          if (txc != 6'd0 || (have && bitc == 3'd0)) begin
            spi_miso <= tx[39]; tx <= {tx[38:0], 1'b0};
            txc <= ((txc == 6'd0) ? 6'd40 : txc) - 1'b1;
            if (txc == 6'd1) have <= 1'b0;
          end else spi_miso <= 1'b0;
        end
      end
    end
  logic unused;
  assign unused = sh[7];
endmodule
`default_nettype wire
