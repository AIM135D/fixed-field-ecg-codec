`timescale 1ns/1ps
module tb;
    localparam N = 512;
    reg clk = 0;
    reg signed [15:0] i = 0, j = 0;
    wire signed [15:0] average, recovered_i, recovered_j;
    wire signed [16:0] difference;
    reg [63:0] source [0:N-1];
    reg [32:0] expected_wire [0:N-1];

    ecg_pair_w16_haar dut(
        .clk(clk), .i(i), .j(j), .average(average), .difference(difference),
        .recovered_i(recovered_i), .recovered_j(recovered_j)
    );

    always #12.5 clk = ~clk;
    initial begin
        $readmemh("stimulus.hex", source);
        $readmemh("expected-wire.hex", expected_wire);
`ifdef ECG_DUMP_WAVE
        $dumpfile("activity.vcd");
        $dumpvars(0,tb.dut);
`endif
        for (integer n=0; n<N+2; n=n+1) begin
            @(negedge clk);
            {i, j} = n<N ? source[n][63:32] : 0;
            @(posedge clk);
            #0.1;
            if (n>0 && n<=N && {average, difference} !== expected_wire[n-1])
                $fatal(1, "Haar coefficient pair differs at %0d", n-1);
            if (n>1 && {recovered_i, recovered_j} !== source[n-2][63:32])
                $fatal(1, "Haar registered round trip differs at %0d", n-2);
        end
        $display("PASS: %0d reference pairs and %0d two-coefficient words", N, N);
        $finish;
    end
endmodule
