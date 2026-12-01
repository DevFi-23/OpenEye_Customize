"""batch.py <out_dir> [jobs] [suite ...]: run the cases of step S2.0 with run_bubbles.py, `jobs` at a time (default 6),
longest suites first. Suites (default all, in this order):
  model  3 whole models, sparse              (doc/perf/baseline_2026-11-18)
  conv   9 single layers, sparse             (same baseline)
  paper  Table 3, 16 configurations, sparse  (doc/perf/paper_table3_2026-11-18)
  relu   Table 3 with ReLU, sparse           (doc/perf/paper_table3_2026-11-18_relu_sparse)
  dense  Table 3, 16 configurations, dense   (doc/perf/paper_table3_2026-11-18_dense)
Every case has its own test id (s20_...), so no two runs share a test/.temp directory. Logs (they contain absolute
paths, not for the repository) go to test/.temp/s20_logs/. From the repository root:
  venv/bin/python doc/experiments/2026-12-01_s2_0_bubbles/batch.py doc/experiments/2026-12-01_s2_0_bubbles/results 6"""
import concurrent.futures
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
from test_profile import CASES, MODEL_CASES, PAPER_CONFIGS  # noqa: E402

LOGS = os.path.join(REPO, "test", ".temp", "s20_logs")
SUITES = {
    "model": [("model", c, "s") for c in MODEL_CASES],
    "conv": [("conv", c, "s") for c in CASES],
    "paper": [("paper", c, "s") for c in PAPER_CONFIGS],
    "relu": [("relu", c, "s") for c in PAPER_CONFIGS],
    "dense": [("paper", c, "d") for c in PAPER_CONFIGS],
}


def run(job, out_dir):
    suite, case, mode = job
    name = f"{suite}_{case}_{mode}"
    start = time.time()
    with open(os.path.join(LOGS, f"{name}.log"), "w") as log:
        rc = subprocess.run([sys.executable, os.path.join(HERE, "run_bubbles.py"), suite, case, mode, out_dir],
                            cwd=REPO, env=dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
                            stdout=log, stderr=subprocess.STDOUT).returncode
    return name, rc, time.time() - start


def main():
    out_dir = os.path.abspath(sys.argv[1])
    jobs = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    suites = sys.argv[3:] or list(SUITES)
    todo = [j for s in suites for j in SUITES[s]]
    os.makedirs(LOGS, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)
    print(f"{time.strftime('%F %T')} {len(todo)} cases, {jobs} at a time", flush=True)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for name, rc, sec in pool.map(lambda j: run(j, out_dir), todo):
            status = open(os.path.join(out_dir, name, "status.txt")).read().strip() \
                if os.path.exists(os.path.join(out_dir, name, "status.txt")) else f"no status (rc {rc})"
            print(f"{time.strftime('%F %T')} {name}: {status} ({sec:.0f} s)", flush=True)
    print(f"{time.strftime('%F %T')} done", flush=True)


if __name__ == "__main__":
    main()
