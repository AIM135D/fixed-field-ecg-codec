module haar_encode(
    input  wire signed [15:0] i, j,
    output wire signed [15:0] average,
    output wire signed [16:0] difference
);
    wire signed [16:0] i_wide = {i[15], i};
    wire signed [16:0] j_wide = {j[15], j};
    wire signed [16:0] sum = i_wide + j_wide;

    assign difference = j_wide - i_wide;
    // i + floor((j-i)/2) = floor((i+j)/2), evaluated in parallel.
    assign average = sum[16:1];
endmodule

module haar_decode(
    input  wire signed [15:0] average,
    input  wire signed [16:0] difference,
    output wire signed [15:0] i, j
);
    // The floor and ceiling forms let both outputs be computed in parallel.
    wire signed [15:0] floor_half = difference[16:1];
    assign i = average - floor_half;
    assign j = average + floor_half + $signed({1'b0, difference[0]});
endmodule

module ecg_pair_w16_haar(
    input  wire clk,
    input  wire signed [15:0] i, j,
    output reg signed [15:0] average,
    output reg signed [16:0] difference,
    output reg signed [15:0] recovered_i, recovered_j
);
    reg signed [15:0] input_i, input_j;
    wire signed [15:0] next_average, decoded_i, decoded_j;
    wire signed [16:0] next_difference;

    haar_encode encode(
        .i(input_i), .j(input_j), .average(next_average),
        .difference(next_difference)
    );
    haar_decode decode(
        .average(average), .difference(difference), .i(decoded_i), .j(decoded_j)
    );

    always @(posedge clk) begin
        {input_i, input_j} <= {i, j};
        {average, difference} <= {next_average, next_difference};
        {recovered_i, recovered_j} <= {decoded_i, decoded_j};
    end
endmodule
