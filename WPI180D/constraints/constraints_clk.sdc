if {![info exists ::env(CLOCKPERIOD)] } {
  set clockPeriod 40 
} else {
  set clockPeriod [getenv CLOCKPERIOD]
}

create_clock -name clk -period $clockPeriod [get_ports "top_0"]

set_clock_uncertainty 0.15  [get_clocks clk]
set_clock_transition -fall 0.25 [get_clocks clk]
set_clock_transition -rise 0.25 [get_clocks clk]

set_input_delay  1 -clock clk [all_inputs -no_clocks]
set_output_delay 1 -clock clk [all_outputs]

set_load 1 [all_outputs]
