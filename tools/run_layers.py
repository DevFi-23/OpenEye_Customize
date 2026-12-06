#!/usr/bin/env python3
# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Simulate the layers of one test case separately and in parallel (idea of upstream 5a09d85, rewritten for dev).

Each layer n runs as its own pytest process of the given test with
  OPENEYE_LAYER_ONLY=n        the testbench computes the reference of the layers before n in Python only, writes layer
                              n's input into the on-chip iact buffer (BUFFER_A, backdoor, the image the iact buffer
                              check of the full run expects), sends only layer n's stream and checks what layer n
                              produces (the output stream for the last layer, the iact buffer otherwise);
  OPENEYE_RUN_TAG=_layer<n>   its own directory test/.temp/<test id>_layer<n>/, so the runs do not share files.
A deep model then takes about the time of its slowest layer plus the Python set-up instead of the sum, and one layer
can be rerun alone while debugging. Every run still builds the whole model and computes the reference of the layers
before n in Python (MNIST: about 25 s alone, 50 s with 6 at a time), so a model whose layers simulate in seconds gains
little (doc/experiments/2026-12-06_v1_widths.md). The cycles of an isolated layer are the full run's per-layer cycles
less 3 (MNIST 6/6; layer 0 equal): the full run counts a layer from the main FSM's entry into GET_PARAMETERS, the
isolated run from its first accepted word; the layers do not overlap. The full run stays the reference: an isolated
layer skips the on-chip hand-over from the previous layer (psums -> iact buffer), where several bugs were (#25, #49).

Usage (from the repository root, with the project venv):
  venv/bin/python tools/run_layers.py "test/cocotb_fpga/test_profile.py::test_profile_model[model_mnist_real_c2]"
  venv/bin/python tools/run_layers.py <test id> --layers 2,3 --jobs 2
  OPENEYE_SIM=verilator venv/bin/python tools/run_layers.py <test id> --jobs 6 --profile \
      --compare doc/perf/baseline_2026-11-18/model_mnist_real_c2.json      # cycles next to a full run's
Without --layers, a first run with OPENEYE_LAYER_COUNT_ONLY=1 (tag _count; builds the model, no simulation) gives the
layer count. Logs: test/.temp/run_layers_logs/. Exit status 1 when a layer fails.
"""

import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_DIR = os.path.join(REPO, "test", ".temp")
LOG_DIR = os.path.join(TEMP_DIR, "run_layers_logs")
PYTHON = os.path.join(REPO, "venv", "bin", "python")


def sim_dir(test_id, tag):
    """test/.temp directory of a run: the runners name it after the pytest node id (test_conv_const.sim_dir)."""
    nodeid = test_id[2:] if test_id.startswith("./") else test_id   # pytest node id, relative to the repository root
    nodeid = nodeid.replace("::", "_").replace("/", "_").replace("[", "_").replace("]", "_")
    return os.path.join(TEMP_DIR, nodeid + tag)


def run_pytest(test_id, env_extra, log_name):
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", **env_extra)
    os.makedirs(LOG_DIR, exist_ok=True)
    log = os.path.join(LOG_DIR, log_name + ".log")
    start = time.time()
    with open(log, "w") as out:
        proc = subprocess.run([PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider", test_id],
                              cwd=REPO, env=env, stdout=out, stderr=subprocess.STDOUT)
    with open(log) as f:
        lines = [line.rstrip() for line in f if line.strip()]
    return proc.returncode, time.time() - start, (lines[-1] if lines else ""), log


def layer_count(test_id):
    code, seconds, last, log = run_pytest(test_id, {"OPENEYE_LAYER_COUNT_ONLY": "1", "OPENEYE_RUN_TAG": "_count"},
                                          "count")
    path = os.path.join(sim_dir(test_id, "_count"), "layers.json")
    if not os.path.exists(path):
        sys.exit(f"no layer count ({path} missing; {last}); see {log}")
    with open(path) as f:
        return json.load(f)["layers"]


def layer_cycles(test_id, n):
    """Cycles of the simulated layer from profile.json (OPENEYE_PROFILE), or None. An isolated run profiles one layer
    and counts from its first accepted DMA word. The profiler closes its counters with an output word, so a layer that
    is not the last (its result stays on chip) keeps total_cycles 0; its cycles then run up to the main FSM's return to
    GET_PARAMETERS (layer_starts[1]), the boundary the full run uses between two layers. The last layer: total_cycles
    (up to its last output word, as in the full run)."""
    path = os.path.join(sim_dir(test_id, f"_layer{n}"), "profile.json")
    try:
        with open(path) as f:
            profile = json.load(f)
    except (OSError, ValueError):
        return None
    starts = profile.get("layer_starts") or []
    if len(starts) > 1:
        return starts[1] - starts[0]
    layers = profile.get("layers") or []
    return layers[0].get("total_cycles") if layers else None


def full_run_cycles(path):
    """Per-layer cycles of a full run's profile.json (e.g. doc/perf/baseline_2026-11-18/model_mnist_real_c2.json)."""
    with open(path) as f:
        return {int(layer["index"]): layer.get("total_cycles") for layer in json.load(f).get("layers") or []}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("test_id", help="pytest node id of a cocotb_fpga test, e.g. "
                                        "test/cocotb_fpga/test_profile.py::test_profile_model[model_mnist_real_c2]")
    parser.add_argument("--layers", help="comma-separated layer numbers (default: every layer)")
    parser.add_argument("--jobs", type=int, default=4, help="parallel simulations (default 4; 7 GB RAM: at most 6-8)")
    parser.add_argument("--profile", action="store_true", help="set OPENEYE_PROFILE=1 and report each layer's cycles")
    parser.add_argument("--compare", metavar="PROFILE_JSON",
                        help="profile.json of a full run of the same test: its per-layer cycles next to the isolated ones")
    args = parser.parse_args()

    if args.layers:
        layers = [int(v) for v in args.layers.split(",")]
    else:
        count = layer_count(args.test_id)
        layers = list(range(count))
        print(f"{args.test_id}: {count} layers", flush=True)
    extra = {"OPENEYE_PROFILE": "1"} if args.profile else {}
    full = full_run_cycles(args.compare) if args.compare else {}

    start = time.time()
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = {pool.submit(run_pytest, args.test_id,
                               dict(extra, OPENEYE_LAYER_ONLY=str(n), OPENEYE_RUN_TAG=f"_layer{n}"), f"layer{n}"): n
                   for n in layers}
        for future in concurrent.futures.as_completed(futures):
            n = futures[future]
            code, seconds, last, log = future.result()
            results[n] = (code, seconds, last, log)
            print(f"layer {n}: {'PASS' if code == 0 else 'FAIL'} ({seconds:.0f} s) {last}", flush=True)
    wall = time.time() - start

    print()
    print("| layer | result | wall s | cycles | full run | log |")
    print("|---:|---|---:|---:|---:|---|")
    for n in layers:
        code, seconds, last, log = results[n]
        cycles = layer_cycles(args.test_id, n) if args.profile else None
        ref = full.get(n)
        ref_text = "-" if ref is None else (f"{ref}" if cycles is None else f"{ref} ({cycles - ref:+d})")
        print(f"| {n} | {'PASS' if code == 0 else 'FAIL'} | {seconds:.0f} | {cycles if cycles is not None else '-'} | "
              f"{ref_text} | {os.path.relpath(log, REPO)} |")
    total = sum(r[1] for r in results.values())
    print(f"\n{len(layers)} layers, {sum(1 for r in results.values() if r[0] == 0)} passed; wall {wall:.0f} s "
          f"(sum of the layer runs {total:.0f} s, {args.jobs} at a time)")
    return 0 if all(r[0] == 0 for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
