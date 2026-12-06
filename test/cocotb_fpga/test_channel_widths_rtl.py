# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Step V1 of doc/experiments/2026-12-06_vgg16_blockers.md (2026-12-06), system level, default build.

B3: the channel-batch counter of OpenEye_FPGA.v (iact_channels_counter, router_configurator) was 5 bits while
iact_channel_max_cycles = channels / 4 at a convolution: a convolution with 256 input channels gave 97 of 128 outputs
wrong, silently. B4: the field iact_channel_max_cycles was 8 bits and is the channel count at a pooling layer, so a
pooling with 256 channels counted wrong. Both are CHANNEL_CYCLE_WIDTH (10) bits now. Random data, seed 1.
The 14-bit iact buffer (IACT_BUFFER_ADDR_WIDTH, conv 32 x 32 x 64) is checked on Verilator only
(doc/experiments/2026-12-06_v1_widths/v1_cases.sh): about 13,000 words per pass are slow on Icarus.
"""
import pytest

import test_conv_const as tc


def test_conv_256_channels(request, monkeypatch):
    """64 channel batches: the 5-bit counter wrapped at 32 and never met 63."""
    monkeypatch.setenv("OPENEYE_SEED", "1")
    monkeypatch.setattr(tc, "INPUT_SIZE_X", 8)
    monkeypatch.setattr(tc, "NUM_FILTERS", 4)
    tc._run_conv_const("Convolution_Single", 8, 2, num_glb_iact=1, input_channels=256, request=request,
                       input_height=4, random_data=True, expect_layers=1)


def test_pool_256_channels(request, monkeypatch):
    """Conv 4 -> 256, max pooling over 256 channels (iact_channel_max_cycles = 256), conv 256 -> 4."""
    monkeypatch.setenv("OPENEYE_SEED", "1")
    monkeypatch.setenv("OUTPUT_SIZE", "4")
    monkeypatch.setattr(tc, "INPUT_SIZE_X", 8)
    monkeypatch.setattr(tc, "NUM_FILTERS", 256)
    tc._run_conv_const("Conv_Pool_Conv_Out", 8, 2, num_glb_iact=1, input_channels=4, request=request,
                       input_height=4, random_data=True, expect_layers=3)
