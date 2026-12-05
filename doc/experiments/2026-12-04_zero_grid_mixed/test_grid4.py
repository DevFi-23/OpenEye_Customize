"""pytest cases of doc/experiments/2026-12-04_zero_grid_mixed (weekly report 8): the one-layer zero grid of
2026-11-20 (doc/experiments/2026-11-20_act_wzero/test_grid.py, same shapes, seed and hooks) for the PE of this week,
pe_b, in two modes: sparse (1,1) (the 2026-11-20 grid was run with PE.v) and the new (1,0) (sparse activations,
dense 8-bit weights, step S3). Weight zeros 0 / 40 / 80 %, input zeros 0 / 20 / 40 / 60 / 80 %. Dense (0,0) is not
re-run: its cycle counts do not depend on zeros (doc/perf/zero_grid_2026-11-20, and Table 3 dense identical with pe_b).
Run through run4.py."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
sys.path.insert(0, os.path.join(REPO, "doc", "experiments", "2026-11-20_act_wzero"))
import test_conv_const as conv  # noqa: E402
from test_grid import SHAPES, HOOKS  # noqa: E402

WZ = ["0", "0.4", "0.8"]
AZ = ["0", "0.2", "0.4", "0.6", "0.8"]
MODES = {"sparse": ("1", "1"), "mixed": ("1", "0")}       # (SPARSITY_EN = iact, WGHT_SPARSITY_EN)
CASES = {f"g4_{s}_w{w}_a{a}_{m}": (s, w, a, m) for s in SHAPES for m in MODES for w in WZ for a in AZ}


@pytest.mark.parametrize("case", list(CASES))
def test_grid4(case, request, monkeypatch):
    shape, wzero, azero, mode = CASES[case]
    layer, width, height, channels, filters = SHAPES[shape]
    for name in HOOKS + ["IACT_SPARSITY_EN", "WGHT_SPARSITY_EN"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SPARSITY_EN", MODES[mode][0])
    monkeypatch.setenv("WGHT_SPARSITY_EN", MODES[mode][1])
    monkeypatch.setenv("OPENEYE_PROFILE", "1")
    monkeypatch.setenv("OPENEYE_SEED", "1")
    monkeypatch.setenv("OPENEYE_FAIL_ON_STALL", "400000")
    monkeypatch.setenv("OPENEYE_WGHT_ZERO_FRACTION", wzero)
    monkeypatch.setenv("OPENEYE_WGHT_ZERO_DENSE", "1")
    monkeypatch.setenv("OPENEYE_IACT_ZERO_FRACTION", azero)
    monkeypatch.setattr(conv, "INPUT_SIZE_X", width)
    monkeypatch.setattr(conv, "NUM_FILTERS", filters)
    monkeypatch.setattr(conv, "NUM_GLB_PSUM", 4)
    monkeypatch.setattr(conv, "NUM_GLB_WGHT", 3)
    conv._run_conv_const(layer, 8, 2, num_glb_iact=1, input_channels=channels, request=request,
                         input_height=height, quant_amount=32, dma_bitwidth=64, random_data=True, expect_layers=1)
