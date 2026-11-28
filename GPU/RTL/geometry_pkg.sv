package geometry_pkg;

    typedef struct packed {
        logic signed [15:0] x; // signed 12.4 fixed point
        logic signed [15:0] y;
        logic signed [15:0] z;
    } vertex_t;

    typedef struct packed {
        vertex_t vertex_a;
        vertex_t vertex_b;
        vertex_t vertex_c;
    } triangle_t;

    localparam int VERTEX_WIDTH = 16;
    localparam int TRIANGLE_WIDTH = 3 * VERTEX_WIDTH;

endpackage
