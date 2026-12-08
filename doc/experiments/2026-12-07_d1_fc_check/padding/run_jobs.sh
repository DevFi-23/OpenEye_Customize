#!/bin/bash
# run_jobs.sh: the 4 regression FAILs of the first G2 run again with the padding rule (plain), and 5 Dense tests with
# the padding scrambler (pad_node.py), 6 at a time. From the repository root.
D=doc/experiments/2026-12-07_d1_fc_check
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset OPENEYE_SKIP_FC_WRITE_CHECK OPENEYE_CHECK_FC_WRITES OPENEYE_SIM OPENEYE_RUN_TAG
job() {
    kind=${1%%|*}; node=${1#*|}
    if [ "$kind" = plain ]; then
        r=$(timeout 7200 venv/bin/python -m pytest -q -p no:cacheprovider "$node" 2>&1 | tail -1)
    else
        r=$(timeout 7200 venv/bin/python $D/pad_node.py "$node" 2>&1 | tail -1)
    fi
    echo "$kind $node $r"
}
export -f job; export D
xargs -P 6 -I{} bash -c 'job "{}"' < $D/padding/jobs.txt > $D/padding/results.txt
