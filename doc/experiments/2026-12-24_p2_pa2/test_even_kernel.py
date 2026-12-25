"""Bug #59: a convolution with an even kernel gives wrong outputs and the toolchain does not refuse it (older than P2).

venv/bin/python -m pytest -q -p no:cacheprovider doc/experiments/2026-12-24_p2_pa2/test_even_kernel.py
Kernel 5 x 5 passes; 4 x 4 and 6 x 6 fail with "4 of 4 feature maps differ from the reference" (about 1 minute)."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "test" / "cocotb_fpga"))
import test_conv_const as conv  # noqa: E402


@pytest.mark.parametrize("kernel,size", [(5, 8), (4, 8), (6, 12)])
def test_kernel(kernel, size, request, monkeypatch):
    monkeypatch.setenv("OPENEYE_SEED", "1")
    monkeypatch.setenv("OPENEYE_RUN_TAG", f"_evenk{kernel}")
    for name, value in dict(INPUT_SIZE_X=size, NUM_FILTERS=4, NUM_GLB_PSUM=4, KERNEL_SIZE_X=kernel, KERNEL_SIZE_Y=kernel).items():
        monkeypatch.setattr(conv, name, value)
    conv._run_conv_const("Convolution_Single", 8, 2, num_glb_iact=1, input_channels=4, request=request, input_height=size,
                         quant_amount=32, dma_bitwidth=64, random_data=True, expect_layers=1)
