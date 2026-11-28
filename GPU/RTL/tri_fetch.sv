module tri_fetch 
    import geometry_pkg::*;
(
    //inputs
    input  logic                  clk,
    input  logic                  rst_n,
    input  logic                  vertex_valid,
    input  logic signed [15:0]    x,
    input  logic signed [15:0]    y,
    input  logic signed [15:0]    z,
    input  logic                  triangle_ready,
    //outputs
    output logic                  triangle_valid,
    output logic                  vertex_ready,
    output triangle_t             triangle_out
);

vertex_t vertex_a, vertex_b;
vertex_t incoming_vertex;
logic [1:0] vertex_count;

always_comb begin
    incoming_vertex.x = x;
    incoming_vertex.y = y;
    incoming_vertex.z = z;
    vertex_ready = !triangle_valid || triangle_ready;
end

always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        vertex_a <= '0;
        vertex_b <= '0;
        vertex_count <= '0;
        triangle_out <= '0;
        triangle_valid <= 1'b0;
    end else begin
        if (triangle_valid && triangle_ready)
            triangle_valid <= 1'b0;

        if (vertex_valid && vertex_ready) begin
            case (vertex_count)
                2'd0: begin
                    vertex_a <= incoming_vertex;
                    vertex_count <= 2'd1;
                end
                2'd1: begin
                    vertex_b <= incoming_vertex;
                    vertex_count <= 2'd2;
                end
                default: begin
                    triangle_out.vertex_a <= vertex_a;
                    triangle_out.vertex_b <= vertex_b;
                    triangle_out.vertex_c <= incoming_vertex;
                    triangle_valid <= 1'b1;
                    vertex_count <= 2'd0;
                end
            endcase
        end
    end
end

endmodule
