# Example constraints for the counter design. Adjust to the target library and interface.
create_clock -name core_clk -period 10.000 [get_ports clk]
set_input_delay 0.500 -clock core_clk [get_ports rst]
set_output_delay 0.500 -clock core_clk [get_ports {q[*]}]
set_load 0.010 [get_ports {q[*]}]
