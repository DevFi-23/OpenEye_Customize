# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""cocotb module: the unmodified OpenEye_FPGA_tb, with onnx2model.get_model wrapped so that every layer with a fused
ReLU requantizes to nearest (activation_round -> act_round = 1: the quantizer adds 2^(shift-1) before the shift; the RTL
does this in every activation mode, onnx2model sets it only for Leaky ReLU, SiLU and hard-swish). Checks on the RTL that
ReLU + act_round is bit-exact with the testbench reference (doc/experiments/2026-12-10_sparsity_sweep.md). No RTL or
testbench change; run through run_round_relu.py."""
import cocotb

import OpenEye_FPGA_tb as tb

_get_model = tb.o2m.get_model


def _get_model_round(*args, **kw):
    model = _get_model(*args, **kw)
    for layer in model:
        if getattr(layer, "has_relu", False):
            layer.activation_round = True
    tb.logger.info("round_relu_tb: act_round on %d ReLU layers", sum(bool(getattr(l, "has_relu", False))
                                                                    for l in model))
    return model


tb.o2m.get_model = _get_model_round


@cocotb.test()
async def round_test(dut):
    await tb.start_test_fpga.func(dut)
