#!/bin/bash
# v1_cases.sh: the V1 cases on Verilator, one after the other (doc/experiments/2026-12-06_v1_widths.md). From the
# repository root; writes v1_cases.txt. Do not edit hdl/ or src/ while it runs.
D=doc/experiments/2026-12-06_v1_widths
R="venv/bin/python $D/run_v1.py"
export OPENEYE_SIM=verilator PATH=$PWD/venv/bin:$PATH
unset CHANNEL_CYCLE_WIDTH IACT_BUFFER_ADDR_WIDTH
run() { "$@" 2>&1 | grep "^RESULT" | tee -a $D/v1_cases.txt; }
: > $D/v1_cases.txt
run $R c128 Convolution_Single 8 4 128 4                          # control (PASS before V1)
run $R c256 Convolution_Single 8 4 256 4                          # B3: 97/128 outputs wrong before V1
run $R c512 Convolution_Single 8 4 512 4                          # B2 guard: 9,216 words > 8,191
IACT_BUFFER_ADDR_WIDTH=14 run $R c512_ia14 Convolution_Single 8 4 512 4   # B3: 128 channel batches (14-bit iact buffer)
run $R pool256 Conv_Pool_Conv_Out 8 4 4 256 4                     # B4: pooling 256 channels, then conv 256 -> 4
CHANNEL_CYCLE_WIDTH=8 run $R pool256_ccw8 Conv_Pool_Conv_Out 8 4 4 256 4   # guard: 256 does not fit 8 bits
run $R iact13_32x32x64 Convolution_Single 32 32 64 4              # B2 guard: 13,056 words > 8,191
IACT_BUFFER_ADDR_WIDTH=14 run $R iact14_32x32x64 Convolution_Single 32 32 64 4   # B2: 14-bit iact buffer
run $R cpc32 Conv_Pool_Conv 32 32 4 8                             # psum_pagu_cs_limit_2 = 63 sent as 15 (harmless?)
