#!/bin/bash
# run1.sh <tree> <tag> <sparse|dense> <case> <args...>: one case of the 2026-11-29 review through <tree>'s own Python,
# RTL and testbench (2026-10-31_upstream_review/up_run.py, Icarus, CR 2 x CC 2, random data, seed 1), with the
# defaults of the trees reviewed before (12340ab): upstream 3096593 changed them (DMA 32, psum 32, buffers 2^23/2^24,
# BRANCHES 1), so they are set here for a comparable matrix. ENV:KEY=VALUE arguments are exported before the run
# (parameters of the build, e.g. ENV:BRANCHES=2); the others go to up_run.py. From the repository root.
T=$(cd "$1" && pwd); tag=$2; mode=$3; name=$4; shift 4
export PYTHONPATH=$T/src PATH=$PWD/venv/bin:$PATH OPENEYE_ALLOW_UNSUPPORTED=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
# DEFAULTS=new keeps upstream's new defaults except the buffer depths (2^23 / 2^24 rows do not fit Icarus).
if [ "${DEFAULTS:-old}" = new ]; then
  export BUFFER_WIDTH_WGHT=13 BUFFER_WIDTH_PSUM=14
else
export DMA_BITWIDTH=64 BUFFER_WIDTH_WGHT=13 BUFFER_WIDTH_PSUM=14 TRANS_WORDS=8 DATA_PSUM_BITWIDTH=20 CYCLE_WIDTH=16 \
       LIMIT_SIZE_IACT=16 LIMIT_SIZE_WGHT=16 LIMIT_SIZE_PSUM=16 BRANCHES=1 DEPTHWISE_ENABLED=0 USE_DSP=0
fi
args=()
for a in "$@"; do case $a in ENV:*) export "${a#ENV:}";; *) args+=("$a");; esac; done
[ "$mode" = dense ] && export SPARSITY_EN=0 || export SPARSITY_EN=1
r=$(timeout 3600 venv/bin/python doc/experiments/2026-10-31_upstream_review/up_run.py $T ${tag}_${mode}_$name "${args[@]}" 2>&1 | grep "^RESULT" | sed 's/^RESULT [^ ]* //')
f=$T/test/.temp/up_${tag}_${mode}_$name/cocotb_sim.log
t=$(grep -oE '(PASS|FAIL) +[0-9.]+' $f 2>/dev/null | tail -1 | awk '{print $2}')
echo "$tag $mode $name | ${t:-?} ns | ${r:-no RESULT line}"
