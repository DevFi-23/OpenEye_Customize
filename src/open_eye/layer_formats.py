# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
# For more details, see the LICENSE file in the root directory of this project.

"""Per-layer data formats on a runtime build (SPARSITY_RUNTIME_EN = 1, doc/experiments/2026-12-05_runtime_sparsity.md).

The build flags IACT_SPARSITY_EN / WGHT_SPARSITY_EN say which compressed formats the hardware holds. With
SPARSITY_RUNTIME_EN = 1 each layer may use the dense format of an operand instead; the status-word fields
layer_iact_dense / layer_wght_dense tell the hardware (OpenEye_FPGA.v forwards them to every PE, pe_ctrl.v):

  - dense activations: the PE keeps the zero activations (no zero skipping). The activation path, its widths and the
    activation streams are those of the hardware (12-bit slots with the position tag): only the field changes.
  - dense weights: the weight stream is the one of a build without weight compression (8-bit weights,
    WGHT_Trans_Bitwidth = 8 x PARALLEL_MACS, dense column layout); OpenEye_FPGA widens each weight-buffer row to the
    12-bit slots (overhead 0) as it is written. The layer's LayerParameters and mappers therefore see the weight
    fields of a WGHT_SPARSITY_EN = 0 build: layer_view() returns that view.

Format codes: two characters "IW", I for the activations and W for the weights, 1 = compressed (sparse / CSC),
0 = dense. "11" is the default of a (1, 1) build, "10" sparse activations with dense weights, and so on. On hardware
without the compressed format of an operand its code must be 0 (it can only be dense); on hardware with it, 0 needs
SPARSITY_RUNTIME_EN = 1.
"""

import copy
import os

LAYER_MODES_ENV = "OPENEYE_LAYER_MODES"

# Layers that run on the PE array and so have formats; the others (pooling) keep the hardware's.
_PE_LAYERS = ("Conv", "Dense", "Depthwise", "Gemm")


def model_layer_kind(layer):
    """LayerParameters.layer_name of a model layer without building its LayerParameters: the same dispatch on
    layer.name as LayerParameters.__init__. The codes of layer_codes() are known before the layers are mapped, so
    every layer is mapped once, with its view (building twice logged every mapping line twice)."""
    name = str(getattr(layer, "name", ""))
    if "depthwise_conv2d" in name:
        return "DepthwiseConvolution"
    if "conv2d" in name:
        return "Convolution2D"
    if "dense" in name:
        return "Dense"
    if "gemm" in name or "matmul" in name:
        return "Gemm"
    if "pooling2d" in name:
        return "Pooling"
    return name


def hardware_code(params):
    """The format code of the hardware's own formats ("11" on a (1, 1) build)."""
    return "%d%d" % (int(params.IACT_SPARSITY_EN), int(params.WGHT_SPARSITY_EN))


def parse_code(code):
    """(iact_sparse, wght_sparse) of a code "IW"."""
    code = str(code).strip()
    if len(code) != 2 or any(c not in "01" for c in code):
        raise ValueError("format code %r: use two digits IW, 1 = compressed, 0 = dense (e.g. 11, 10, 01, 00)" % code)
    return int(code[0]), int(code[1])


def layer_view(params, code=None):
    """The parameters a layer with the format code `code` is mapped with. The hardware's code (or None) returns
    params itself; otherwise a shallow copy with LAYER_IACT_DENSE / LAYER_WGHT_DENSE set and, for dense weights on CSC
    hardware, the weight fields of a WGHT_SPARSITY_EN = 0 build."""
    if code is None:
        return params
    iact_sparse, wght_sparse = parse_code(code)
    hw_iact, hw_wght = int(params.IACT_SPARSITY_EN), int(params.WGHT_SPARSITY_EN)
    for name, want, have in (("activations", iact_sparse, hw_iact), ("weights", wght_sparse, hw_wght)):
        if want and not have:
            raise ValueError("format %s: compressed %s on hardware built without them (%s_SPARSITY_EN=0)"
                             % (code, name, "IACT" if name == "activations" else "WGHT"))
    iact_dense = int(hw_iact and not iact_sparse)
    wght_dense = int(hw_wght and not wght_sparse)
    if not (iact_dense or wght_dense):
        return params
    if not int(getattr(params, "SPARSITY_RUNTIME_EN", 0)):
        raise ValueError("format %s differs from the hardware's %s: per-layer formats need SPARSITY_RUNTIME_EN=1"
                         % (code, hardware_code(params)))
    view = copy.copy(params)
    view.LAYER_IACT_DENSE = iact_dense
    view.LAYER_WGHT_DENSE = wght_dense
    if wght_dense:
        view.WGHT_SPARSITY_EN = 0
        view.WGHT_WOH_Bitwidth = view.WGHT_Bitwidth
        view.WGHT_Trans_Bitwidth = view.WGHT_WOH_Bitwidth * view.PARALLEL_MACS
        view.WGHT_RAM_CELLS_WORD_BITWIDTH = view.WGHT_Trans_Bitwidth
    return view


def format_registers(params):
    """Status-word fields of the layer formats (0 unless params is a layer_view with a dense format)."""
    return {"layer_iact_dense": int(getattr(params, "LAYER_IACT_DENSE", 0)),
            "layer_wght_dense": int(getattr(params, "LAYER_WGHT_DENSE", 0))}


def layer_code(params):
    """The format code a (view of the) parameters maps with."""
    return "%d%d" % (int(params.IACT_SPARSITY_EN) and not int(getattr(params, "LAYER_IACT_DENSE", 0)),
                     int(params.WGHT_SPARSITY_EN))


def layer_codes(params, layer_names, spec=None):
    """Format code of every layer from the policy `spec` (default: the OPENEYE_LAYER_MODES environment variable).

    spec: empty / None -> the hardware's code everywhere; one code ("10") -> every PE layer; a comma list with one
    code per layer ("11,10,-,10": "-" or any code for a pooling layer, which keeps the hardware's formats).
    Pooling layers always get the hardware's code. A compressed format the hardware does not hold is clipped to dense
    (a policy asks for "11" on a (1, 0) build: "10"), so one policy can run over builds of every kind; layer_view
    itself stays strict."""
    if spec is None:
        spec = os.environ.get(LAYER_MODES_ENV, "")
    spec = spec.strip()
    hw = hardware_code(params)
    if not spec:
        return [hw] * len(layer_names)
    items = [s.strip() for s in spec.split(",")]
    if len(items) == 1:
        items = items * len(layer_names)
    if len(items) != len(layer_names):
        raise ValueError("%s=%r: %d codes for %d layers" % (LAYER_MODES_ENV, spec, len(items), len(layer_names)))
    codes = []
    for name, item in zip(layer_names, items):
        if not any(kind in str(name) for kind in _PE_LAYERS):
            codes.append(hw)
            continue
        iact, wght = parse_code(item)
        codes.append("%d%d" % (iact and int(params.IACT_SPARSITY_EN), wght and int(params.WGHT_SPARSITY_EN)))
    return codes
