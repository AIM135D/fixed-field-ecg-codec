ECG_CASE := $(abspath $(dir $(DESIGN_CONFIG)))
export DESIGN_NAME = ecg_pair_w16_haar
export PLATFORM = sky130hd
export VERILOG_FILES = $(ECG_CASE)/haar_w16.sv
export SDC_FILE = $(ECG_CASE)/timing.sdc
export CORE_UTILIZATION = 35
