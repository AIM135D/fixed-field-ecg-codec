# One OpenROAD process, one Liberty view, one archived ODB/SDC/SPEF/VCD set.
read_liberty $::env(PVT_LIB)
set libraries [get_libs *]
if {[llength $libraries] != 1} {
    error "Expected exactly one simultaneously loaded Liberty library"
}
set library [get_full_name [lindex $libraries 0]]
if {$library ne $::env(PVT_EXPECTED_LIBRARY)} {
    error "Unexpected loaded library $library"
}
puts "PVT_LOADED_LIBRARY $library"
puts "PVT_LIBERTY_FILE $::env(PVT_LIB)"
puts "PVT_UNITS_BEGIN"
report_units
puts "PVT_UNITS_END"

read_db $::env(PVT_ODB)
read_sdc $::env(PVT_SDC)
read_spef $::env(PVT_SPEF)
puts "PVT_SPEF_FILE $::env(PVT_SPEF)"
set clocks [all_clocks]
if {[llength $clocks] != 1} {
    error "Expected one clock from the frozen SDC"
}
report_clock_properties $clocks

set cells [get_lib_cells -quiet "$library/*"]
if {[llength $cells] == 0} {
    # Some OpenSTA builds use cell-only matching in get_lib_cells.
    set cells [get_lib_cells -quiet *]
}
if {[llength $cells] == 0} {
    error "No Liberty cell models available"
}
set cell_names [dict create]
foreach cell $cells {
    dict set cell_names [file tail [get_full_name $cell]] 1
}
set kinds [dict create]
foreach inst [[ord::get_db_block] getInsts] {
    set master [$inst getMaster]
    set name [$master getName]
    dict incr kinds $name
    if {![dict exists $cell_names $name]} {
        set connected_signal_pins 0
        foreach iterm [$inst getITerms] {
            set mterm [$iterm getMTerm]
            if {[$iterm getNet] ne "NULL" && [$mterm getSigType] ni {POWER GROUND}} {
                incr connected_signal_pins
            }
        }
        if {[info exists missing_count($name)]} {
            incr missing_count($name)
            incr missing_connected($name) $connected_signal_pins
        } else {
            set missing_count($name) 1
            set missing_connected($name) $connected_signal_pins
            set missing_type($name) [$master getType]
        }
    }
}
puts "PVT_MODELED_CELL_NAMES [dict size $cell_names]"
foreach name [lsort [dict keys $kinds]] {
    puts "PVT_MASTER $name [dict get $kinds $name] [dict exists $cell_names $name]"
}
foreach name [lsort [array names missing_count]] {
    puts "PVT_MISSING $name $missing_count($name) $missing_type($name) $missing_connected($name)"
}

puts "PVT_PARASITICS_BEGIN"
if {[llength [info commands report_parasitic_annotation]]} {
    report_parasitic_annotation
} elseif {[llength [info commands report_parasitics_annotation]]} {
    report_parasitics_annotation
} else {
    puts "No parasitic annotation inventory command available in this OpenSTA build"
}
puts "PVT_PARASITICS_END"

proc phase_pins {pins pattern} {
    set chosen {}
    foreach pin $pins {
        if {[regexp $pattern [get_full_name $pin]]} {
            lappend chosen $pin
        }
    }
    if {[llength $chosen] == 0} {
        error "No registers at fixed boundary matching $pattern"
    }
    return $chosen
}
proc timing_path {label from_pins to_pins delay} {
    puts "PVT_PATH_BEGIN $label [llength $from_pins] [llength $to_pins]"
    report_checks -from $from_pins -to $to_pins -path_delay $delay -group_path_count 1 -digits 6
    puts "PVT_PATH_END $label"
}
set launch [all_registers -output_pins]
set capture [all_registers -data_pins]
if {$::env(PVT_CASE) eq "ecg_pair_w16_haar"} {
    set middle {^(average|difference)\[}
} else {
    set middle {^[xyzu]\[}
}
set enc_launch [phase_pins $launch {^input_[ijka]\[}]
set enc_capture [phase_pins $capture $middle]
set dec_launch [phase_pins $launch $middle]
set dec_capture [phase_pins $capture {^recovered_[ij]\[}]

timing_path register_setup $launch $capture max
timing_path register_hold $launch $capture min
timing_path encoder_setup $enc_launch $enc_capture max
timing_path decoder_setup $dec_launch $dec_capture max
timing_path decoder_hold $dec_launch $dec_capture min
puts "PVT_SCALAR_BEGIN"
report_worst_slack -max -digits 6
report_worst_slack -min -digits 6
puts "PVT_SCALAR_END"

# Match the prior post-route activity procedure after completing timing analysis.
puts "PVT_VCD_FILE $::env(PVT_VCD)"
create_clock -name core_clock -period 25.0 [get_ports clk]
read_vcd -scope tb/dut $::env(PVT_VCD)
report_activity_annotation
report_power -digits 6
puts "PVT_DONE"
