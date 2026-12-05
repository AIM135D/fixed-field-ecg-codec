module decoder_full(
    input  wire signed [15:0] v, w, z, u,
    output wire signed [15:0] i, j
);
    decoder #(.W(16), .PREFIX(0), .LOW(0)) original(v, w, z, u, i, j);
endmodule

module ecg_lut4 #(parameter [15:0] INIT = 16'h0000)(
    input wire [3:0] address,
    output wire bit_value
);
`ifdef VIVADO_NATIVE_LUT4
    LUT4 #(.INIT(INIT)) lut(
        .I0(address[0]), .I1(address[1]), .I2(address[2]), .I3(address[3]), .O(bit_value)
    );
`else
    assign bit_value = INIT[address];
`endif
endmodule

module decoder_explicit(
    input  wire signed [15:0] v, w, z, u,
    output wire signed [15:0] i, j
);
    wire g, b, r, s;
    // g = v0 ^ w0 ^ z0. b = v1 ^ w1 ^ (w0 & !z0).
    ecg_lut4 #(.INIT(16'h9696)) lut_g({1'b0, z[0], w[0], v[0]}, g);
    ecg_lut4 #(.INIT(16'h6696)) lut_b({z[0], w[0], w[1], v[1]}, b);
    // r = b ^ (g ? z1 : u0). s = b ^ (g ? !z1 : u0).
    ecg_lut4 #(.INIT(16'h596a)) lut_r({u[0], z[1], g, b}, r);
    ecg_lut4 #(.INIT(16'h95a6)) lut_s({u[0], z[1], g, b}, s);
    assign i = {v[14:0], r};
    assign j = {w[14:0], s};
endmodule
