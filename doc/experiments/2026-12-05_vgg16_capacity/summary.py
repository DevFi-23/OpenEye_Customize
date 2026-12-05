# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Summary of capacity.json: per model and mode the blocked layers and the reasons, the MACs, weights, weight DMA
words and a cycle estimate (MACs / 38 + weight DMA words, calibrated on MNIST_REAL conv 14x14x32->64 and 7x7x64->64
in mode (1,0): 106,762 and 56,602 cycles measured, 104,280 and 56,750 estimated; doc/perf/activation_2026-12-02_mixed)."""
import collections
import json
import os
import sys

MAC_PER_CYCLE = 38
here = os.path.dirname(os.path.abspath(__file__))
results = json.load(open(os.path.join(here, sys.argv[1] if len(sys.argv) > 1 else "capacity.json")))
for r in results:
    for mode, entry in r["modes"].items():
        if entry["build_error"]:
            print("%-20s (%s,%s) BUILD ERROR %s" % (r["model"], mode[0], mode[1], entry["build_error"][:200]))
            continue
        layers = entry["layers"]
        reasons = collections.Counter()
        blocked = 0
        for it in layers:
            fails = [k for k, v in it["checks"].items() if v]
            blocked += bool(fails)
            reasons.update(fails)
        macs = sum(it.get("macs", 0) for it in layers)
        weights = sum(it.get("weights", 0) for it in layers if it.get("weights"))
        wdma = sum(it.get("trans_cycles_wght") or 0 for it in layers if "macs" in it)
        rows = max((it.get("wght_rows") or 0) for it in layers)
        convs = sum("Conv" in it["name"] for it in layers)
        est = macs / MAC_PER_CYCLE + wdma
        print("%-20s (%s,%s) layers %2d (conv %2d)  blocked %2d  MACs %6.1fM  weights %6.2fM  wght DMA %7.2fM  "
              "max rows %6d  est %6.2fM cycles  %s" % (r["model"], mode[0], mode[1], len(layers), convs, blocked,
                                                      macs / 1e6, weights / 1e6, wdma / 1e6, rows, est / 1e6,
                                                      dict(reasons)))
