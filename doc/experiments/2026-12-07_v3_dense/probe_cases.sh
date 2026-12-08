#!/bin/bash
# probe_cases.sh: converter RAM traces (probe_fc.py) of Dense layouts the live FC check fails on or never saw, then
# analyse_fc.py on all of them. From the repository root; 4 at a time; ids fcprobe_<name> are unique.
D=doc/experiments/2026-12-07_v3_dense
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
unset OPENEYE_SKIP_FC_WRITE_CHECK
cat > /tmp/fc_cases_$$.txt <<'EOC'
ktiles_i2 K=63 N=8 CR=1 IACT=2 WGHT=3 PM=2 CC=1
pe_rows_i4w1_os K=36 N=10 CR=2 IACT=4 WGHT=1 PM=2 CC=2 DF=output_stationary
equal_i4w4 K=48 N=10 CR=2 IACT=4 WGHT=4 PM=2 CC=2
one_pe_row_i4_os K=24 N=10 CR=2 IACT=4 WGHT=1 PM=2 CC=2 DF=output_stationary
banks1_cr1 K=36 N=10 CR=1 IACT=1 WGHT=3 PM=2 CC=1
k1568_i3 K=1568 N=10 CR=2 IACT=3 WGHT=3 PM=2 CC=2
EOC
xargs -P 4 -L 1 sh -c 'venv/bin/python '$D'/run_fc.py "$@" 2>&1 | grep RESULT' _ < /tmp/fc_cases_$$.txt
rm -f /tmp/fc_cases_$$.txt
python3 $D/analyse_fc.py test/.temp/fcprobe_*/fc_trace.jsonl
