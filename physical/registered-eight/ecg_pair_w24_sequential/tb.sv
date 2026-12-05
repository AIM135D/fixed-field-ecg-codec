`timescale 1ns/1ps
module tb;
    localparam W=24;
    localparam N=512;
    reg clk=0;
    reg signed [W-1:0] i=0,j=0,k=0,a=0;
    wire signed [W-1:0] x,y,z,u,recovered_i,recovered_j;
    reg [4*W-1:0] source [0:N-1];
    reg [4*W-1:0] expected_wire [0:N-1];
    ecg_pair_w24_sequential dut(clk,i,j,k,a,x,y,z,u,recovered_i,recovered_j);
    always #12.5 clk=~clk;
    initial begin
        $readmemh("stimulus.hex",source);
        $readmemh("expected-wire.hex",expected_wire);
`ifdef ECG_DUMP_WAVE
        $dumpfile("activity.vcd");
        $dumpvars(0,tb.dut);
`endif
        for (integer n=0;n<N+2;n=n+1) begin
            @(negedge clk);
            {i,j,k,a}=n<N?source[n]:0;
            @(posedge clk);
            #0.1;
            if(n>0 && n<=N && {x,y,z,u}!==expected_wire[n-1])
                $fatal(1,"fixed four-wire payload differs at %0d", n-1);
            if(n>1 && {recovered_i,recovered_j}!==source[n-2][4*W-1:2*W])
                $fatal(1,"registered round trip differs at %0d",n-2);
        end
        $display("PASS: %0d reference pairs and %0d four-wire words",N,N);
        $finish;
    end
endmodule
