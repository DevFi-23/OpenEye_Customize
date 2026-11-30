"""One dev conv layer (14x14x16 -> 32, CR 2 X 4 Y 3, sparse, seed 1, profiler) under Verilator 5.044 instead of
Icarus, to time it against the Icarus run of the same case (83.5 s, 2026-11-29) and compare the cycles."""
import os, sys, time, json
import pytest
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
sys.path.insert(0, os.path.join(REPO, "test", "cocotb_fpga"))
import cocotb_test.simulator
import test_conv_const as conv

SIM = os.environ.get("DEV_SIM", "verilator")
OPT = os.environ.get("DEV_VOPT", "3")   # 3: -O3 / C++ -O3 (upstream's flags); 1: Verilator default / C++ -O1
real = cocotb_test.simulator.run


def run(**kw):
    if SIM == "verilator":
        kw["simulator"] = "verilator"
        opt = ["-O3", "-CFLAGS", "-O3"] if OPT == "3" else ["-CFLAGS", "-O1"]
        kw["compile_args"] = ["-Wno-fatal", "--x-assign", "fast", "--x-initial", "fast"] + opt + [f"-I{kw['sim_build']}"]
    return real(**kw)


@pytest.mark.parametrize("sparse", ["1"])
def test_v(sparse, request, monkeypatch):
    monkeypatch.setattr(cocotb_test.simulator, "run", run)
    for name in ("OPENEYE_ACTIVATION", "OPENEYE_WGHT_ZERO_FRACTION", "OPENEYE_WGHT_LAYOUT", "OPENEYE_FORCE_RAW_WGHT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SPARSITY_EN", sparse)
    monkeypatch.setenv("OPENEYE_SEED", "1")
    monkeypatch.setenv("OPENEYE_PROFILE", "1")
    monkeypatch.setattr(conv, "INPUT_SIZE_X", 14)
    monkeypatch.setattr(conv, "NUM_FILTERS", 32)
    monkeypatch.setattr(conv, "NUM_GLB_PSUM", 4)
    monkeypatch.setattr(conv, "NUM_GLB_WGHT", 3)
    t = time.time()
    try:
        conv._run_conv_const("Convolution_Single", 8, 2, num_glb_iact=1, input_channels=16, request=request,
                             input_height=14, quant_amount=32, dma_bitwidth=64, random_data=True, expect_layers=1)
    finally:
        print(f"\nTIMING sim={SIM} opt={OPT}: {time.time()-t:.1f} s")
