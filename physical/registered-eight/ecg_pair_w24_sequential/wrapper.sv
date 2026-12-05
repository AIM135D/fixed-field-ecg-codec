module ecg_pair_w24_sequential(input clk,
    input signed [23:0] i,j,k,a,
    output reg signed [23:0] x,y,z,u,
    output reg signed [23:0] recovered_i,recovered_j);
    reg signed [23:0] input_i,input_j,input_k,input_a;
    wire signed [23:0] code_x,code_y,code_z,code_u,decoded_i,decoded_j;
    matched_encoder #(.W(24),.REFLECT(0)) tx(input_i,input_j,input_k,input_a,code_x,code_y,code_z,code_u);
    matched_borrow #(.W(24),.REFLECT(0)) rx(x,y,z,u,decoded_i,decoded_j);
    always @(posedge clk) begin
        {input_i,input_j,input_k,input_a} <= {i,j,k,a};
        {x,y,z,u} <= {code_x,code_y,code_z,code_u};
        {recovered_i,recovered_j} <= {decoded_i,decoded_j};
    end
endmodule
