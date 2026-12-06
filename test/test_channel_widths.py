# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Step V1 of doc/experiments/2026-12-06_vgg16_blockers.md (2026-12-06): the build parameters CHANNEL_CYCLE_WIDTH and
IACT_BUFFER_ADDR_WIDTH (parameters, parameters_FPGA.vh, regmap field widths, status word count) and the overflow guard
of generator.pack_registers (a value that does not fit its field used to reach the RTL truncated). No simulation."""
import io
import contextlib
import os

import pytest

from open_eye import generator
from open_eye import layer_parameters as lp
from open_eye.open_eye_parameters import OpenEyeParameters
import open_eye.vh_file_creator as vh_file_creator

REGMAP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cocotb_fpga")
ENVS = ("CHANNEL_CYCLE_WIDTH", "IACT_BUFFER_ADDR_WIDTH", "DMA_BITWIDTH", "CLUSTER_ROWS", "CLUSTER_COLUMNS",
        "BRANCHES", "BUFFER_WIDTH_WGHT")
IACT_FIELDS = ("iact_buffer_words_per_write", "iact_read_inc_0", "iact_read_inc_1", "iact_read_inc_2", "iact_read_inc_3",
               "iact_read_inc_4", "iact_write_limit_0", "iact_write_inc_0", "iact_write_inc_1", "iact_write_inc_2")


@pytest.fixture
def clean_env(monkeypatch):
    for name in ENVS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def widths():
    with contextlib.redirect_stdout(io.StringIO()):
        transmissions, _ = generator.layout_registers(REGMAP_DIR)
    return {reg["name"]: reg["width"] for regs in transmissions for reg in regs}, len(transmissions)


def test_defaults(clean_env):
    p = OpenEyeParameters()
    assert (p.CHANNEL_CYCLE_WIDTH, p.IACT_BUFFER_ADDR_WIDTH) == (10, 13)
    width, _ = widths()
    assert width["iact_channel_max_cycles"] == 10
    assert all(width[name] == 13 for name in IACT_FIELDS)


@pytest.mark.parametrize("name, value", [("CHANNEL_CYCLE_WIDTH", "7"), ("CHANNEL_CYCLE_WIDTH", "17"),
                                         ("IACT_BUFFER_ADDR_WIDTH", "12"), ("IACT_BUFFER_ADDR_WIDTH", "17")])
def test_out_of_range(clean_env, name, value):
    clean_env.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        OpenEyeParameters()


def test_fields_follow_parameters(clean_env):
    clean_env.setenv("CHANNEL_CYCLE_WIDTH", "12")
    clean_env.setenv("IACT_BUFFER_ADDR_WIDTH", "14")
    width, _ = widths()
    assert width["iact_channel_max_cycles"] == 12
    assert all(width[name] == 14 for name in IACT_FIELDS)


@pytest.mark.parametrize("rows", [1, 2, 3, 4])
@pytest.mark.parametrize("columns", [1, 2, 3, 4])
@pytest.mark.parametrize("branches", [1, 2])
def test_status_words_unchanged_at_dma64(clean_env, rows, columns, branches):
    """The 10-bit channel field keeps 14 status words at DMA 64 bit (every platform of the fork), as the 8-bit one."""
    clean_env.setenv("DMA_BITWIDTH", "64")
    clean_env.setenv("CLUSTER_ROWS", str(rows))
    clean_env.setenv("CLUSTER_COLUMNS", str(columns))
    clean_env.setenv("BRANCHES", str(branches))
    clean_env.setenv("BUFFER_WIDTH_WGHT", "13")
    assert widths()[1] == 14


def test_vh_file(clean_env, tmp_path):
    clean_env.setenv("CHANNEL_CYCLE_WIDTH", "11")
    clean_env.setenv("IACT_BUFFER_ADDR_WIDTH", "14")
    path = tmp_path / "parameters_FPGA.vh"
    vh_file_creator.create_vh_file(OpenEyeParameters(), str(path), toplevel="OpenEye_FPGA")
    text = path.read_text()
    assert "parameter CHANNEL_CYCLE_WIDTH = 11," in text
    assert "parameter IACT_BUFFER_ADDR_WIDTH = 14," in text


def test_guard_channel_field(clean_env):
    # pooling with 256 channels: iact_channel_max_cycles = 256 (B4)
    generator.pack_registers({"iact_channel_max_cycles": 256}, REGMAP_DIR)          # 10 bit: fits
    clean_env.setenv("CHANNEL_CYCLE_WIDTH", "8")
    with pytest.raises(NotImplementedError, match="iact_channel_max_cycles = 256 > 255"):
        generator.pack_registers({"iact_channel_max_cycles": 256}, REGMAP_DIR)
    generator.pack_registers({"iact_channel_max_cycles": 255}, REGMAP_DIR)


def test_guard_any_field(clean_env):
    with pytest.raises(NotImplementedError, match="trans_cycles_wght = 65536 > 65535"):
        generator.pack_registers({"trans_cycles_wght": 1 << 16}, REGMAP_DIR)
    # negative values keep the old two's complement packing
    generator.pack_registers({"psum_pagu_cs_limit_3": -1}, REGMAP_DIR)


@pytest.mark.parametrize("name, value", [("iact_write_inc_1", 430848), ("needed_x_cls_reg", 4),
                                         ("start_param_array", 255), ("psum_pagu_cs_limit_2", 55),
                                         ("iact_channels_per_pe_next_layer", 1568), ("wght_cycles_reg", 1024),
                                         ("iact_needed_cycles", 2048)])
def test_guard_harmless_fields(clean_env, name, value):
    """Fields that overflow on models that run bit-exact (MNIST, doc/experiments/2026-12-06_vgg16_blockers.md)."""
    generator.pack_registers({name: value}, REGMAP_DIR)


@pytest.mark.parametrize("name, value", [("start_param_array", 0b10110), ("iact_channels_per_pe_next_layer", 20)])
def test_guard_harmless_fields_checked(clean_env, name, value):
    """A cluster mask that is not 2^k - 1, and a channel count that wraps to 4 (the RTL compares it with 4)."""
    clean_env.setenv("CLUSTER_ROWS", "2")         # MNIST platform: start_param_array 4 bit
    clean_env.setenv("CLUSTER_COLUMNS", "2")
    with pytest.raises(NotImplementedError, match=name):
        generator.pack_registers({name: value}, REGMAP_DIR)


def _platform(env, rows, columns):
    env.setenv("CLUSTER_ROWS", str(rows))
    env.setenv("CLUSTER_COLUMNS", str(columns))


@pytest.mark.parametrize("rows, columns, value, ok", [
    (1, 2, 4, True),     # Table 3 CR 1: 4 in the 2-bit field is 0; rotating 2 clusters by 4 or by 0 is the same
    (1, 2, 5, True),     # 5 -> 1: a rotation by 1 either way
    (1, 1, 2, True),     # one cluster: every rotation is the identity
    (2, 3, 9, False),    # 6 clusters, 3-bit field: 9 -> 1, a rotation by 1 instead of 3
    (2, 3, 14, False),   # 14 -> 6: a rotation by 0 instead of 2
])
def test_guard_cluster_per_conv_cycle(clean_env, rows, columns, value, ok):
    """OpenEye_FPGA.v rotates the CLUSTERS-bit mask conv_array_reg by cluster_per_conv_cycle: a cut value must rotate
    by the same amount (Table 3 CR 1 tripped the first version of the guard, 2026-12-06)."""
    _platform(clean_env, rows, columns)
    if ok:
        generator.pack_registers({"cluster_per_conv_cycle": value}, REGMAP_DIR)
    else:
        with pytest.raises(NotImplementedError, match="cluster_per_conv_cycle"):
            generator.pack_registers({"cluster_per_conv_cycle": value}, REGMAP_DIR)


@pytest.mark.parametrize("rows, columns, values, ok", [
    (2, 2, {"psum_pagu_cs_limit_2": 55}, True),                                   # MNIST layer 0: increments 0/1/0/0
    (2, 2, {"psum_pagu_cs_limit_2": 55, "psum_pagu_cs_inc_1": 1}, True),          # a lower level's increment: no matter
    (2, 2, {"psum_pagu_cs_limit_2": 55, "psum_pagu_cs_inc_2": 1}, False),
    (2, 2, {"psum_pagu_cs_limit_2": 55, "psum_pagu_cs_inc_3": 2}, False),
    (8, 2, {"psum_pagu_cs_limit_3": 27, "psum_pagu_cs_inc_0": 8, "psum_pagu_cs_inc_2": 1}, True),   # Table 3 CR 8
    (8, 2, {"psum_pagu_cs_limit_3": 27, "psum_pagu_cs_inc_3": 8}, False),
    (2, 2, {"psum_pagu_cs_limit_1": 195, "psum_pagu_cs_inc_1": 1}, False),
    (1, 1, {"psum_pagu_cs_limit_1": 195, "psum_pagu_cs_inc_1": 1}, True),         # one cluster: cascade unused
    (2, 2, {"psum_pagu_cs_limit_0": 16}, True),
    (2, 2, {"psum_pagu_cs_limit_0": 16, "psum_pagu_cs_inc_0": 1}, False),
])
def test_guard_psum_select_limits(clean_env, rows, columns, values, ok):
    """Write-back cluster select of psum_pipeline: the limit of level k matters only when the increment of level k or
    of a level above is not 0, and only with more than one cluster."""
    _platform(clean_env, rows, columns)
    name = next(key for key in values if "limit" in key)
    if ok:
        generator.pack_registers(values, REGMAP_DIR)
    else:
        with pytest.raises(NotImplementedError, match=name):
            generator.pack_registers(values, REGMAP_DIR)


@pytest.mark.parametrize("values, ok", [
    ({"iact_size_c": 4104, "psum_size_x": 4096, "fully_connected_layer": 1}, True),     # test_dense_input k4096_cr2
    ({"iact_size_c": 8136, "psum_size_x": 8136, "fully_connected_layer": 1}, True),     # k8136_cr2
    ({"iact_size_c": 4104, "fully_connected_layer": 0}, False),                         # Conv with 4104 channels
    ({"psum_size_x": 4096}, False),                                                     # Conv 4096 pixels wide
    ({"psum_size_x": 4096, "fully_connected_layer": 1, "max_pooling": 1}, False),
])
def test_guard_dense_sizes(clean_env, values, ok):
    """iact_size_c and psum_size_x (12 bit) overflow on Dense layers with K >= 4096 (test_dense_input, bit-exact since
    #50); no RTL reads them for a fully connected layer (G1 of 2026-12-06 tripped the guard on them)."""
    if ok:
        generator.pack_registers(values, REGMAP_DIR)
    else:
        with pytest.raises(NotImplementedError, match=next(k for k in values if "size" in k)):
            generator.pack_registers(values, REGMAP_DIR)


def test_overflowing_fields_lists_harmless_ones(clean_env):
    with contextlib.redirect_stdout(io.StringIO()):
        transmissions, _ = generator.layout_registers(REGMAP_DIR)
    over = generator.overflowing_fields({"needed_x_cls_reg": 4, "trans_cycles_wght": 1 << 16, "filters": 3},
                                        transmissions)
    assert sorted(over) == [("needed_x_cls_reg", 4, 2, True), ("trans_cycles_wght", 1 << 16, 16, False)]


class _Layer:
    layer_name = "Convolution2D"
    iact_buffer_words_per_write = 13056       # conv 32 x 32 x 64 (VGG16-CIFAR layer 1)


def test_iact_buffer_guard_follows_parameter(clean_env):
    with pytest.raises(NotImplementedError, match="IACT_BUFFER_ADDR_WIDTH=14"):
        lp.check_iact_buffer(_Layer())                                          # default 13 bit
    clean_env.setenv("IACT_BUFFER_ADDR_WIDTH", "14")
    assert lp.check_iact_buffer(_Layer(), OpenEyeParameters()) == 13056
