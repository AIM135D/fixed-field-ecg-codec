create_clock -name core_clock -period 25.0 [get_ports clk]
set_input_delay 2.0 -clock core_clock [get_ports {i[*] j[*] k[*] a[*]}]
set_output_delay 2.0 -clock core_clock [get_ports {x[*] y[*] z[*] u[*] recovered_i[*] recovered_j[*]}]
set_load 0.01 [get_ports {x[*] y[*] z[*] u[*] recovered_i[*] recovered_j[*]}]
