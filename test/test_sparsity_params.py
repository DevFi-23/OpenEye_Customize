# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Step S1 of the sparsity split (doc/experiments/2026-11-30_split_sparsity_en.md): IACT_SPARSITY_EN / WGHT_SPARSITY_EN
in the Python parameters and in the generated parameters_FPGA.vh. No simulation."""
import pytest

from open_eye.open_eye_parameters import OpenEyeParameters, check_sparsity_pair
import open_eye.vh_file_creator as vh_file_creator

FLAGS = ("SPARSITY_EN", "IACT_SPARSITY_EN", "WGHT_SPARSITY_EN")


@pytest.fixture
def clean_env(monkeypatch):
    for name in FLAGS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize("sparsity", [None, "1", "0"])
def test_flags_follow_sparsity_en(clean_env, sparsity):
    if sparsity is not None:
        clean_env.setenv("SPARSITY_EN", sparsity)
    p = OpenEyeParameters()
    expected = 1 if sparsity in (None, "1") else 0
    assert (p.SPARSITY_EN, p.IACT_SPARSITY_EN, p.WGHT_SPARSITY_EN) == (expected,) * 3
    width = 12 if expected else 8
    assert (p.IACT_WOH_Bitwidth, p.WGHT_WOH_Bitwidth) == (width, width)
    assert p.WGHT_Trans_Bitwidth == width * p.PARALLEL_MACS


def test_explicit_equal_flags(clean_env):
    clean_env.setenv("SPARSITY_EN", "1")
    clean_env.setenv("IACT_SPARSITY_EN", "0")
    clean_env.setenv("WGHT_SPARSITY_EN", "0")
    p = OpenEyeParameters()
    assert (p.SPARSITY_EN, p.IACT_SPARSITY_EN, p.WGHT_SPARSITY_EN) == (0, 0, 0)
    assert (p.IACT_WOH_Bitwidth, p.WGHT_WOH_Bitwidth) == (8, 8)


def test_mixed_flags_step_s3(clean_env):
    """Step S3: (1, 0) builds (sparse activations, dense 8-bit weights); SPARSITY_EN follows the activations."""
    clean_env.setenv("IACT_SPARSITY_EN", "1")
    clean_env.setenv("WGHT_SPARSITY_EN", "0")
    p = OpenEyeParameters()
    assert (p.SPARSITY_EN, p.IACT_SPARSITY_EN, p.WGHT_SPARSITY_EN) == (1, 1, 0)
    assert (p.IACT_WOH_Bitwidth, p.WGHT_WOH_Bitwidth) == (12, 8)


def test_dense_iact_with_csc_weights_refused(clean_env):
    clean_env.setenv("IACT_SPARSITY_EN", "0")
    clean_env.setenv("WGHT_SPARSITY_EN", "1")
    with pytest.raises(ValueError, match="not supported"):
        OpenEyeParameters()


def test_check_sparsity_pair_values():
    check_sparsity_pair(1, 1)
    check_sparsity_pair(0, 0)
    check_sparsity_pair(1, 0)
    with pytest.raises(ValueError):
        check_sparsity_pair(0, 1)
    with pytest.raises(ValueError):
        check_sparsity_pair(2, 2)


@pytest.mark.parametrize("sparsity", ["1", "0"])
def test_fpga_vh_has_both_flags(clean_env, tmp_path, sparsity):
    clean_env.setenv("SPARSITY_EN", sparsity)
    path = tmp_path / "parameters_FPGA.vh"
    vh_file_creator.create_vh_file(OpenEyeParameters(), str(path), toplevel="OpenEye_FPGA")
    text = path.read_text()
    for name in FLAGS:
        assert f"parameter {name} = {sparsity},\n" in text
