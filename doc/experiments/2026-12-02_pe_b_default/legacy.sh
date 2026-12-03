#!/bin/bash
# legacy.sh <out dir>: the upstream PE / PE_cluster cocotb tests (outside regression.sh), 6 at a time, one line per test
# (<id> <last pytest line>) in <out dir>/results.txt. Run once with PE.v (before the switch) and once with pe_b. From the repository root.
out=${1:?out dir}; mkdir -p "$out"
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
: > "$out/ids.txt"
for f in test/cocotb_PE/test_PE.py test/cocotb_PE/test_PE_dense.py test/cocotb_PE_cluster/test_PE_CLUSTER.py \
         test/cocotb_PE_cluster/test_PE_CLUSTER_dense.py test/cocotb_PE_cluster/test_PE_CLUSTER_sparse.py \
         test/cocotb_PE_cluster/test_PE_CLUSTER_GEMM.py; do
  venv/bin/python -m pytest --collect-only -q -p no:cacheprovider "$f" | grep "::" >> "$out/ids.txt"
done
wc -l < "$out/ids.txt"
xargs -P 6 -I{} sh -c 'r=$(timeout 3600 venv/bin/python -m pytest -q -p no:cacheprovider "{}" 2>&1 | tail -1); echo "{} $r"' \
    < "$out/ids.txt" > "$out/results.txt"
grep -c " passed" "$out/results.txt"; grep -v " passed" "$out/results.txt"
