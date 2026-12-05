// Keep the declared LUT boundaries when mapping to generic four-input cells.
module ecg_lut4 #(parameter [15:0] INIT = 16'h0000)(
    input wire [3:0] address,
    output wire bit_value
);
    \$lut #(.WIDTH(4), .LUT(INIT)) _TECHMAP_REPLACE_(
        .A(address), .Y(bit_value)
    );
endmodule
