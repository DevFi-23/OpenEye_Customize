#!/bin/bash
# sweep27.sh <out file>: pooling input widths 2 and 4 (rings of 1 and 2 entries, bug #27) over heights, channel counts,
# NUM_GLB_PSUM 2 / 4, CLUSTER_ROWS 1 / 2 / 4, plus odd widths and the widths that always worked (rings >= 3). Icarus,
# 6 at a time, random data seed 1 (run27.py). From the repository root; one line "RESULT ..." per case.
OUT=${1:-doc/experiments/2026-12-07_bug27/sweep27.txt}
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OPENEYE_ALLOW_UNSUPPORTED=1
cases() {
    for w in 2 4; do for h in 2 4 6 8; do echo "s_w${w}h${h} Conv_Pool_Conv 3 CH=4 NF=4 W=$w H=$h"; done; done
    echo "s_w4h8_nf8 Conv_Pool_Conv 3 CH=4 NF=8 W=4 H=8"
    echo "s_w4h4_nf16 Conv_Pool_Conv 3 CH=4 NF=16 W=4 H=4"
    echo "s_w2h4_nf16 Conv_Pool_Conv 3 CH=4 NF=16 W=2 H=4"
    echo "s_w8h4 Conv_Pool_Conv 3 CH=4 NF=4 W=8 H=4"
    echo "s_w4h4_g2 Conv_Pool_Conv 3 CH=4 NF=4 W=4 H=4 GLBP=2"
    echo "s_w2h2_g2 Conv_Pool_Conv 3 CH=4 NF=4 W=2 H=2 GLBP=2"
    echo "s_w4h4_cr1 Conv_Pool_Conv 3 CH=4 NF=4 W=4 H=4 CR=1"
    echo "s_w4h4_cr4 Conv_Pool_Conv 3 CH=4 NF=4 W=4 H=4 CR=4"
    echo "s_w2h2_cr1 Conv_Pool_Conv 3 CH=4 NF=4 W=2 H=2 CR=1"
    echo "s_w3h4 Conv_Pool_Conv 3 CH=4 NF=4 W=3 H=4"
    echo "s_w5h4 Conv_Pool_Conv 3 CH=4 NF=4 W=5 H=4"
    echo "s_w10h4 Conv_Pool_Conv 3 CH=4 NF=4 W=10 H=4"
    echo "s_w16h16_p2 Conv_Pool_Conv_Pool_Conv 5 CH=4 NF=4 W=16 H=16"
    echo "s_w4h4_p2 Conv_Pool_Conv_Pool_Conv 5 CH=4 NF=4 W=4 H=4"
}
cases | xargs -P 6 -L 1 sh -c 'timeout 2400 venv/bin/python doc/experiments/2026-12-07_bug27/run27.py "$@" 2>&1 | grep "^RESULT" || echo "RESULT $1 no result (timeout or crash)"' _ > "$OUT"
sort "$OUT" -o "$OUT"
echo "$(grep -c ': PASS' "$OUT") PASS, $(grep -vc ': PASS' "$OUT") other of $(cases | wc -l)"
