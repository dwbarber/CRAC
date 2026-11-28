module geometry_engine 
    import geometry_pkg::*;
    (
    input  logic                    clk,
    input  logic                    rst_n,
    input  logic                    data_valid,
    input  logic [3:0]              psram_data,
    output logic [22:0]             tri_addr
    );

    
    //memory access:
    logic [9:0]  tri_idx; //used to move through the triangle soup
    logic [3:0]  nibble_count; //12 cycles (states) to get a vertex from psram
    logic [22:0] base_tri_addr, addr_offset;
    logic [22:0] end_addr; //end of triangle soup
    
    //control signals for tri_fetch
    logic vertex_valid, triangle_ready, triangle_valid, vertex_ready;

    vertex_t current_vertex;
    
    //assign the current triangle address
    always_comb begin
        addr_offset = tri_idx * TRIANGLE_WIDTH;
        tri_addr = base_tri_addr + addr_offset;
    end
    
    //gather nibbles, set vertex_valid when a vertex is ready to be sent to tri_fetch
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tri_idx <= '0;
            nibble_count <= '0;
            current_vertex <= 0;
            vertex_valid <= 1'b0;
        end else if (tri_idx < end_addr) begin
            if (nibble_count == 3'd12) begin
                vertex_valid <= 1'b1;
                tri_idx <= tri_idx + 1;
                nibble_count <= 0;
            end else (data_valid) begin 
                current_vertex[nibble_count * 4 +: 4] <= psram_data;  //assign the psram data to the appropraite location in the vertex
                nibble_count <= nibble_count + 1;
            end
        end else begin
            tri_idx <= 0;
            nibble_count <= 0;
            vertex_valid <= 1'b0;
        end
    
    
    tri_fetch tri_fetch_i (
        .clk(clk),
        .rst_n(rst_n),
        .vertex_valid(vertex_valid),
        .x(current_vertex.x),
        .y(current_vertex.y),
        .z(current_vertex.z),
        .triangle_ready(triangle_ready),
        .triangle_valid(triangle_valid),
        .vertex_ready(vertex_ready),
        .triangle_out(triangle)
    )
    
    always_ff @(posedge clk or negedge rst_n) begin
        if (triangle_valid) begin
            //this is where all the intermediate triangle buffers would be assigned. 
            //Right now, there is no processing such as projection, culling, 
            //Only assign buffers when the triangle fetch is complete
        end
    
    end

endmodule