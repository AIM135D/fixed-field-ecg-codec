ECG_CASE := $(abspath $(dir $(DESIGN_CONFIG)))
export DESIGN_NAME = ecg_pair_w12_sequential
export PLATFORM = sky130hd
export VERILOG_FILES = $(ECG_CASE)/../common/export.sv $(ECG_CASE)/../common/matched.sv $(ECG_CASE)/../common/expanded_rtl.sv $(ECG_CASE)/wrapper.sv
export SDC_FILE = $(ECG_CASE)/timing.sdc
export CORE_UTILIZATION = 35
