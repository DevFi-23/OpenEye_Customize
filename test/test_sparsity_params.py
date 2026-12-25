# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Step S1 of the sparsity split (doc/experiments/2026-11-30_split_sparsity_en.md): IACT_SPARSITY_EN / WGHT_SPARSITY_EN
in the Python parameters and in the generated parameters_FPGA.vh; since 2026-12-05 also (0, 1) and the runtime formats
(SPARSITY_RUNTIME_EN, open_eye.layer_formats; doc/experiments/2026-12-05_runtime_sparsity.md) and since 2026-12-23
PASS_OVERLAP (doc/experiments/2026-12-23_p2_design.md). No simulation."""
import pytest

from open_eye.open_eye_parameters import OpenEyeParameters, check_sparsity_pair
import open_eye.layer_formats as lf
import open_eye.vh_file_creator as vh_file_creator

FLAGS = ("SPARSITY_EN", "IACT_SPARSITY_EN", "WGHT_SPARSITY_EN")
ENVS = FLAGS + ("SPARSITY_RUNTIME_EN", "OPENEYE_LAYER_MODES", "PASS_OVERLAP")


@pytest.fixture
def clean_env(monkeypatch):
    for name in ENVS:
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


def test_dense_iact_with_csc_weights_builds(clean_env):
    """(0, 1): dense activations with CSC weights, allowed since 2026-12-05 (pe_b handles it; only PE.v did not)."""
    clean_env.setenv("IACT_SPARSITY_EN", "0")
    clean_env.setenv("WGHT_SPARSITY_EN", "1")
    p = OpenEyeParameters()
    assert (p.SPARSITY_EN, p.IACT_SPARSITY_EN, p.WGHT_SPARSITY_EN) == (0, 0, 1)
    assert (p.IACT_WOH_Bitwidth, p.WGHT_WOH_Bitwidth) == (8, 12)


def test_check_sparsity_pair_values():
    for pair in ((1, 1), (0, 0), (1, 0), (0, 1)):
        check_sparsity_pair(*pair)
    with pytest.raises(ValueError):
        check_sparsity_pair(2, 2)


def test_runtime_flag(clean_env):
    assert OpenEyeParameters().SPARSITY_RUNTIME_EN == 0
    clean_env.setenv("SPARSITY_RUNTIME_EN", "1")
    assert OpenEyeParameters().SPARSITY_RUNTIME_EN == 1
    clean_env.setenv("SPARSITY_RUNTIME_EN", "2")
    with pytest.raises(ValueError):
        OpenEyeParameters()


def test_pass_overlap_flag(clean_env, tmp_path):
    for value in (None, "0", "1", "2"):
        if value is not None:
            clean_env.setenv("PASS_OVERLAP", value)
        p = OpenEyeParameters()
        assert p.PASS_OVERLAP == int(value or 0)
        path = tmp_path / f"parameters_{value}.vh"
        vh_file_creator.create_vh_file(p, str(path), toplevel="OpenEye_FPGA")
        assert f"parameter PASS_OVERLAP = {int(value or 0)},\n" in path.read_text()
    clean_env.setenv("PASS_OVERLAP", "3")
    with pytest.raises(ValueError, match="PASS_OVERLAP"):
        OpenEyeParameters()


def test_layer_view_dense_weights(clean_env):
    """A dense-weight layer on CSC hardware maps its weights as a WGHT_SPARSITY_EN = 0 build; activations unchanged."""
    clean_env.setenv("SPARSITY_RUNTIME_EN", "1")
    p = OpenEyeParameters()
    assert lf.layer_view(p, "11") is p and lf.layer_view(p, None) is p
    v = lf.layer_view(p, "10")
    assert v is not p and p.WGHT_SPARSITY_EN == 1 and p.WGHT_Trans_Bitwidth == 24     # hardware object untouched
    assert (v.WGHT_SPARSITY_EN, v.WGHT_WOH_Bitwidth, v.WGHT_Trans_Bitwidth) == (0, 8, 16)
    assert (v.IACT_SPARSITY_EN, v.IACT_WOH_Bitwidth, v.IACT_Trans_Bitwidth) == (1, 12, 24)
    assert lf.format_registers(v) == {"layer_iact_dense": 0, "layer_wght_dense": 1}
    assert lf.format_registers(p) == {"layer_iact_dense": 0, "layer_wght_dense": 0}
    v = lf.layer_view(p, "01")
    assert (v.IACT_WOH_Bitwidth, v.WGHT_SPARSITY_EN, v.WGHT_Trans_Bitwidth) == (12, 1, 24)
    assert lf.format_registers(v) == {"layer_iact_dense": 1, "layer_wght_dense": 0}
    assert lf.layer_code(v) == "01"
    v = lf.layer_view(p, "00")
    assert lf.format_registers(v) == {"layer_iact_dense": 1, "layer_wght_dense": 1} and lf.layer_code(v) == "00"


def test_layer_view_refusals(clean_env):
    p = OpenEyeParameters()                                   # (1, 1) without the runtime switch
    with pytest.raises(ValueError, match="SPARSITY_RUNTIME_EN"):
        lf.layer_view(p, "10")
    clean_env.setenv("WGHT_SPARSITY_EN", "0")                 # (1, 0) hardware: CSC weights impossible
    clean_env.setenv("SPARSITY_RUNTIME_EN", "1")
    p = OpenEyeParameters()
    with pytest.raises(ValueError, match="WGHT_SPARSITY_EN=0"):
        lf.layer_view(p, "11")
    assert lf.layer_view(p, "10") is p                         # its own formats
    with pytest.raises(ValueError):
        lf.parse_code("2")


def test_layer_codes_policy(clean_env):
    clean_env.setenv("SPARSITY_RUNTIME_EN", "1")
    p = OpenEyeParameters()
    names = ["Convolution", "Pooling", "Convolution", "Dense"]
    assert lf.layer_codes(p, names, "") == ["11"] * 4
    assert lf.layer_codes(p, names, "10") == ["10", "11", "10", "10"]          # pooling keeps the hardware's
    assert lf.layer_codes(p, names, "11,-,10,00") == ["11", "11", "10", "00"]
    with pytest.raises(ValueError, match="4 layers"):
        lf.layer_codes(p, names, "11,10")
    clean_env.setenv("OPENEYE_LAYER_MODES", "01")
    assert lf.layer_codes(p, names) == ["01", "11", "01", "01"]
    clean_env.setenv("WGHT_SPARSITY_EN", "0")                 # (1, 0) build: compressed weights clipped to dense
    p = OpenEyeParameters()
    assert lf.layer_codes(p, names, "11,-,01,00") == ["10", "10", "00", "00"]
    assert [lf.layer_view(p, c) is p for c in ("10", "00")] == [True, False]



def test_model_layer_kind(clean_env):
    """The layer kinds layer_codes needs, from the model layer names, as LayerParameters names them."""
    class Layer:
        def __init__(self, name):
            self.name = name
    names = ["conv2d", "conv2d_3", "depthwise_conv2d_1", "max_pooling2d", "average_pooling2d_2", "dense_1", "gemm_0",
             "matmul", "flatten"]
    assert [lf.model_layer_kind(Layer(n)) for n in names] == [
        "Convolution2D", "Convolution2D", "DepthwiseConvolution", "Pooling", "Pooling", "Dense", "Gemm", "Gemm",
        "flatten"]
    kinds = [lf.model_layer_kind(Layer(n)) for n in ("conv2d", "max_pooling2d", "conv2d_1", "dense")]
    assert lf.layer_codes(OpenEyeParameters(), kinds, "00") == ["00", "11", "00", "00"]    # pooling keeps the hardware's

@pytest.mark.parametrize("sparsity", ["1", "0"])
def test_fpga_vh_has_both_flags(clean_env, tmp_path, sparsity):
    clean_env.setenv("SPARSITY_EN", sparsity)
    path = tmp_path / "parameters_FPGA.vh"
    vh_file_creator.create_vh_file(OpenEyeParameters(), str(path), toplevel="OpenEye_FPGA")
    text = path.read_text()
    for name in FLAGS:
        assert f"parameter {name} = {sparsity},\n" in text
    assert "parameter SPARSITY_RUNTIME_EN = 0,\n" in text
