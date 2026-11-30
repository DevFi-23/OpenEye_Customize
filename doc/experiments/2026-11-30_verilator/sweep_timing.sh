#!/bin/bash
# sweep_timing.sh <icarus|verilator> <out dir> [jobs]: the 28 runs of the 2026-11-27 channel sweep
# (doc/experiments/2026-11-27_channels_zero_skip/test_chz.py), <jobs> at a time (default 4), with the chosen simulator.
# Verilator uses a fresh cache in <out dir>/cache, so its two builds (sparse, dense) are part of the time. Writes
# <out dir>/wall.txt, per-case logs and the profiles (<case>.json) for compare_sweep.py. From the repository root.
SIM=$1; OUT=$2; JOBS=${3:-4}
T=doc/experiments/2026-11-27_channels_zero_skip/test_chz.py
mkdir -p "$OUT"
export PATH=$PWD/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OPENEYE_SIM=$SIM OPENEYE_VERILATOR_CACHE=$PWD/$OUT/cache
cases=$(venv/bin/python -c "
import sys; sys.path.insert(0, 'doc/experiments/2026-11-27_channels_zero_skip'); import test_chz; print(' '.join(test_chz.CASES))")
start=$(date +%s)
printf '%s\n' $cases | xargs -P "$JOBS" -I{} sh -c \
  "s=\$(date +%s); venv/bin/python -m pytest -q -p no:cacheprovider '$T::test_chz[{}]' > '$OUT/{}.log' 2>&1; \
   echo \"{} rc=\$? \$(( \$(date +%s) - s )) s\" >> '$OUT/cases.txt'"
echo "$SIM wall $(( $(date +%s) - start )) s, $JOBS jobs" > "$OUT/wall.txt"
for c in $cases; do
  p=test/.temp/doc_experiments_2026-11-27_channels_zero_skip_test_chz.py_test_chz_${c}_/profile.json
  [ -f "$p" ] && cp "$p" "$OUT/$c.json"
done
cat "$OUT/wall.txt"
