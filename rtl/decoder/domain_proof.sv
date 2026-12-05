module decoder_domain_proof(
    input wire signed [15:0] i, j, k, a,
    output wire valid_d4, equal, pass
);
    wire signed [18:0] i_math = {{3{i[15]}}, i};
    wire signed [18:0] j_math = {{3{j[15]}}, j};
    wire signed [18:0] k_math = {{3{k[15]}}, k};
    wire signed [18:0] a_math = {{3{a[15]}}, a};
    wire signed [18:0] auxiliary_error = a_math + a_math + i_math + j_math;
    assign valid_d4 = (k_math == j_math - i_math) &&
                      (auxiliary_error >= -19'sd1) && (auxiliary_error <= 19'sd1);

    wire signed [15:0] v, w, z, u, i_full, j_full, i_rom, j_rom, i_struct, j_struct;
    encoder #(.W(16), .PREFIX(0)) enc(i, j, k, a, v, w, z, u);
    decoder_full full_dec(v, w, z, u, i_full, j_full);
    decoder_rom rom_dec(v, w, z, u, i_rom, j_rom);
    decoder_explicit explicit_dec(v, w, z, u, i_struct, j_struct);
    assign equal = {i_full, j_full, i_rom, j_rom, i_struct, j_struct} == {i, j, i, j, i, j};
    assign pass = (!valid_d4) || equal;
endmodule

module decoder_total_proof(
    input wire signed [15:0] v, w, z, u,
    output wire equal, old_factored_equal
);
    wire signed [15:0] i_rom, j_rom, i_struct, j_struct, i_factored, j_factored;
    decoder_rom rom_dec(v, w, z, u, i_rom, j_rom);
    decoder_explicit explicit_dec(v, w, z, u, i_struct, j_struct);
    bus_factor #(.W(16)) registered_receiver(v, w, z, u, i_factored, j_factored);
    assign equal = {i_rom, j_rom} == {i_struct, j_struct};
    assign old_factored_equal = {i_factored, j_factored} == {i_struct, j_struct};
endmodule
