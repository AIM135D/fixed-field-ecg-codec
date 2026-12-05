module haar_value_proof(
    input wire signed [15:0] i, j,
    output wire equal
);
    wire signed [15:0] average, recovered_i, recovered_j;
    wire signed [16:0] difference;
    wire signed [17:0] i_math = {{2{i[15]}}, i};
    wire signed [17:0] j_math = {{2{j[15]}}, j};
    wire signed [17:0] d_math = j_math - i_math;
    wire signed [17:0] s_math = i_math + (d_math >>> 1);

    haar_encode encode(
        .i(i), .j(j), .average(average), .difference(difference)
    );
    haar_decode decode(
        .average(average), .difference(difference),
        .i(recovered_i), .j(recovered_j)
    );
    assign equal = ($signed({average[15], average[15], average}) == s_math)
                && ($signed({difference[16], difference}) == d_math)
                && (recovered_i == i) && (recovered_j == j);
endmodule
