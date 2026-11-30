#!/bin/bash
# mkv.sh <tree> <tag> [VAR=VALUE...]: upstream's own cocotb Makefile flow (test/cocotb_fpga, its defaults: Verilator,
# dense, PARALLEL_MACS 1, DMA 32, CR 1 x CC 1, BRANCHES 2) with Verilator 5.044, no waveforms; the buffer depths are
# lowered from 2^23 / 2^24 rows (Makefile) to the fork's 2^12 / 2^13 / 2^14 so that the model fits 7 GB of memory.
# Log: <tree>/mkv_<tag>.log. Prints the exit code and the verdict lines. From anywhere.
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
tree=$(cd "$1" && pwd); tag=$2; shift 2
cd "$tree/test/cocotb_fpga" || exit 1
export PATH=$REPO/venv/bin:$HOME/tools/verilator-5.044/bin:$PATH
export PYTHONPATH=$tree/src
export OPENEYE_SEED=1 OPENEYE_FAIL_ON_STALL=200000
rm -rf sim_build
/usr/bin/time -v timeout 5400 make run WAVES=0 BUFFER_WIDTH_IACT=12 BUFFER_WIDTH_WGHT=13 BUFFER_WIDTH_PSUM=14 "$@" \
    > "$tree/mkv_$tag.log" 2>&1
echo "EXIT $? $tag"
grep -E "TESTS=|feature maps differ|result check|No FSM progress|Maximum resident|Elapsed" "$tree/mkv_$tag.log" | tail -6 | cut -c1-250
