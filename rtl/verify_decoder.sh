#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
sources="rtl/legacy/export.sv rtl/legacy/expanded_rtl.sv"
decoders="rtl/decoder/decoder.sv rtl/decoder/decoder_rom.sv rtl/decoder/domain_proof.sv"
yosys -Q -T -p "read_verilog -sv $sources $decoders; prep -top decoder_domain_proof -flatten; sat -verify -prove pass 1"
yosys -Q -T -p "read_verilog -sv $sources $decoders; prep -top decoder_total_proof -flatten; sat -verify -prove equal 1 -prove old_factored_equal 1"
