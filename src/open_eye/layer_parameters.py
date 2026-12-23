# This file is part of the OpenEye project.
# © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
# SPDX-License-Identifier: SHL-2.1
# For more details, see the LICENSE file in the root directory of this project.

"""Layer parameter computation and configuration for OpenEye accelerator.

This module provides the LayerParameters class which computes and stores all necessary
configuration parameters for executing neural network layers on the OpenEye hardware
accelerator. It handles Conv2D, Depthwise Convolution, Dense (Fully Connected), and
Pooling layers by calculating PE allocation, memory transmissions, computation cycles,
and data routing requirements.

Key Features:
    - Automatic PE (Processing Element) allocation based on layer dimensions
    - Computation of memory transmission requirements for activations, weights, and partial sums
    - Calculation of execution cycles and refresh patterns for iterative processing
    - Generation of computing matrices that define which PEs are active
    - Support for various optimization modes (serial, single-cluster, multi-cluster)
    - FPGA-specific parameter computation for hardware implementation

Typical Usage:
    >>> layer_params = LayerParameters(layer_parameters, keras_layer, hw_params,
    ...                                layer_num, total_layers)
    >>> print(f"PEs required: {layer_params.used_PEs_X} x {layer_params.used_PEs_Y}")
    >>> print(f"Total cycles: {layer_params.Used_refreshes}")
"""

import math
import logging
import os
logger = logging.getLogger("cocotb")

def activation_min(layer):
    """Lower saturation bound for a layer's quantized output: 0 if the layer applies a ReLU after its sum, else -128.

    A ReLU right after a Conv/Dense needs no activation hardware: the quantizer clamps its output to
    [act_min, 127] anyway, and with zero point 0 the quantized ReLU is max(q, 0). Recognised: a Keras layer
    with activation='relu', an imported layer of tflite2model / pytorch2model with relu=True and one of onnx2model
    with has_relu=True.
    """
    if getattr(layer, "relu", False) is True or getattr(layer, "has_relu", False) is True:
        return 0
    activation = getattr(layer, "activation", None)
    return 0 if getattr(activation, "__name__", "") == "relu" else -128


def activation_config(layer):
    """The activation of a layer for the activation hardware (doc/experiments/2026-11-02_activation_rtl_design.md):
    (mode, negative factor, table, round).

    mode "none" / "relu": the quantizer alone (act_min); "leaky": a second [mant, shift] for negative sums (the
    negative factor); "table": a 256-entry int8 -> int8 table applied to the clamped quantizer output (SiLU,
    hard-swish). round: round to nearest instead of floor. Taken from an onnx2model layer (activation,
    activation_negative_factor, activation_table, activation_round) or from a layer with openeye_activation (the
    data_create test hook OPENEYE_ACTIVATION, whose Keras layers keep their own `activation`); every other layer is
    "none" or "relu"."""
    name = getattr(layer, "openeye_activation", None) or getattr(layer, "activation", None)
    rounding = bool(getattr(layer, "activation_round", False))
    if name in ("leaky_relu", "leaky"):
        return "leaky", list(layer.activation_negative_factor), None, rounding
    if name in ("silu", "hardswish", "table"):
        return "table", None, list(layer.activation_table), rounding
    return ("relu" if activation_min(layer) == 0 else "none"), None, None, rounding


# Register codes of act_mode (test/cocotb_fpga/regmap.yaml)
ACT_MODE_CODES = {"none": 0, "relu": 0, "leaky": 1, "table": 2}
# The rounding constant 2^(shift-1) has to stay positive in the quantizer's product (quantization_unit.v,
# PROD_WIDTH = 21 + 25 bits for 20-bit psums)
ACT_ROUND_SHIFT_MAX = 45


def check_rtl_activation(layer_params):
    """Stop a layer whose activation settings the RTL cannot take before it is streamed (the run would differ from
    the reference without saying why): a negative slope that does not fit 8 + 7 bits, a table that is not 256 int8
    values, rounding with a shift beyond ACT_ROUND_SHIFT_MAX."""
    mode = getattr(layer_params, "act_mode", "none")
    if mode not in ACT_MODE_CODES:
        raise NotImplementedError(f"activation mode {mode!r} is not in the RTL")
    if mode == "leaky":
        mant, shift = layer_params.act_negative
        if not (0 <= mant < 256 and 0 <= shift < 128):
            raise NotImplementedError(f"Leaky ReLU slope {[mant, shift]} does not fit 8 + 7 bits")
    if mode == "table":
        table = list(layer_params.act_table)
        if len(table) != 256 or not all(-128 <= v <= 127 for v in table):
            raise NotImplementedError("the activation table needs 256 int8 values")
    if getattr(layer_params, "act_round", False):
        shifts = [layer_params.quantize[0][1]] + ([layer_params.act_negative[1]] if mode == "leaky" else [])
        if max(shifts) > ACT_ROUND_SHIFT_MAX:
            raise NotImplementedError(f"rounding with shift {max(shifts)} > {ACT_ROUND_SHIFT_MAX}")


def wght_buffer_rows(params, wght_words):
    """Rows of the weight staging buffer of OpenEye_FPGA.v that a layer's weight stream fills: GET_WGHT assembles one
    row from every WGHT_ONE_WORD_ALL_RAM = ceil(Clusters * WGHT_Trans_Bitwidth * NUM_GLB_WGHT / DMA_BITWIDTH) DMA
    words (3 at 2 clusters, NUM_GLB_WGHT 3, DMA 64 bit)."""
    words_per_row = math.ceil(params.Clusters * params.WGHT_Trans_Bitwidth * params.NUM_GLB_WGHT / params.DMA_BITWIDTH)
    return math.ceil(wght_words / words_per_row)


# Default address width of the iact layer buffer of every iact_stream_constructor (8,192 words): parameter
# IACT_BUFFER_ADDR_WIDTH of OpenEye_FPGA.v (open_eye_parameters, a build parameter since 2026-12-06), also the width
# of the status fields that address it (regmap.yaml iact_buffer_words_per_write, iact_read_inc_*,
# iact_write_limit_0, iact_write_inc_*).
IACT_BUFFER_ADDR_WIDTH = 13


def check_iact_buffer(layer_params, params=None):
    """Stop a layer whose iact buffer write does not fit the buffer and its fields (IACT_BUFFER_ADDR_WIDTH bits of
    params, 13 when params is None): the constructor writes iact_buffer_words_per_write words per pass and stops at
    that count, so a value that wraps in its field writes nothing or too little and the layer computes with missing
    activations. Until the fields grew from 12 to 13 bits, conv 14 x 14 x 32 at CLUSTER_ROWS 1, CLUSTER_COLUMNS 2
    (4,096 words) got 0 and output the bias (bug #37, doc/experiments/2026-11-03_table3_cr1.md). Returns the words."""
    width = int(getattr(params, "IACT_BUFFER_ADDR_WIDTH", IACT_BUFFER_ADDR_WIDTH))
    words = layer_params.iact_buffer_words_per_write
    limit = (1 << width) - 1
    if words > limit:
        raise NotImplementedError(
            f"{layer_params.layer_name} writes {words} words per pass into the iact buffer, its fields hold at most "
            f"{limit} (IACT_BUFFER_ADDR_WIDTH={width}); build with IACT_BUFFER_ADDR_WIDTH={width + 1} or split the "
            f"layer")
    return words


def check_wght_sets(layer_params):
    """Stop a convolution whose weight stream does not hold one weight set per pass the RTL reads. The RTL runs
    needed_wght_cycles weight passes per channel batch (iact_transmissions_pe) and reads the rows of every pass from the
    weight staging buffer; it cannot tell how many rows the host wrote, so a short stream makes it read rows that were
    never written (X in simulation, 0 or a previous layer's weights on the FPGA) and compute wrong without any sign.
    Bug #39 was such a stream (one input channel with more than 16 filters per calculation: one set instead of one per
    filter group); the tiled branch still makes one (#39b: filters not a multiple of the tiling factor, e.g. 3 channels
    x 64 filters, doc/experiments/2026-11-05_bug39_detail.md). Returns the number of sets."""
    sets = layer_params.needed_wght_transmissions
    passes, batches = layer_params.needed_wght_cycles, layer_params.iact_transmissions_pe
    if sets != passes * batches:
        raise NotImplementedError(
            f"{layer_params.layer_name}: the weight stream would hold {sets} weight set(s), the RTL reads "
            f"{passes} pass(es) x {batches} channel batch(es) = {passes * batches} (bug #39b: "
            f"{layer_params.filters} filters, {layer_params.used_psum_per_PE} psums per PE); split the filters")
    return sets


def check_full_passes(layer_params):
    """Stop a convolution whose filter slots do not equal its filters. The RTL computes and sends used_psum_per_PE
    psums per PE in each of the needed_wght_cycles weight passes, for different_kernels_per_calculation kernels: when
    the filters do not fill the last pass (e.g. 24 = 16 + 8), the missing filters are padding slots with zero weights,
    which the RTL computes right, but psum_output_words and trans_cycles_psum count only the real filters, so the RTL
    stops sending results early and the last outputs never leave the chip (and the testbench reference is wrong too).
    Bug #40 (doc/experiments/2026-11-05_b10db82_hang.md, section 4): 28 x 28 x 1 -> 24 sent 10,752 of 14,336 words.
    Returns the number of filter slots."""
    passes, psums = layer_params.needed_wght_cycles, layer_params.used_psum_per_PE
    kernels = layer_params.different_kernels_per_calculation
    slots = passes * psums * kernels
    if slots != layer_params.filters:
        raise NotImplementedError(
            f"{layer_params.layer_name}: {layer_params.filters} filters fill {passes} weight pass(es) x {psums} psums per "
            f"PE x {kernels} kernel(s) per calculation = {slots} filter slots; the output and bias word counts would "
            f"miss the padding slots (bug #40); use a filter count that fills every pass")
    return slots


def wght_words_per_pe(layer_params, params):
    """Weight words one PE takes per pass of a convolution (status field used_wght_per_PE, the block of every PE in the
    weight stream).

    Dense weights (WGHT_SPARSITY_EN = 0, or a dense-weight layer of a runtime build): the PE reads, for every activation
    of the pass, the ceil(used_psum_per_PE / PARALLEL_MACS) words of that activation's filters (a column), the last
    one padded when the filter count is odd. The stream lays the columns out the same way (write_dense_wght_data_storage
    starts each at a word boundary), so the block is used_iact_per_PE x ceil(column / PARALLEL_MACS) words. Until
    2026-12-05 the stream and the status field held ceil(used_wght_per_PE / PARALLEL_MACS) words: with an odd number of
    filters per PE and more than one activation the PE read past the block and every later weight was shifted (bug #48,
    doc/experiments/2026-11-10_bug46_47.md section 5; refused by check_dense_wght_slots from 2026-11-10 to 2026-12-05).

    CSC weights: the encoded columns (conv_wght_encoding.encode_columns) must fit ceil(used_wght_per_PE /
    PARALLEL_MACS) words, unchanged; a layer whose columns need more stops in the encoder (ValueError). By default
    (OPENEYE_WGHT_BLOCK unset or longest; dense keeps the dense block; N:M0 plan,
    doc/experiments/2026-12-17_nm0_proposal/plan.md, step P1.3 and decision D9) test_utils_main.set_wght_block stores
    the longest encoded block of the layer's weights in layer_params.wght_block_words
    (wght_stream_mapper.longest_wght_block): the block is then that long, every PE block still holds its columns, and
    the stream and the load phase shrink with the zero weights."""
    macs = params.PARALLEL_MACS
    packed = math.ceil(layer_params.used_wght_per_PE / macs)
    if int(getattr(params, "WGHT_SPARSITY_EN", getattr(params, "SPARSITY_EN", 1))):
        block = getattr(layer_params, "wght_block_words", None)
        if block is None:
            return packed
        if not 0 < block <= packed:
            raise ValueError("wght_block_words = %s of layer %s: must be 1 ... %d (the dense block)"
                             % (block, layer_params.layer_name, packed))
        return block
    column = math.ceil(layer_params.used_wght_per_PE / layer_params.used_iact_per_PE)
    return layer_params.used_iact_per_PE * math.ceil(column / macs)


def check_wght_buffer(params, wght_words, layer_name=""):
    """Stop a layer whose weights do not fit the weight staging buffer (2^BUFFER_WIDTH_WGHT rows). Its write pointer
    wraps without any sign, so the last rows overwrote the first ones and the layer computed slightly wrong: bug #29
    (Dense 1568 -> 32 at CLUSTER_ROWS 1, NUM_GLB_WGHT 3 and Dense 3136 -> 32 at the MNIST platform need 4,224 rows,
    more than the 4,096 of the former 12-bit buffer; doc/experiments/2026-11-03_table3_cr1.md). Returns the rows."""
    rows = wght_buffer_rows(params, wght_words)
    capacity = 1 << params.BUFFER_WIDTH_WGHT
    if rows > capacity:
        raise NotImplementedError(
            f"{layer_name} weights need {rows} rows of the weight buffer ({wght_words} DMA words), it has {capacity} "
            f"(BUFFER_WIDTH_WGHT={params.BUFFER_WIDTH_WGHT}); raise BUFFER_WIDTH_WGHT or split the layer")
    return rows


# The checks below stop layers that the RTL computes differently from the model while the toolchain streams them
# without complaint (README_FI section 8e, group A: the run ends normally and the outputs are wrong). Each names the
# bug of README_FI section 8b and the condition that was measured; doc/experiments/2026-11-07_bug41_stride.md.
# OPENEYE_ALLOW_UNSUPPORTED=1 turns them into warnings, to reproduce or investigate one of these bugs on the RTL.
ALLOW_UNSUPPORTED_ENV = "OPENEYE_ALLOW_UNSUPPORTED"


def refuse(message):
    """Raise NotImplementedError(message); with OPENEYE_ALLOW_UNSUPPORTED=1 only log it and go on."""
    if os.environ.get(ALLOW_UNSUPPORTED_ENV) == "1":
        logger.warning("%s=1, streaming a refused layer anyway: %s", ALLOW_UNSUPPORTED_ENV, message)
        return
    raise NotImplementedError(message)


def model_padding(layer):
    """The padding a model gives a layer, as the toolchain's loaders record it: 'same' or 'valid' (Keras, layer_adapter,
    pytorch2model), the explicit pads [top, left, bottom, right] (onnx2model padding_pads, ONNX order: begin then end
    of the two spatial axes) or PyTorch's int / pair; None when the layer object does not say."""
    pads = getattr(layer, "padding_pads", None)
    if pads is not None:
        return [int(p) for p in pads]
    padding = getattr(layer, "padding", None)
    if isinstance(padding, str):
        return padding.lower()
    if isinstance(padding, int):
        return [padding] * 4
    if isinstance(padding, (tuple, list)) and len(padding) == 2 and all(isinstance(p, int) for p in padding):
        return [padding[0], padding[1], padding[0], padding[1]]
    return None


def tf_same_pads(size, kernel, stride):
    """Leading and trailing zero padding of TensorFlow's "same" along one axis: the output has ceil(size / stride)
    pixels, the padding total is what the last window needs, and the odd pixel goes to the end."""
    out = -(-size // stride)
    total = max((out - 1) * stride + kernel - size, 0)
    return total // 2, total - total // 2


def check_conv_geometry(layer_params, params):
    """Stop a convolution whose stride, padding, dilation, grouping or channel count the RTL does not compute as the
    model does. Returns layer_params.

    * Stride other than 1 without STRIDE_ENABLED=1 (bug #41): stride is an optional part of the RTL, parameter
      STRIDE_ENABLED of OpenEye_FPGA.v (upstream default 0 since 2e3b351; the fork's default 1 since 2026-11-09). Built without it, OpenEye_FPGA.v ties
      stride_x / stride_y to 1 while the host still programs the read loops for the stride: 8 x 8 x 4 -> 16 with stride 2
      computed every x window (stride 1) and dropped the last kernel row of the last output row, 13 of 16 positions
      wrong. Built with STRIDE_ENABLED=1 a strided layer is right since the fixes of #41b (output order, odd widths),
      #41c (write-back in output units, RTL) and #41d (odd heights) of 2026-11-08 (doc/experiments/
      2026-11-07_bug41_stride.md section 8), so a stride is refused only on an RTL built without it.
    * Padding (bug #42): the RTL pads kernel // 2 zeros on every side (padding_reg = (kernel_size - 1) / 2), which is
      Keras / TensorFlow "same" at stride 1, PyTorch padding = kernel // 2, ONNX pads [k // 2] * 4. LayerParameters always
      assumed it (self.padding = "same") whatever the model said, so "valid" or other pads gave larger, shifted outputs.
      With a stride above 1 TensorFlow's "same" pads asymmetrically (the odd pixel at the end, tf_same_pads): it equals the
      RTL's only when the leading padding of both axes is kernel // 2 (odd input sizes for kernel 3, stride 2).
    * Dilation or groups other than 1: not read by the toolchain (a depthwise or grouped convolution is computed as a
      dense one).
    * An odd number of input channels above 1 (bug #7): the input stream packs the channels of a pixel back to back
      (3 bytes for 3 channels) while the RTL moves activations in channel pairs, so pixels straddle the pairs
      (doc/experiments/2026-10-14_channel_bugs.md, part 2). Since 2026-11-22 the testbench pads such a first layer
      with a zero channel (channel_pad.pad_first_layer), so only a layer whose input comes from the write-back of an
      odd filter count is refused here."""
    name = layer_params.layer_name
    stride = (layer_params.strideX, layer_params.strideY)
    kernel = tuple(layer_params.kernel_size)
    if stride != (1, 1) and not int(getattr(params, "STRIDE_ENABLED", 0)):
        refuse(f"{name}: stride {stride[0]} x {stride[1]}; the RTL is built with STRIDE_ENABLED=0 (the upstream default), "
               f"OpenEye_FPGA.v uses stride 1 and the outputs are wrong (bug #41); build it with STRIDE_ENABLED=1")
    padding = getattr(layer_params, "model_padding", None)
    rtl = [kernel[0] // 2, kernel[1] // 2, kernel[0] // 2, kernel[1] // 2]
    if padding == "valid":
        padding = [0, 0, 0, 0]
    elif padding == "same":
        size = (layer_params.iact_size_x, layer_params.iact_size_y)
        lead = [tf_same_pads(size[i], kernel[i], stride[i]) for i in range(2)]
        padding = [lead[0][0], lead[1][0], lead[0][1], lead[1][1]] if stride != (1, 1) else rtl
    if padding is not None and list(padding) != rtl:
        refuse(
            f"{name}: the model pads {list(padding)} ([top, left, bottom, right]), the RTL always pads kernel // 2 = "
            f"{rtl}; the toolchain would compute a different convolution (bug #42)")
    dilation = tuple(getattr(layer_params, "model_dilation", (1, 1)))
    groups = int(getattr(layer_params, "model_groups", 1))
    if any(d != 1 for d in dilation) or groups != 1:
        refuse(
            f"{name}: dilation {dilation} / groups {groups}; the toolchain and the RTL compute only dilation 1 and one "
            f"group (no depthwise or grouped convolution)")
    if layer_params.channels > 1 and layer_params.channels % 2:
        refuse(
            f"{name}: {layer_params.channels} input channels; an odd count above 1 is packed back to back while the RTL "
            f"moves channel pairs, so the activations reach the wrong PEs (bug #7); the first layer is padded with zero "
            f"channels (channel_pad), a later one needs an even filter count in the layer before")
    return layer_params


# ring_buffer_pipelined_inst of OpenEye_FPGA.v (ADDR_WIDTH 5): one pooled row of the running max
POOL_RING_ENTRIES = 32


def check_pooling_geometry(layer_params):
    """Stop a pooling layer the RTL does not compute as the model does. Returns layer_params.

    * Window, stride and padding: the on-chip pooling is 2 x 2 with stride 2 and no padding (MAXPOOLING_READ reads a
      2 x 2 region, doc/OpenEye_FPGA_documentation.md 5.13); LayerParameters takes the window from the strides alone, so
      a 3 x 3 / stride 2 pooling became a 2 x 2 one.
    * Odd input width (bug #57, 2026-12-07): the pooled feature map is wrong (Conv_Pool_Conv on CR 2 x CC 2: widths
      3, 5, 7, 9 wrong; odd heights right). Inputs 2 and 4 pixels wide (bug #27) are right since the ring buffer fix
      of 2026-12-07 (doc/experiments/2026-12-07_bug27.md).
    * Input wider than 64 pixels: the running-max ring buffer holds one pooled row, at most 32 entries (limit_i of
      ring_buffer_pipelined is psum_size_x - 1 in 5 bits); width 64 right, 66 wrong (2026-12-07)."""
    name = layer_params.layer_name
    stride = (layer_params.strideX, layer_params.strideY)
    window = tuple(getattr(layer_params, "pool_size", None) or stride)
    padding = getattr(layer_params, "model_padding", None)
    if stride != (2, 2) or window != (2, 2) or padding not in (None, "valid", [0, 0, 0, 0]):
        refuse(
            f"{name}: window {window}, stride {stride}, padding {padding}; the RTL pools 2 x 2 windows with stride 2 "
            f"and no padding")
    if layer_params.iact_size_x % 2:
        refuse(
            f"{name}: input {layer_params.iact_size_x} pixels wide; pooling inputs of odd width come out wrong "
            f"(bug #57)")
    if layer_params.iact_size_x > 2 * POOL_RING_ENTRIES:
        refuse(
            f"{name}: input {layer_params.iact_size_x} pixels wide; the pooling ring buffer holds a pooled row of at "
            f"most {POOL_RING_ENTRIES} pixels (input width {2 * POOL_RING_ENTRIES})")
    return layer_params


# The iact_x_add_up register is 12 bits wide (regmap.yaml) and a Dense layer sets it to its input count K
# (write_dense_layer). The FC write path of iact_stream_constructor.v compares its input-pair counters with it; below
# 4096 inputs they never reach it, from 4096 on the field wrapped (K mod 4096) and every output was wrong (bug #50).
# The Dense mapper sends min(K, ADD_UP_REGISTER_MAX) instead, which behaves as K as long as check_dense_input lets the
# layer through.
ADD_UP_REGISTER_MAX = (1 << 12) - 1


def dense_add_up_register(layer_params):
    """The iact_x_add_up register value of a Dense layer: its input count, clamped to the 12-bit field (bug #50)."""
    return min(layer_params.iact_x_add_up, ADD_UP_REGISTER_MAX)


def dense_pair_counters(layer_params, params):
    """The largest values the FC write path of iact_stream_constructor.v gives its two input-pair counters for a Dense
    layer: (window start computed after the last window, largest position x_pos_in_w_cycle).

    Cluster row r starts at x_start = r * (NUM_GLB_WGHT * used_iact_per_PE / 2) (OpenEye_FPGA.v, iact_converter_x) and
    writes one window of iact_values_per_cluster_transmit = used_iact_per_PE * PEs_Y / 2 pairs per pass, the windows
    iact_x_pos_inc pairs apart; when it leaves its last window (of diff_iact_layer) it computes one more start, and it
    leaves the write state one position later (all of its writes done). Measured on the RTL 2026-11-22 with a monitor in
    the constructor (CR 1 / 2, K 4000 / 8100 / 8180: every value the counters reached; doc/experiments/
    2026-11-22_bug50_51.md, section 6)."""
    window = (layer_params.used_iact_per_PE * params.PEs_Y) // 2
    step = layer_params.iact_x_pos_inc
    last_row = (params.Clusters_Y - 1) * ((params.NUM_GLB_WGHT * layer_params.used_iact_per_PE) >> 1)
    passes = layer_params.diff_iact_layer
    return last_row + passes * step, last_row + (passes - 1) * step + window + 1


def check_dense_input(layer_params, params):
    """Stop a Dense layer whose input-pair position would reach the clamped iact_x_add_up (bug #50).

    Up to ADD_UP_REGISTER_MAX inputs the register holds K and the pair counters (about K / 2) never reach it. Above,
    the mapper sends ADD_UP_REGISTER_MAX (dense_add_up_register). The constructor then behaves exactly as with K as long
    as its position x_pos_in_w_cycle stays below ADD_UP_REGISTER_MAX - 1, where it resets (iact_x_add_up + kernel - stride
    - 1): every window start it writes from is then below the bound as well (no window reset, no 12-bit wrap of the
    start or of start + window). The start computed after the last window may pass the bound, but nothing is written
    from it before the write state ends. Limit: 8172 inputs at CR 1 (where the weight buffer, #29, also ends), 8136 at
    CR 2 (113 passes of 72), 8064 at CR 4 and CR 8. RTL 2026-11-22: right at every limit; above it K 8180 at CR 2 is
    wrong (a window that holds inputs never written), while one pass above the limit (CR 2 8137, CR 4 8065) still
    came out right only because the broken windows held nothing but padding pairs with zero weights, which this check
    does not rely on. Before the clamp every K >= 4096 was wrong (the field wrapped). Returns layer_params."""
    inputs = layer_params.iact_size_x
    if inputs <= ADD_UP_REGISTER_MAX:
        return layer_params
    _, position = dense_pair_counters(layer_params, params)
    if position <= ADD_UP_REGISTER_MAX - 2:
        return layer_params
    per_pass = layer_params.used_iact_per_PE * params.PEs_Y * params.Clusters_Y
    window = (layer_params.used_iact_per_PE * params.PEs_Y) // 2
    step = layer_params.iact_x_pos_inc
    last_row = position - (layer_params.diff_iact_layer - 1) * step - window - 1
    passes = (ADD_UP_REGISTER_MAX - 3 - last_row - window) // step + 1
    refuse(
        f"{layer_params.layer_name}: {inputs} inputs ({layer_params.diff_iact_layer} passes of {per_pass}); the "
        f"input-pair position of the FC write path would reach {position} >= {ADD_UP_REGISTER_MAX - 1}, where it resets "
        f"with the 12-bit iact_x_add_up clamped to {ADD_UP_REGISTER_MAX} (bug #50): this platform reads at most "
        f"{passes * per_pass} inputs right; reduce the input before the Dense layer (pooling, fewer channels)")
    return layer_params


def activation_registers(layer_params):
    """The status register fields of a layer's activation (act_mode, act_round, act_neg_mant, act_neg_shift,
    act_keep_table), checked by check_rtl_activation."""
    check_rtl_activation(layer_params)
    mode = getattr(layer_params, "act_mode", "none")
    negative = layer_params.act_negative if mode == "leaky" else [0, 0]
    return {"act_mode": ACT_MODE_CODES[mode], "act_round": int(bool(getattr(layer_params, "act_round", False))),
            "act_neg_mant": negative[0], "act_neg_shift": negative[1],
            "act_keep_table": int(mode == "table" and bool(getattr(layer_params, "act_keep_table", False)))}


def activation_table_words(params, layer_params):
    """The DMA words of a layer's activation table, sent after its quantization words and taken by the main FSM
    state GET_ACTIVATION: 256 / E words of E = DMA_BITWIDTH / 8 entries, entry w * E + b in byte b of word w. None
    unless the layer is in table mode and does not keep the previous table."""
    if getattr(layer_params, "act_mode", "none") != "table" or getattr(layer_params, "act_keep_table", False):
        return []
    entries = params.DMA_BITWIDTH // 8
    table = layer_params.act_table
    return [sum((table[w * entries + b] & 0xFF) << (8 * b) for b in range(entries)) for w in range(256 // entries)]


class LayerParameters(object):
    """Configuration parameters for a single neural network layer on OpenEye accelerator.

    This class computes and stores all hardware configuration parameters required to execute
    a neural network layer on the OpenEye accelerator. It determines PE allocation, memory
    bandwidth requirements, execution cycles, and data routing for Conv2D, Depthwise Conv,
    Dense, and Pooling layers.

    The class automatically analyzes layer dimensions and computes:
    - PE utilization and cluster allocation
    - Memory transmission counts (IACT/WGHT/PSUM to/from GLB and PEs)
    - Execution cycle requirements and refresh patterns
    - Computing matrices defining active PEs
    - Data streaming parameters and address/data lengths

    Attributes:
        Layer Identification:
            layer_name (str): Type of layer ("Convolution2D", "DepthwiseConvolution", "Dense", "Pooling")
            fully_connected (int): 1 if Dense layer, 0 otherwise
            max_pooling (int): 1 if Pooling layer, 0 otherwise

        Shape Information:
            input_shape (list): Input tensor dimensions [batch, height, width, channels]
            output_shape (list): Output tensor dimensions [batch, height, width, channels/filters]
            kernel_shape (list): Weight tensor dimensions (varies by layer type)
            kernel_size (list): [kernel_height, kernel_width] for convolution layers
            filters (int): Number of output filters/channels
            channels (int): Number of input channels

        PE Allocation:
            used_PEs_X (int): Number of PEs used in X dimension
            used_PEs_Y (int): Number of PEs used in Y dimension
            used_X_cluster (int): Number of clusters used in X dimension
            used_Y_cluster (int): Number of clusters used in Y dimension
            computing_mx (list): 4D binary matrix [clx][cly][pey][pex] indicating active PEs
            kernel_per_pe_cluster (int): Number of kernels processed per PE cluster

        Memory Usage per PE:
            used_iact_per_PE (int): Input activations stored per PE
            used_wght_per_PE (int): Weights stored per PE
            used_psum_per_PE (int): Partial sums stored per PE
            used_iact_addr_per_PE (int): Number of activation address entries per PE
            used_wght_addr_per_PE (int): Number of weight address entries per PE

        Transmission Counts (PE Level):
            iact_transmissions_pe (int): Activation transmission iterations at PE level
            wght_transmissions_pe (int): Weight transmission iterations at PE level
            psum_transmissions_pe (int): Partial sum transmission iterations at PE level
            all_transmissions_of_pe (int): Product of all PE-level transmissions

        Transmission Counts (GLB Level):
            iact_transmissions_glb (int): Activation transmission iterations at GLB level
            wght_transmissions_glb (int): Weight transmission iterations at GLB level
            psum_transmissions_glb (int): Partial sum transmission iterations at GLB level
            needed_iact_transmissions (int): Total activation transmissions (PE * GLB)
            needed_wght_transmissions (int): Total weight transmissions (PE * GLB)
            needed_psum_transmissions (int): Total partial sum transmissions (PE * GLB)
            needed_total_transmissions (int): Product of all transmission types

        Execution Cycles:
            Used_refreshes (int): Total number of execution cycles/refreshes needed
            needed_refreshes_mx (list): 2D matrix of refresh counts per transmission iteration
            output_cycles (int): Number of output production cycles
            iact_converter_buffer_addr_max_cycles (int): FPGA-specific standing/idle cycles

        Computation Parameters:
            total_computations (int): Total number of convolution operations
            calc_X (int): Number of output positions in X dimension
            calc_Y (int): Number of output positions in Y dimension
            single_cluster_computation (int): Mode flag (0=multi-cluster, 1=single, 2=single-Y)
            y_lines_per_calculation (int): Number of Y lines processed per cycle
            different_kernels_per_calculation (int): Number of kernels processed simultaneously

        Stride and Padding:
            strideX (int): Convolution stride in X dimension
            strideY (int): Convolution stride in Y dimension
            padding (str): Padding mode ("same" or "valid")

        Data Streaming:
            iact_size_x (int): Input activation width
            iact_size_y (int): Input activation height
            iact_addr_len (int): Length of activation address fields
            iact_data_len (int): Length of activation data fields
            iact_stream_cycles (int): Cycles needed to stream input activations
            needed_Iact_writes (int): Number of activation write operations required
            iact_x_lines (int): FPGA-specific X-line count for activation storage

        Channel Processing:
            used_channels (int): Number of channels processed per iteration
            channel_repetition (int): Channel processing repetition factor
            diff_iact_layer (list): Channel difference metrics for current layer
            diff_iact_layer_next_layer (int): Channel metrics for next layer

        Control Flags:
            skipIact (int): 1 to skip activation loading (reuse from previous layer)
            skipWght (int): 1 to skip weight loading
            skipPsum (int): 1 to skip partial sum loading
            send_values_out (int): 1 to send outputs to DRAM (last layer)
            store_in_psum (int): 1 to store results in partial sum memory

        Storage Selection:
            choose_iact_storage_input (int): Flag for input activation storage location
            choose_iact_storage_output (int): Flag for output activation storage location

        Timing and Delays:
            psum_delay (int): Partial sum accumulation delay cycles
            psum_storage_cycles (int): Cycles for storing partial sums

        Quantization:
            quantize (list): 2D array of quantization parameters per filter
            offset (list): Quantization offset values per filter

        Miscellaneous:
            data_mode (int): Data processing mode (0=standard, 1=depthwise)
            realfactor (int): Real number scaling factor
            current_highest_number (int): Tracking variable for internal calculations
            add_up (int): Padding adjustment for non-aligned dimensions
            complete_iacts_in_design (int): Flag for complete activation availability

    Args:
        layer_parameters (list): List of previously computed layer parameters (for inter-layer dependencies)
        layer: A Keras/TensorFlow layer object with weights, shape, and configuration
        params: OpenEye hardware parameters (PE counts, memory sizes, cluster config, etc.)
        layer_number (int): Index of this layer in the network (0-indexed)
        max_layers (int): Total number of layers in the network

    Raises:
        ValueError: If layer type is unsupported or kernel size exceeds hardware constraints

    Note:
        The __init__ method automatically dispatches to specialized initialization methods
        based on layer type: write_conv2d_layer, write_convdw_layer, write_dense_layer,
        or write_pooling_layer.
    """
    def __init__(self, layer_parameters, layer, params, layer_number, max_layers):
        """Initialize layer parameters by dispatching to layer-type-specific methods.

        This constructor initializes all parameter attributes to default values, then
        delegates to specialized methods based on the layer type detected in layer.name.

        The initialization process:
        1. Sets default values for all configuration parameters
        2. Detects layer type from layer.name
        3. Calls appropriate write_*_layer method to compute actual parameters
        4. Raises ValueError if layer type is not supported
        """
        # === Layer Identification ===
        self.layer_name = ""
        # === Pooling Identification ===
        self.pooling_mode = 0

        # === PE Allocation Parameters ===
        self.used_PEs_X = 1                    # PEs used in X dimension
        self.used_PEs_Y = 0                    # PEs used in Y dimension
        self.used_X_cluster = 1                # Clusters used in X dimension
        self.used_Y_cluster = 1                # Clusters used in Y dimension
        self.Used_refreshes = 0                # Total execution cycles needed
        self.current_input_X = 0               # Current input X position
        self.current_input_Y = 0               # Current input Y position
        self.padding = "same"                  # Padding mode for convolution
        self.needed_refreshes_mx = []          # Refresh pattern matrix
        self.calc_X = 0                        # Output positions in X
        self.calc_Y = 0                        # Output positions in Y
        self.total_computations = 0            # Total MAC operations

        # === Memory Usage per PE ===
        self.used_iact_per_PE = []             # Activations per PE
        self.used_wght_per_PE = []             # Weights per PE
        self.used_psum_per_PE = []             # Partial sums per PE
        self.diff_iact_layer = []              # Channel difference metrics
        self.diff_iact_layer_next_layer = 0    # Next layer's channel metrics
        self.used_PEs_per_col = 0              # Ceiling of PEs per column

        # === Data Transmission Parameters ===
        self.needed_Iact_writes = 0            # Number of activation write cycles
        self.needed_iact_buffer_words = 0      # Amount of words per convolution in iact buffer

        # === Miscellaneous Calculation Parameters ===
        self.current_highest_number = 0        # Internal calculation tracker
        self.realfactor = 0                    # Real number scaling factor
        self.used_iact_addr_per_PE = 2         # Activation address entries per PE
        self.used_wght_addr_per_PE = 5         # Weight address entries per PE
        self.iact_addr_len = 1                 # Length of activation address field
        self.iact_data_len = 3                 # Length of activation data field
        self.choose_iact_storage_input = 0     # Input storage location selector
        self.choose_iact_storage_output = 0    # Output storage location selector

        # === Convolution Parameters ===
        self.strideX = 1                       # Stride in X dimension
        self.strideY = 1                       # Stride in Y dimension
        self.add_up = 0                        # Padding adjustment for alignment (Input)
        self.psum_add_up = 0                   # Padding adjustment for alignment (Output)
        self.complete_iacts_in_design = 0      # Flag for complete activation availability
        self.max_pooling = 0                   # Pooling layer flag
        self.output_cycles = 0                 # Output generation cycles

        # === Layer Shape Information ===
        self.filters = 1                       # Number of output filters
        self.input_shape = []                  # Input tensor shape
        self.kernel_shape = []                 # Weight tensor shape
        self.output_shape = []                 # Output tensor shape
        self.kernel_size = []                  # Convolution kernel dimensions
        self.padding_x = 0
        self.padding_y = 0
        self.kernel_per_pe_cluster = 1         # Kernels per PE cluster
        self.used_channels = 1                 # Channels processed per iteration
        self.channel_repetition = 4            # Channel processing repetition factor
        self.single_cluster_computation = 0    # Cluster computation mode
        self.iact_size_x = 1                   # Input activation width
        self.iact_size_y = 1                   # Input activation height
        self.psum_size_x = 1                   # Input activation width
        self.psum_size_y = 1                   # Input activation height

        # === Transmission Count Defaults ===
        self.iact_transmissions_pe = 1         # Activation transmissions (PE level)
        self.wght_transmissions_pe = 1         # Weight transmissions (PE level)
        self.psum_transmissions_pe = 1         # Partial sum transmissions (PE level)
        self.all_transmissions_of_pe = 1       # Product of PE transmissions
        self.iact_transmissions_glb = 1        # Activation transmissions (GLB level)
        self.wght_transmissions_glb = 1        # Weight transmissions (GLB level)
        self.psum_transmissions_glb = 1        # Partial sum transmissions (GLB level)
        self.used_iact_per_PE = 1              # Activations stored per PE
        self.used_wght_per_PE = 1              # Weights stored per PE
        self.used_psum_per_PE = 1              # Partial sums stored per PE
        self.psum_storage_cycles = 1
        self.needed_wght_transmissions = 1     # Total weight transmissions
        self.needed_total_transmissions = 1    # Total all transmissions
        self.psum_delay = 0                    # Partial sum delay cycles
        self.fully_connected = 0               # Dense layer flag
        self.gemm_mode = 0                     # Dataflow: 0 = row-stationary, 1 = output-stationary GEMM
        self.store_in_psum = 0                 # Store in psum memory flag
        self.limit_increase = 0                # Amount of Iact Storages, that incrase adresses
        self.limit_increase_mod = 0            # Module amount of Iact Storages, that incrase adresses
        self.lower_bound = 0
        self.upper_bound = 0
        self.iteration_for_kernels = 1         # Amount of iterations per kernel
        self.needed_wght_cycles = 1            # Number of cycles for wght
        self.fsm_psum_limit = 1                # Number of cycles for psum
        self.cluster_per_conv_cycle = 4        # Number of clusters, that IActs are written to per single cycle
        self.iact_converter_max_cycles = 1     # Needed cycles for iact converter to write data to buffer
        self.iact_x_pos_inc = 1
        self.iact_buffer_words_per_write = 12  # Needed words per write in Iact Cycles
        self.iact_words_per_compute = 0        # 
        self.needed_cycles = 1                 # Total needed cycles of rewritting of PEs
        self.trans_cycles_iact = 1             # Needed transmissions cycles for iact
        self.trans_cycles_wght = 1             # Needed transmissions cycles for wght
        self.trans_cycles_psum = 1             # Needed transmissions cycles for psum
        self.bias_per_filter = 0               # Conv: bias sent once per filter (set_bias_per_filter)
        self.bias_groups = 0                   # Conv, bias per filter: filters / different_kernels_per_calculation
        self.iact_cycles_one_word_all_ram = 1
        self.iact_repetitions_per_write = 0
        self.overhang_discrepancy = 0
        self.psum_output_words = 1             # Neede transmissions for output
        self.wght_cycles_one_word_all_ram = 0
        self.iact_glb_writing_cycles = 0   # (was "= 0," - a tuple that crashed Dense register packing)

        # === Control Flags ===
        self.send_values_out = 1               # Send outputs to DRAM
        self.skipIact = 0                      # Skip activation loading flag
        self.skipWght = 0                      # Skip weight loading flag
        self.skipPsum = 0                      # Skip psum loading flag
        self.iact_stream_cycles = 1            # Activation streaming cycles

        # === Computing Matrix and Mode ===
        self.computing_mx = 0                  # 4D matrix of active PEs
        self.data_mode = 0                     # Data processing mode
        self.iact_x_per_cluster = 0            # X Iacts per Cluster
        self.iact_x_add_up = 0
        self.psum_x_all_cluster = 0            # X Psum over all clusters
        self.y_lines_per_calculation = 1       # Y lines per computation cycle
        self.iact_x_line_repetitions = 1       # Cycles needed for computing a single x iact line
        self.different_kernels_per_calculation = 1 # Kernels per cycle
        self.buffer_cycles_for_x_iact = 1      # Needed repetitions in IACT GLB to cycle to one line
        self.start_param_array = 1             # Representation of 1s and 0s for every cycle to write into the clusters
        self.limit_increase = 0                # Amound of Iact Clusters, that switch their addresses in one writing cycle
        self.initial_upper_limit = 0           # 
        self.channel_div_trans = 0

        # === FPGA-Specific Parameters ===
        self.iact_converter_buffer_addr_max_cycles = 0    # FPGA standing/idle cycles
        self.iact_x_lines = 3              # X-lines for activation storage
        self.quantize = [[0 for _ in range(2)]for _ in range(params.QUANT_AMOUNT)]  # Quantization params
        self.offset =  [0 for _ in range(params.QUANT_AMOUNT)]  # Quantization offsets
        # Lower saturation bound of the quantized outputs (quantization_unit.v): -128 is plain int8
        # saturation, 0 a fused ReLU for activations quantized with zero point 0 (as all of this flow's).
        self.act_min = -128
        # Activation beyond the clamp (activation_config): mode "none" / "relu" / "leaky" / "table"
        self.act_mode, self.act_negative, self.act_table, self.act_round = "none", None, None, False
        self.act_keep_table = False

        # === Programmable Adress Generation Unit ===
        self.iact_read_limit_0 = 0
        self.iact_read_limit_1 = 0
        self.iact_read_limit_2 = 0
        self.iact_read_limit_3 = 0
        self.iact_read_limit_4 = 0
        self.iact_read_inc_0 = 0
        self.iact_read_inc_1 = 0
        self.iact_read_inc_2 = 0
        self.iact_read_inc_3 = 0
        self.iact_read_inc_4 = 0
        self.iact_write_limit_0 = 0
        self.iact_write_limit_1 = 0
        self.iact_write_limit_2 = 0
        self.iact_write_limit_3 = 0
        self.iact_write_limit_4 = 0
        self.iact_write_inc_0 = 0
        self.iact_write_inc_1 = 0
        self.iact_write_inc_2 = 0
        self.pagu_wght_limit = 0
        self.psum_pagu_cs_limit = [0,0,0,0,0,0]
        self.psum_pagu_cs_inc = [0,0,0,0,0,0]
        self.psum_pagu_loop_limit = [0,0,0,0,0,0]
        self.psum_pagu_addr_inc = [0,0,0,0,0,0]

        # === Layer Type Detection and Dispatch ===
        # Detect layer type from name and call appropriate initialization method
        if "depthwise_conv2d" in layer.name:
            logger.debug("Depthwise Convolution Layer")
            self.write_convdw_layer(layer, params)

        elif "conv2d" in layer.name:
            logger.debug("2D Convolution Layer")
            self.write_conv2d_layer(layer_parameters, layer, params, layer_number, max_layers)

        elif "dense" in layer.name:
            logger.debug("Dense Layer")
            self.write_dense_layer(layer_parameters, layer, params, layer_number, max_layers)

        elif "gemm" in layer.name or "matmul" in layer.name:
            logger.debug("GEMM Layer (output-stationary)")
            self.write_gemm_layer(layer_parameters, layer, params, layer_number, max_layers)

        elif "pooling2d" in layer.name:
            logger.debug("Pooling Layer")
            self.write_pooling_layer(layer_parameters, layer, params, layer_number, max_layers)

        else:
            # Unsupported layer type
            logger.debug(f"Layer type for {layer.name} not supported.")
            raise ValueError("Layer type not supported.")


    def check_for_multiple_lines_per_computation(self, params):
        """Determine how many Y lines and kernels can be processed simultaneously.

        Analyzes the hardware resources (clusters and PEs) to determine if multiple
        input lines or multiple kernels can be computed in parallel during a single
        computation cycle. This optimization can improve throughput by maximizing
        PE utilization.

        Args:
            params: Hardware parameters containing cluster and PE counts

        Note:
            Sets self.different_kernels_per_calculation and self.y_lines_per_calculation.
            Currently hardcoded to set y_lines_per_calculation = 1 (disabled optimization).
        """
        #Can it all be mapped in one single compuation Cycle?

        # Calculate PE usage in Y dimension
        self.used_PEs_Y = self.kernel_size[0]*self.kernel_per_pe_cluster
        used_PEs_per_clm = self.used_PEs_Y/params.PEs_Y
        self.used_Y_cluster = math.ceil(used_PEs_per_clm)
        usable_pes = params.PEs_X*math.floor(params.Clusters/self.used_Y_cluster)
        if (math.ceil(self.output_shape[1]/params.PEs_X) >=  math.ceil(usable_pes/params.PEs_X)): # No
            self.iact_x_line_repetitions = math.ceil(self.output_shape[1]/usable_pes)
            self.y_lines_per_calculation = 1
            self.different_kernels_per_calculation = 1
        else : # Yes
            self.iact_x_line_repetitions = 1
            # Calculate how many different kernels can be processed simultaneously
            # based on available PE resources divided by input width
            self.different_kernels_per_calculation = usable_pes//(math.ceil(self.psum_size_x/params.NUM_GLB_PSUM)*params.NUM_GLB_PSUM)
            # Limit to at most ceil(output_channels/8) kernels
            # remove lines if there is an advanced PAGU available
            if (self.different_kernels_per_calculation == 3):
                self.different_kernels_per_calculation = 2
            if (self.different_kernels_per_calculation >= 4):
                self.different_kernels_per_calculation = 4 * (self.different_kernels_per_calculation//4)
            self.different_kernels_per_calculation = min(self.different_kernels_per_calculation, math.ceil(self.filters/4))
            # Calculate how many Y lines can be processed per computation
            self.y_lines_per_calculation = math.floor(usable_pes/self.output_shape[1]/self.different_kernels_per_calculation)
            # Limit by available Y clusters and input height
            self.y_lines_per_calculation = min(self.y_lines_per_calculation,params.Clusters_Y,self.output_shape[2])
            # Currently disabled - process one line at a time
            self.y_lines_per_calculation = 1

    def calculate_used_Y_cluster(self, params):
        """Calculate the number of Y-direction clusters needed for this layer.

        Determines how many clusters in the Y dimension are required based on the
        number of PEs needed in Y and the available PEs per cluster. The calculation
        involves rounding up, then distributing evenly across available clusters.

        Args:
            params: Hardware parameters with Clusters_Y and PEs_Y specifications

        Note:
            Updates self.used_Y_cluster with the final cluster count.
        """
        # Calculate how many PE rows (clusters in Y) are needed
        self.used_Y_cluster = math.ceil(self.used_PEs_Y/params.PEs_Y)
        # Distribute evenly across available Y clusters
        self.Y_Cluster_Packages = math.floor(params.Clusters_Y/self.used_Y_cluster)
        self.used_Y_cluster = math.floor((params.Clusters_Y - (self.used_Y_cluster*self.Y_Cluster_Packages))/self.Y_Cluster_Packages) + self.used_Y_cluster
        self.available_X_Cluster_Packages = self.Y_Cluster_Packages * params.Clusters_X

    def calculate_total_computations(self):
        """Calculate the total number of output positions for the convolution operation.

        Computes how many output positions (windows) the convolution kernel will produce
        based on input dimensions, kernel size, and padding mode. For "same" padding, the
        output dimensions match the input. For "valid" padding, output is reduced by
        (kernel_size - 1) in each dimension.

        Sets:
            self.calc_X: Number of output positions in X dimension
            self.calc_Y: Number of output positions in Y dimension
            self.total_computations: Total output positions (calc_X * calc_Y)
            self.output_cycles: Number of cycles to produce all outputs (equals calc_Y)

        Note:
            This calculates spatial output dimensions, not the total MAC operations.
            Total MACs would be total_computations * kernel_area * input_channels.
        """
        if(self.padding == "same"):
            # Same padding: output size matches input size
            self.calc_X = self.input_shape[1]
            self.calc_Y = self.input_shape[2]
        else:
            # Valid padding: output size reduced by (kernel_size - 1)
            self.calc_X = self.input_shape[1] - self.kernel_size[0] + 1
            self.calc_Y = self.input_shape[2] - self.kernel_size[1] + 1

        # Total number of output positions
        self.total_computations = self.calc_X * self.calc_Y

    def calculate_iact_transmissions(self, params):
        """Calculate the number of activation write operations needed per computation.

        Determines how many write cycles are required to load input activations into
        the global buffer (GLB). This depends on the sliding window pattern created by
        convolution stride and the number of GLB activation banks available.

        The calculation accounts for:
        - Overlap between adjacent PE computations (affected by stride)
        - Multiple kernels per PE cluster
        - Number of global activation memory banks

        Args:
            params: Hardware parameters with PEs_X, NUM_GLB_IACT specifications

        Sets:
            self.needed_Iact_writes: Number of activation write cycles required
        """
        # Calculate total activation width needed:
        # (PEs_X - 1) * stride * kernels_per_cluster + kernel_width * kernels_per_cluster
        # Then divide by number of GLB activation banks and round up
        self.needed_Iact_writes = math.ceil(((params.PEs_X - 1) * self.strideX * self.kernel_per_pe_cluster + (self.kernel_size[1]*self.kernel_per_pe_cluster)) / (params.NUM_GLB_IACT))

    def calculate_computing_matrix(self, params):
        """Generate a 4D binary matrix indicating which PEs are active for this layer.

        Creates a computing matrix [cluster_x][cluster_y][pe_y][pe_x] where each element
        is 1 if that PE participates in computation, or 0 if it's idle. This matrix is used
        to configure the hardware by:
        - Enabling only necessary PEs to save power
        - Defining data routing patterns
        - Handling non-aligned output dimensions

        The matrix accounts for:
        - Kernel dimensions that don't fully utilize all PEs
        - Output dimensions that don't align with PE array size
        - Multiple Y-clusters for tall kernels
        - Padding adjustments for partial PE utilization

        Args:
            params: Hardware parameters (Clusters_X/Y, PEs_X/Y, Iacts_per_PE)

        Sets:
            self.computing_mx: 4D binary matrix indicating active PEs
            self.add_up: Number of padding positions added for alignment

        Raises:
            ValueError: If kernel size exceeds hardware constraints

        Note:
            This function performs three main masking operations:
            1. Mask PEs beyond required output width (horizontal masking)
            2. Mask PEs beyond required kernel height (vertical masking)
            3. Handle multi-cluster vertical distribution for tall kernels
        """

        # Verify that kernel fits within hardware constraints
        if((self.kernel_size[0] <= params.Iacts_per_PE) & (self.kernel_size[1] <= params.PEs_Y * params.Clusters_Y)):
            # === Initialize all PEs as active ===
            self.computing_mx = [[[[1 for _ in range(params.PEs_X)]
                                            for _ in range(params.PEs_Y)]
                                            for _ in range(params.Clusters_Y)]
                                            for _ in range(params.Clusters_X)]
            amount_of_psum_per_cycle = min(params.Clusters_Y*params.Clusters_X*params.PEs_X,8)
            # === MASKING PHASE 1: Handle non-aligned output width ===
            # If output width doesn't evenly divide by PEs_X, some PEs will be unused
            available_clusters = params.Clusters_X*self.Y_Cluster_Packages
            calculation_ress = math.floor((available_clusters * params.PEs_X)/self.different_kernels_per_calculation)
            self.psum_add_up = (self.output_shape[1]) % calculation_ress
            self.psum_add_up = calculation_ress - self.psum_add_up
            self.psum_add_up = self.psum_add_up % calculation_ress
            self.add_up = self.psum_add_up * self.strideX
            # Input columns the padded output row needs: (outputs + psum_add_up) * strideX. Equal to iact_size_x + add_up
            # at stride 1 and for even widths; an odd width with a stride needs one more (7 -> 8: the last window reads the
            # right padding column), else the constructor's x loop stopped a column early (bug #41b)
            self.iact_x_add_up = (self.output_shape[1] + self.psum_add_up) * self.strideX
            # === MASKING PHASE 2: Eliminate PEs beyond computation requirements ===
            # Calculate total number of X positions needed per computation cycle
            x_values_per_cycle = self.iact_x_add_up * self.y_lines_per_calculation * self.different_kernels_per_calculation
            for x_cluster in range(params.Clusters_X):
                for y_cluster in range(params.Clusters_Y):
                    for y_pe in range(params.PEs_Y):
                        for x_pe in range(params.PEs_X):
                            # Calculate linear position of this PE in the flattened array
                            x_pos_in_pes = (x_cluster * params.PEs_X) + ((y_cluster//self.used_Y_cluster) * params.PEs_X * params.Clusters_X) + x_pe
                            # Disable PEs beyond the required computation width
                            if(x_pos_in_pes >= x_values_per_cycle):
                                self.computing_mx[x_cluster][y_cluster][y_pe][x_pe] = 0

            # === MASKING PHASE 3: Handle kernel height vs PE height ===
            if((self.kernel_size[0]*self.kernel_per_pe_cluster) < params.PEs_Y):
                # Kernel is smaller than PE array height - disable excess PEs
                for x_cluster in range(params.Clusters_X):
                    for y_cluster in range(params.Clusters_Y):
                        for y_pe in range(params.PEs_Y):
                            for x_pe in range(params.PEs_X):
                                # Disable PEs beyond kernel height
                                if((1 + y_pe) > (self.kernel_size[0]*self.kernel_per_pe_cluster)):
                                    self.computing_mx[x_cluster][y_cluster][y_pe][x_pe] = 0
            else:
                # Kernel spans multiple Y-clusters - need distributed masking
                for x_cluster in range(params.Clusters_X):
                    for y_cluster in range(params.Clusters_Y):
                        for y_pe in range(params.PEs_Y):
                            for x_pe in range(params.PEs_X):
                                # Calculate absolute Y position accounting for cluster offset
                                # Disable PEs beyond the distributed kernel height
                                if((1 + y_pe + (y_cluster % self.used_Y_cluster) * params.PEs_Y) > (self.kernel_size[0]*self.kernel_per_pe_cluster)):
                                    self.computing_mx[x_cluster][y_cluster][y_pe][x_pe] = 0
        else:
            # Kernel dimensions exceed hardware capacity
            logger.error("Can't fit model, kernel size must be adjusted.")
            raise ValueError("Can't fit model, kernel size must be adjusted.")
    
    def output_logger(self):
        """Log all computed parameters for debugging purposes.

        Outputs comprehensive debug information about layer parameters including
        refresh counts, channel usage, memory transmissions at both PE and GLB
        levels, and total transmission requirements.

        Note:
            Uses logger.debug() so output only appears when debug logging is enabled.
        """
        logger.debug("Refreshes: " + str(self.Used_refreshes))
        logger.debug("Used complete new descriptions: " + str(self.Used_refreshes))
        logger.debug("self.used_channels : " + str(self.used_channels))
        logger.debug("layer_params.needed_Iact_writes : " + str(self.needed_Iact_writes))
        logger.debug("Used_refreshes : " + str(self.Used_refreshes))
        logger.debug("layer_params.needed_psum_transmissions : " + str(self.needed_psum_transmissions))
        logger.debug("Needed transmissions: " + str(self.needed_iact_transmissions))
        logger.debug("Needed transmissions: " + str(self.needed_wght_transmissions))
        logger.debug("Needed transmissions: " + str(self.needed_psum_transmissions))
        logger.debug("Needed transmissions: " + str(self.needed_total_transmissions))

        logger.debug("Needed transmissions IACT PE : " + str(self.iact_transmissions_pe))
        logger.debug("Needed transmissions WGHT PE : " + str(self.wght_transmissions_pe))
        logger.debug("Needed transmissions PSUM PE : " + str(self.psum_transmissions_pe))
        logger.debug("Needed transmissions IACT    : " + str(self.needed_iact_transmissions))
        logger.debug("Needed transmissions WGHT    : " + str(self.needed_wght_transmissions))
        logger.debug("Needed transmissions PSUM    : " + str(self.needed_psum_transmissions))
        logger.debug("Needed transmissions TOTAL   : " + str(self.needed_total_transmissions))

    def read_data_from_layer(self, layer):
        """Extract shape and configuration parameters from a Conv2D Keras layer.

        Reads layer properties including input/output shapes, kernel dimensions,
        strides, and optional quantization parameters. Also sets control flags
        for partial sum handling and quantization.

        Args:
            layer: A Keras Conv2D layer object with attributes:
                - filters, input.shape, output.shape, kernel.shape
                - kernel_size, strides
                - Optional: store_in_psum, skip_psum, quantization_factor

        Sets:
            Layer shape attributes (input_shape, output_shape, kernel_size, etc.)
            Control flags (store_in_psum, skipPsum, choose_iact_storage_input)
            Quantization parameters (quantize array with [factor, bits] per filter)
        """
        self.layer_name = "Convolution2D"
        self.fully_connected = 0

        # Extract basic layer dimensions
        self.filters = layer.filters
        self.input_shape = layer.input.shape
        self.kernel_shape = layer.kernel.shape
        self.output_shape = layer.output.shape
        self.kernel_size = layer.kernel_size
        if(self.padding == "same"):
            self.padding_x = layer.kernel_size[0]//2
            self.padding_y = layer.kernel_size[1]//2
        self.strideX = layer.strides[0]
        self.strideY = layer.strides[1]
        # What the model asks for beyond the RTL's fixed geometry (self.padding stays "same" for the RTL);
        # check_conv_geometry refuses a layer whose model padding, dilation or groups differ (bugs #42, #43)
        self.model_padding = model_padding(layer)
        self.model_dilation = tuple(getattr(layer, "dilation_rate", None) or getattr(layer, "dilations", None) or (1, 1))
        self.model_groups = int(getattr(layer, "groups", None) or 1)

        # Check for optional partial sum storage flag
        if hasattr(layer, 'store_in_psum'):
            self.store_in_psum = layer.store_in_psum

        # Check for partial sum skip flag (for layer fusion)
        if hasattr(layer, 'skip_psum'):
            self.skipPsum = layer.skip_psum
            self.choose_iact_storage_input = 1

        # Read quantization parameters if provided, otherwise use defaults
        if hasattr(layer, 'quantization_factor'):
            for f in range(self.filters):
                self.quantize[f][0] = layer.quantization_factor[f][0]  # Scaling factor
                self.quantize[f][1] = layer.quantization_factor[f][1]  # Bit width
        else:
            # Default quantization: factor=1, 9 bits
            for f in range(self.filters):
                self.quantize[f][0] = 1
                self.quantize[f][1] = 7
        self.act_min = activation_min(layer)
        self.act_mode, self.act_negative, self.act_table, self.act_round = activation_config(layer)
        self.act_keep_table = bool(getattr(layer, "activation_keep_table", False))

        # Store input activation dimensions
        self.iact_size_x = self.input_shape[1]
        self.iact_size_y = self.input_shape[2]
        self.psum_size_x = self.output_shape[1]
        self.psum_size_y = self.output_shape[2]
        self.channels = self.input_shape[3]

    def choose_iact_location(self, layer_number, max_layers):
        """Configure activation storage and data flow flags based on layer position.

        Determines whether to load activations from DRAM or reuse from previous layer,
        and whether to send outputs back to DRAM. This enables layer fusion optimization
        by keeping intermediate activations in on-chip memory.

        Args:
            layer_number (int): Current layer index (0-indexed)
            max_layers (int): Total number of layers in the network

        Sets:
            self.choose_iact_storage_input: 1 to load from DRAM, 0 to reuse from prev layer
            self.send_values_out: 1 to write outputs to DRAM (last layer), 0 otherwise
            self.skipIact: 1 to skip activation loading (not first layer), 0 otherwise
        """
        self.choose_iact_storage_input = 1

        # Last layer must send outputs to DRAM
        if (layer_number == max_layers - 1):
            self.send_values_out = 1
        else:
            # Intermediate layers keep outputs on-chip
            self.send_values_out = 0

        # Non-first layers can skip loading activations (reuse from previous)
        if (layer_number != 0):
            self.skipIact = 1
            self.choose_iact_storage_input = 0

    def calculate_used_channels(self, params):
        """Calculate how many input channels are processed per iteration.

        Determines the channel blocking factor based on PE memory capacity and
        kernel dimensions. Channels may need to be processed in multiple iterations
        if they don't all fit in PE memory simultaneously.

        Args:
            params: Hardware parameters (Iacts_per_PE, Iacts_Addr_per_PE, PEs_Y)

        Sets:
            self.used_channels: Number of channels processed per iteration

        Note:
            The calculation considers:
            - Total activation memory per PE (Iacts_per_PE)
            - Kernel height (affects memory per channel)
            - Power-of-2 alignment for efficient addressing
        """
        # Simple case: all channels fit in PE memory
        if((self.channels*self.kernel_size[1])<params.Iacts_per_PE):
            self.used_channels = math.floor(self.channels)
        else:
            self.used_channels = 8

        # Case: kernel height allows multiple kernels per PE cluster
        if(2*self.kernel_size[0] <= params.PEs_Y):
            temp = math.ceil(self.channels/self.kernel_per_pe_cluster)
            if (self.kernel_size[0] >= 2):
                divisor = math.ceil(temp / params.Iacts_per_PE)
            else:
                divisor = math.ceil(temp / params.Iacts_Addr_per_PE)
            self.used_channels = math.ceil(temp/divisor)
            self.used_channels = 4  # Hardcoded override
        else:
            # Large kernel case: limit channels and round down to power of 2
            self.used_channels = 16//self.kernel_size[1]
            self.used_channels = 1 << (self.used_channels.bit_length() - 1)  # Round down to 2^n
            if (self.used_channels == 0):
                assert False
        self.used_channels = min(self.channels,self.used_channels)
        self.channel_div_trans = math.ceil(self.used_channels/2)

    def calculate_needed_refreshes_mx(self, params):
        """Generate a matrix of refresh cycle counts for each transmission iteration.

        Creates a 2D matrix where each row represents one transmission iteration
        (combination of IACT/WGHT/PSUM transmission indices) and contains three values:
        [0] = incremental refreshes for this iteration
        [1] = cumulative refreshes at start of iteration
        [2] = cumulative refreshes at end of iteration

        This matrix is used during execution to track which refresh cycle range
        corresponds to each data transmission phase.

        Args:
            params: Hardware parameters (SERIAL flag)

        Sets:
            self.needed_total_transmissions: Total number of transmission iterations
            self.needed_refreshes_mx: 2D array [iteration][start/end/delta] of refresh counts

        Note:
            In SERIAL mode, there's only one transmission iteration.
            In parallel mode, iterations = iact_trans * wght_trans * psum_trans.
        """
        if (params.SERIAL == 1):
            # Serial mode: single transmission iteration
            self.needed_total_transmissions = 1
            self.needed_refreshes_mx = [[1 for _ in range(3)] for _ in range(1)]
            self.needed_refreshes_mx[0][2] = self.Used_refreshes  # End refresh count
            self.needed_refreshes_mx[0][1] = 0                    # Start refresh count
            self.needed_refreshes_mx[0][0] = self.Used_refreshes  # Delta refreshes
        else :
            # Parallel mode: multiple transmission iterations
            self.needed_total_transmissions = self.needed_psum_transmissions * \
                                                self.needed_wght_transmissions * \
                                                self.needed_iact_transmissions
            self.needed_refreshes_mx = [[1 for _ in range(3)] for _ in range(self.needed_total_transmissions)]

            for layer_repetition in range(self.needed_total_transmissions):
                # Calculate cumulative refresh count at end of this iteration
                self.needed_refreshes_mx[layer_repetition][2] = math.floor(((math.floor(math.floor(layer_repetition/self.iact_transmissions_pe)/self.needed_wght_transmissions)+1)/ \
                    self.needed_total_transmissions) * self.Used_refreshes)
                # Align to cluster boundary
                self.needed_refreshes_mx[layer_repetition][2] = self.needed_refreshes_mx[layer_repetition][2] - (self.needed_refreshes_mx[layer_repetition][2]%self.used_Y_cluster)

                # Calculate cumulative refresh count at start of this iteration
                self.needed_refreshes_mx[layer_repetition][1] = math.floor((math.floor(math.floor(layer_repetition/self.iact_transmissions_pe)/self.needed_wght_transmissions)/ \
                    self.needed_total_transmissions) * self.Used_refreshes)
                # Align to cluster boundary
                self.needed_refreshes_mx[layer_repetition][1] = self.needed_refreshes_mx[layer_repetition][1] - (self.needed_refreshes_mx[layer_repetition][1]%self.used_Y_cluster)

                # Delta: refreshes executed in this iteration
                self.needed_refreshes_mx[layer_repetition][0] = self.needed_refreshes_mx[layer_repetition][2] - self.needed_refreshes_mx[layer_repetition][1]

        self.needed_cycles = self.Used_refreshes

    def calculate_used_refreshes(self, params):
        """Calculate total number of refresh cycles needed to execute this layer.

        Computes how many execution cycles (refreshes) are required based on:
        - Output dimensions and number of output positions
        - Available PE resources
        - Transmission iterations needed for IACT/WGHT/PSUM
        - Single vs multi-cluster computation mode

        Args:
            params: Hardware parameters (PEs_X, Clusters_X, etc.)

        Sets:
            self.Used_refreshes: Total refresh cycles needed for layer execution

        Note:
            Uses match/case on single_cluster_computation mode:
            - Mode 1: Single cluster computation
            - Mode 2: Single X-cluster computation
            - Default: Full multi-cluster computation
        """
        self.Used_refreshes = math.ceil(self.output_shape[2] * math.ceil(self.output_shape[1]/(((params.Clusters//self.used_Y_cluster)//self.different_kernels_per_calculation)*params.PEs_X)))
        self.Used_refreshes = math.ceil(self.iact_transmissions_pe * self.Used_refreshes * math.ceil(math.ceil(self.filters/self.different_kernels_per_calculation)/self.used_psum_per_PE))

    def calculate_single_cluster_computation(self, params):
        """Determine if layer can use single-cluster optimization mode.

        Analyzes output dimensions to determine if the layer is small enough to
        execute within a single cluster or single X-cluster group. This optimization
        reduces routing complexity and may improve performance for small layers.

        Args:
            params: Hardware parameters (SERIAL flag)

        Sets:
            self.single_cluster_computation:
                0 = multi-cluster (default)
                1 = single cluster (output width <= 4)
                2 = single X-cluster (output width <= 8)

        Note:
            Only applies in parallel mode (SERIAL == 0).
        """
        if (params.SERIAL == 0):
            # Check if output fits in single X-cluster
            if (self.output_shape[1] <= 8):
                self.single_cluster_computation = 2
            # Check if output fits in single cluster
            if (self.output_shape[1] <= 4):
                self.single_cluster_computation = 1

    def calculate_pe_transmissions(self, params):
        """Calculate transmission iterations needed at the PE level for IACT/WGHT/PSUM.

        Determines how many times data must be transmitted to PEs based on:
        - PE memory capacity for activations, weights, and partial sums
        - Number of input channels and output filters
        - Computation mode (single vs multi-cluster)

        This is a critical calculation that affects:
        - Memory bandwidth requirements
        - Total execution cycles
        - Data reuse patterns

        Args:
            params: Hardware parameters (PEs_Y, Wghts_per_PE, Psums_per_PE, etc.)

        Sets:
            self.iact_transmissions_pe: Activation transmission iterations
            self.wght_transmissions_pe: Weight transmission iterations
            self.psum_transmissions_pe: Partial sum transmission iterations
            self.used_wght_per_PE: Weights stored per PE
            self.used_psum_per_PE: Partial sums stored per PE
            self.all_transmissions_of_pe: Product of all PE transmissions

        Note:
            Complex logic with multiple cases based on whether weights/psums fit
            in PE memory and the computation mode.
        """
        # === Calculate Activation Transmissions ===
        # Depends on computation mode and how channels are distributed
        match self.single_cluster_computation:
            case 1:
                # Single cluster: divide channels by used_channels and PEs_Y
                self.iact_transmissions_pe = math.ceil(self.input_shape[3]/(self.used_channels*params.PEs_Y))
            case 2:
                # Single X-cluster: same calculation as case 1
                self.iact_transmissions_pe = math.ceil(self.input_shape[3]/(self.used_channels*params.PEs_Y))
            case _:
                # Multi-cluster: use channel difference metric
                self.iact_transmissions_pe = math.ceil(self.diff_iact_layer/self.kernel_per_pe_cluster)

        # === Calculate Weight and Psum Transmissions ===
        # Two main cases: weights fit in PE memory vs. weights require multiple loads
        if(((self.filters * self.used_iact_per_PE)//self.different_kernels_per_calculation) <= params.Wghts_per_PE):
            # CASE 1: All weights fit in PE memory
            if (self.filters//self.different_kernels_per_calculation <= 16):
                # Small number of filters: use all at once
                self.used_psum_per_PE = math.ceil(self.filters/self.different_kernels_per_calculation)
                self.wght_transmissions_pe = math.ceil(self.channels/(self.used_channels*self.kernel_per_pe_cluster))
            else :
                # Many filters: limit to 16 psums per PE. The stream carries one weight set per filter group of
                # 16 psums per PE and channel batch, the sets the RTL reads in needed_wght_cycles passes. It was
                # ceil(channels / channel_div_trans), right only by coincidence (2 channels and 2 filter groups,
                # or 4+ channels): with one input channel it was 1, the second filter group was never sent and the
                # RTL computed filters 16 ... 31 with the weights of 0 ... 15 (bug #39, found when the RTL fix of
                # #17 stopped padding MNIST Conv1 to two channels; upstream 36395dd has the same formula).
                self.used_psum_per_PE = 16
                self.wght_transmissions_pe = math.ceil(self.channels/(self.used_channels*self.kernel_per_pe_cluster)) * \
                    math.ceil(self.filters/(self.used_psum_per_PE*self.different_kernels_per_calculation))
            # Weights per PE = psums * activations
            self.used_wght_per_PE = self.used_psum_per_PE*self.used_iact_per_PE
        else:
            # CASE 2: Weights don't fit - need to tile/split
            # Calculate tiling factor based on kernel size
            if (self.kernel_size[0] == 5):
                wght_factor = math.ceil((self.filters*self.used_iact_per_PE)/160)
            else:
                wght_factor = math.ceil((self.filters*self.used_iact_per_PE)/params.Wghts_per_PE)
            # Calculate weights and psums per PE based on computation mode
            match self.single_cluster_computation:
                case 1:
                    # Single cluster: divide filters across all clusters
                    self.used_wght_per_PE = math.ceil(self.filters/params.Clusters)*self.used_iact_per_PE
                    self.used_psum_per_PE = int(self.used_wght_per_PE/self.used_iact_per_PE)
                case 2:
                    # Single X-cluster: divide across Y-clusters only
                    self.used_wght_per_PE = math.ceil(self.filters/params.Clusters_Y)*self.used_iact_per_PE
                    self.used_psum_per_PE = int(self.used_wght_per_PE/self.used_iact_per_PE)
                case _:
                    # Multi-cluster: use tiling factor
                    self.used_wght_per_PE = math.ceil(self.filters/wght_factor)*self.used_iact_per_PE
                    self.used_psum_per_PE = int(self.filters/wght_factor)

            # Calculate weight transmission iterations based on mode
            self.wght_transmissions_pe = math.ceil(self.channels/(self.used_channels*self.kernel_per_pe_cluster)) * math.ceil(self.filters *self.used_iact_per_PE / self.used_wght_per_PE / self.different_kernels_per_calculation)
        # === Calculate Partial Sum Transmissions ===
        if(math.ceil(self.used_iact_per_PE/self.used_wght_per_PE) <= params.Psums_per_PE):
            # Partial sums fit in PE memory - single transmission
            self.psum_transmissions_pe = 1
        else:
            # Partial sums exceed PE memory - need multiple transmissions
            self.psum_transmissions_pe = math.ceil(self.filters / params.Psums_per_PE)
            logger.debug("Error Code 5, Overused PSUM per PE, not implemented flow yet")

        # Total transmission iterations = product of all three types
        self.all_transmissions_of_pe = self.iact_transmissions_pe * self.wght_transmissions_pe * self.psum_transmissions_pe

    def calculate_glb_transmissions(self, params):
        """Calculate transmission iterations needed at the Global Buffer (GLB) level.

        Determines how many times data must be transmitted between DRAM and GLB
        based on GLB memory capacity and the amount of data to be processed.
        Works in conjunction with PE-level transmissions to compute total bandwidth.

        Args:
            params: Hardware parameters (NUM_GLB_PSUM, NUM_GLB_IACT, memory sizes, etc.)

        Sets:
            self.psum_transmissions_glb: Partial sum GLB transmission iterations
            self.wght_transmissions_glb: Weight GLB transmission iterations (typically 1)
            self.iact_transmissions_glb: Activation GLB transmission iterations
            self.needed_psum_transmissions: Total psum transmissions (PE * GLB)
            self.needed_wght_transmissions: Total weight transmissions (PE * GLB)
            self.needed_iact_transmissions: Total activation transmissions (PE * GLB)

        Note:
            GLB transmissions depend on:
            - GLB memory capacity (Psum_Mem_Addr_Words, Iact_Mem_Addr_Words)
            - Number of GLB banks (NUM_GLB_PSUM, NUM_GLB_IACT)
            - Output dimensions and PE-level transmission requirements
        """
        # === Calculate Partial Sum GLB Transmissions ===
        # Based on output size, GLB banks, clusters, and memory addressing
        self.psum_transmissions_glb = math.ceil(((math.ceil(self.output_shape[1]/params.NUM_GLB_PSUM) * \
                                    self.output_shape[2] * math.ceil(self.output_shape[3]/ self.wght_transmissions_pe)) / \
                                    params.Clusters_X / 2 / params.Clusters_Y) \
                                    / self.psum_transmissions_pe / self.wght_transmissions_pe / params.Psum_Mem_Addr_Words)

        # === Weight GLB Transmissions ===
        # Typically 1 - weights loaded once and reused
        self.wght_transmissions_glb = 1

        # === Calculate Total Transmissions (PE * GLB) ===
        self.needed_psum_transmissions = self.psum_transmissions_pe * self.psum_transmissions_glb
        self.needed_wght_transmissions = self.wght_transmissions_pe * self.wght_transmissions_glb

        # === Calculate Activation GLB Transmissions ===
        if (params.SERIAL == 1):
            # Serial mode: single GLB transmission
            self.iact_transmissions_glb = 1
        else :
            # Parallel mode: complex calculation based on:
            # - Total refresh cycles
            # - Memory address capacity
            # - Channels and kernel size
            # - Required activation writes
            self.iact_transmissions_glb = \
            math.ceil(math.ceil(self.Used_refreshes/self.wght_transmissions_pe/self.needed_psum_transmissions/self.iact_transmissions_pe)/math.floor(params.Iact_Mem_Addr_Words/\
            ((math.ceil((self.channel_div_trans*self.kernel_size[0])) + (math.ceil((self.used_channels + 1)/6)))* self.needed_Iact_writes)))

        # Total activation transmissions
        self.needed_iact_transmissions = self.iact_transmissions_pe * self.iact_transmissions_glb

    def calculate_fpga_parameters(self, params):
        """Calculate FPGA-specific timing and buffering parameters.

        Computes additional parameters needed for FPGA implementation including
        standing cycles (idle/setup time) and activation line buffering requirements.
        These parameters affect the FPGA datapath timing and memory organization.

        Args:
            params: Hardware parameters (Clusters, PEs_X)

        Sets:
            self.iact_converter_buffer_addr_max_cycles: Number of standing/idle cycles needed
            self.iact_x_lines: Number of activation lines to buffer in X dimension

        Note:
            Standing cycles account for pipeline fill time and setup overhead.
            X-lines buffering is sized to hold the sliding window for convolution.
        """
        # Set X-line buffer size for sliding window (kernel height + input height - 1)
        self.iact_x_lines = self.kernel_size[1] + self.iact_size_y - 1
        # Update standing cycles based on channel packing
        if (self.buffer_cycles_for_x_iact != 1):
            self.iact_converter_buffer_addr_max_cycles = self.channel_div_trans * self.needed_Iact_writes
        else:
            self.iact_converter_buffer_addr_max_cycles = (self.kernel_size[1] + self.iact_size_y - 1) * self.iact_x_line_repetitions * self.channel_div_trans * self.needed_Iact_writes
        self.iact_converter_buffer_addr_max_cycles = self.channel_div_trans * self.needed_Iact_writes

    def  get_pagu_values(self, params):
        self.iact_read_limit_0 = (self.channel_div_trans*self.needed_Iact_writes) - 1
        self.iact_read_limit_1 = math.ceil(self.diff_iact_layer) - 1
        self.iact_read_limit_2 = self.needed_wght_cycles - 1
        self.iact_read_limit_3 = self.iact_x_line_repetitions - 1
        self.iact_read_limit_4 = math.ceil(self.iact_size_y/self.strideY) - 1
        self.iact_read_inc_0 = 1
        self.iact_read_inc_1 = self.iact_repetitions_per_write * params.NUM_GLB_IACT
        self.iact_read_inc_2 = (self.iact_size_y + self.padding_y * 2) * self.iact_read_inc_1
        if ((self.Y_Cluster_Packages == 1) & (params.Clusters_X == 1)):
            self.iact_read_inc_3 = self.channel_div_trans * params.NUM_GLB_PSUM * self.strideX
        else:
            self.iact_read_inc_3 = self.channel_div_trans * self.needed_Iact_writes * params.NUM_GLB_IACT
            if (((params.Clusters_X * self.Y_Cluster_Packages)-1) * (params.NUM_GLB_PSUM * self.strideX) < self.kernel_shape[0] - 1):
                self.iact_read_inc_3 = self.iact_read_inc_3 + (((params.Clusters_X * self.Y_Cluster_Packages)-1) * ((params.NUM_GLB_PSUM + 1) * self.strideX) - self.kernel_shape[0])
        self.iact_read_inc_4 = self.iact_read_inc_1*self.strideY

        if (self.used_channels == 1):
            lines_in_words = ((self.iact_size_y+(self.padding_y*2)+1)/2)
        else:
            lines_in_words = (self.iact_size_y+(self.padding_y*2))
        self.iact_write_limit_0 = self.iact_buffer_words_per_write - 1
        self.iact_write_limit_1 = self.iact_x_line_repetitions - 1
        self.iact_write_limit_2 = (self.kernel_size[0] + self.iact_size_y - 1) - 1
        self.iact_write_limit_3 = 0
        self.iact_write_limit_4 = 0
        self.iact_write_inc_0 = lines_in_words * self.channel_div_trans * self.needed_Iact_writes * self.diff_iact_layer
        self.iact_write_inc_0 = 1
        self.iact_write_inc_1 = self.channel_div_trans * self.needed_Iact_writes
        self.iact_write_inc_1 = self.iact_write_limit_2 * self.iact_buffer_words_per_write
        self.iact_write_inc_2 = self.iact_buffer_words_per_write

        self.pagu_wght_limit = int((self.iact_x_add_up%params.NUM_GLB_PSUM)+self.iact_x_add_up) * self.y_lines_per_calculation * self.different_kernels_per_calculation * self.used_Y_cluster

        max_channels = min(self.different_kernels_per_calculation,4)
        self.psum_pagu_cs_limit[0] = max_channels - 1
        self.psum_pagu_cs_limit[1] = math.ceil(4/max_channels) - 1
        self.psum_pagu_cs_limit[2] = 1 - 1
        self.psum_pagu_cs_limit[3] = math.ceil(self.Y_Cluster_Packages*params.Clusters_X/self.different_kernels_per_calculation) - 1
        self.psum_pagu_cs_limit[4] = self.iact_x_line_repetitions * self.psum_size_y - 1
        self.psum_pagu_cs_limit[5] = math.floor(self.different_kernels_per_calculation/max_channels) - 1
        if (self.different_kernels_per_calculation == 1):
            self.psum_pagu_cs_inc[0] = 0
            self.psum_pagu_cs_inc[1] = 0
        else:
            self.psum_pagu_cs_inc[0] = math.ceil(self.used_X_cluster/self.different_kernels_per_calculation)
            self.psum_pagu_cs_inc[1] = 0
        self.psum_pagu_cs_inc[2] = 0
        self.psum_pagu_cs_inc[3] = 1
        self.psum_pagu_cs_inc[4] = 0
        self.psum_pagu_cs_inc[5] = max_channels*(self.used_Y_cluster*(math.floor(self.used_X_cluster/self.different_kernels_per_calculation)))

        self.compact_and_pad_in_place(self.psum_pagu_cs_limit, self.psum_pagu_cs_inc)

        self.psum_pagu_loop_limit[0] = max_channels - 1
        self.psum_pagu_addr_inc[0] = 0

        self.psum_pagu_loop_limit[1] = math.ceil(4/max_channels) - 1
        self.psum_pagu_addr_inc[1] = 1

        self.psum_pagu_loop_limit[2] =  math.ceil(self.used_X_cluster/self.different_kernels_per_calculation) - 1
        self.psum_pagu_addr_inc[2] = 0

        self.psum_pagu_loop_limit[3] = self.iact_x_line_repetitions * self.psum_size_y - 1
        self.psum_pagu_addr_inc[3] = math.ceil(self.filters/self.different_kernels_per_calculation)

        self.psum_pagu_loop_limit[4] = math.floor(self.different_kernels_per_calculation/max_channels) - 1
        self.psum_pagu_addr_inc[4] = 0

        self.psum_pagu_loop_limit[5] = math.ceil(self.filters/4) - 1
        self.psum_pagu_addr_inc[5] = math.ceil(4/max_channels)
        self.compact_and_pad_in_place(self.psum_pagu_loop_limit, self.psum_pagu_addr_inc)

    def compact_and_pad_in_place(self, primary_list: list, secondary_list: list) -> None:
        write_idx = 0
        n = len(primary_list)
        
        for read_idx in range(n):
            if primary_list[read_idx] != 0:
                primary_list[write_idx] = primary_list[read_idx]
                secondary_list[write_idx] = secondary_list[read_idx]
                write_idx += 1
                
        while write_idx < n:
            primary_list[write_idx] = 0
            secondary_list[write_idx] = 0
            write_idx += 1

    def  calculate_transmission_cycles(self, params):
        self.iact_cycles_one_word_all_ram = math.ceil((params.IACT_RAM_CELLS*params.IACT_RAM_CELLS_WORD_BITWIDTH)/params.DMA_BITWIDTH)
        self.trans_cycles_iact = math.ceil(params.IACT_Bitwidth*self.iact_size_x*self.iact_size_y*self.channels / params.DMA_BITWIDTH)
        missing_cycles = (self.iact_cycles_one_word_all_ram - (self.trans_cycles_iact % self.iact_cycles_one_word_all_ram))%self.iact_cycles_one_word_all_ram
        self.trans_cycles_iact =  self.trans_cycles_iact + missing_cycles

        self.calculate_wght_transmission_cycles(params)

        
        temp = math.ceil(params.NUM_GLB_PSUM * (params.Clusters * params.DATA_PSUM_BITWIDTH/params.DMA_BITWIDTH))
        self.trans_cycles_psum = self.filters * self.iact_size_y * self.iact_x_line_repetitions * temp

    def calculate_wght_transmission_cycles(self, params):
        """The weight part of calculate_transmission_cycles (moved here unchanged, 2026-12-21): DMA words of the
        convolution weight stream. test_utils_main.set_wght_block calls it alone after changing the block length
        (OPENEYE_WGHT_BLOCK, N:M0 step P1.3); calling the whole calculate_transmission_cycles again would also reset
        trans_cycles_psum, which set_bias_per_filter changes afterwards."""
        self.wght_cycles_one_word_all_ram = math.ceil((params.Clusters*params.NUM_GLB_WGHT*params.WGHT_RAM_CELLS_WORD_BITWIDTH)/params.DMA_BITWIDTH)
        # weight words per PE as the PE reads them (column-aligned for dense weights, bug #48)
        self.trans_cycles_wght = self.needed_wght_transmissions * wght_words_per_pe(self, params) * math.ceil(params.NUM_GLB_WGHT * params.Clusters * params.WGHT_Trans_Bitwidth / params.DMA_BITWIDTH)

    def set_bias_per_filter(self, params):
        """Choose the bias stream of a Conv2D layer: once per filter (bias_per_filter = 1) or the whole map (0).

        The old stream (PsumStreamMapper.get_psum_stream) sends, for every x pass and output row, every filter group's
        words; GET_BIAS of psum_pipeline.v shifts CONV_BIAS_CYCLES = ceil(Clusters * NUM_GLB_PSUM / PSUM_OUTPUT_WORDS)
        words into one psum buffer address. Hardware built with BIAS_PER_FILTER_EN = 1 rebuilds that buffer itself from
        one bias per filter (doc/experiments/2026-11-17_bias_per_filter.md); it can do so when every address holds one
        whole filter group, i.e. when the stream is regular:
          * DMA 32 or 64 bit (PSUM_OUTPUT_WORDS of the RTL = the biases per word of the Python stream; at 128 bit the
            two differ, the old stream is kept as it is),
          * the filters split into whole groups of different_kernels_per_calculation, and the group fills an address
            (block_length x groups = CONV_BIAS_CYCLES),
          * at most QUANT_AMOUNT filters (the bias table) and 2047 groups (the 11-bit field bias_groups).
        Otherwise the layer keeps the old stream; the result is the same, only the load time differs."""
        self.bias_per_filter = 0
        self.bias_groups = 0
        if not int(getattr(params, "BIAS_PER_FILTER_EN", 0)) or not getattr(params, "SERIAL", True):
            return
        name = str(getattr(self, "layer_name", "?"))
        reason = None
        per_word = min(2, params.DMA_BITWIDTH // params.DATA_PSUM_BITWIDTH)
        rtl_per_word = 2 if params.DMA_BITWIDTH == 64 else 1
        groups = self.different_kernels_per_calculation
        if self.fully_connected:
            reason = "fully connected"
        elif params.DMA_BITWIDTH not in (32, 64) or per_word != rtl_per_word:
            reason = f"DMA {params.DMA_BITWIDTH} bit"
        elif groups < 1 or groups > 31 or self.filters % groups:
            reason = f"{self.filters} filters in groups of {groups}"
        elif ((params.NUM_GLB_PSUM // per_word) * params.Clusters) // groups * groups != \
                math.ceil(params.Clusters * params.NUM_GLB_PSUM / rtl_per_word):
            reason = f"groups of {groups} do not fill a psum buffer address"
        elif self.filters > params.QUANT_AMOUNT or self.filters // groups > 2047:
            reason = f"{self.filters} filters, bias table of {params.QUANT_AMOUNT}"
        if reason:
            logger.info("%s: bias per filter off (%s), the whole bias map is sent", name, reason)
            return
        # words of the per-output stream (PsumStreamMapper.get_psum_stream): filters x rows x x passes x block length
        old_words = self.filters * self.iact_size_y * self.iact_x_line_repetitions * \
            (((params.NUM_GLB_PSUM // per_word) * params.Clusters) // groups)
        self.bias_per_filter = 1
        self.bias_groups = self.filters // groups
        self.trans_cycles_psum = math.ceil(self.filters / per_word)
        logger.info("%s: bias per filter on: %d filters, %d group(s) of %d, %d DMA words instead of %d", name,
                    self.filters, self.bias_groups, groups, self.trans_cycles_psum, old_words)

    def write_conv2d_layer(self, layer_parameters, layer, params, layer_number, max_layers):
        """Compute all configuration parameters for a Conv2D layer.

        This is the main orchestrator method for Conv2D layers. It calls a sequence
        of specialized calculation methods to determine all hardware configuration
        parameters needed to execute the convolution on the OpenEye accelerator.

        The calculation flow:
        1. Read layer dimensions and properties
        2. Determine data flow (load from DRAM vs reuse)
        3. Calculate computation requirements
        4. Determine PE allocation and clustering
        5. Calculate transmission requirements (PE and GLB levels)
        6. Generate computing matrix (active PE bitmap)
        7. Calculate timing parameters (delays, cycles)
        8. Calculate FPGA-specific parameters

        Args:
            layer_parameters (list): Previously computed parameters for other layers
            layer: Keras Conv2D layer object with shape and configuration
            params: OpenEye hardware parameters
            layer_number (int): Index of this layer (0-indexed)
            max_layers (int): Total number of layers in network

        Note:
            This method updates all instance attributes with computed values.
            See class docstring for complete list of attributes set.
        """
        # === Phase 1: Read layer configuration ===
        self.read_data_from_layer(layer)
        self.choose_iact_location(layer_number, max_layers)

        # === Phase 2: Calculate computation requirements ===
        self.calculate_total_computations()
        self.check_for_multiple_lines_per_computation(params)
        self.calculate_single_cluster_computation(params)
        self.iact_x_per_cluster = self.strideX * params.NUM_GLB_PSUM
        # === Phase 3: Calculate PE allocation ===
        # Determine if multiple kernels fit per PE cluster
        if (math.floor(params.PEs_Y/self.kernel_size[0]) > 1):
            self.kernel_per_pe_cluster = math.floor(params.PEs_Y/self.kernel_size[0])
            self.kernel_per_pe_cluster = 1 << (self.kernel_per_pe_cluster.bit_length() - 1) # Round down to power of 2
            self.kernel_per_pe_cluster = 1 # Harcoded to 1 kernel per cluster
        # === Phase 4: Calculate activation handling ===
        self.calculate_iact_transmissions(params)
        self.calculate_used_channels(params)
        # Calculate activation address entries based on kernel size
        if (self.kernel_size[0] == 1):
            self.used_iact_addr_per_PE = self.used_channels  # 1x1 convolution: minimal addressing
        else:
            self.used_iact_addr_per_PE = self.used_channels

        # Calculate DMA streaming cycles for input data
        self.iact_stream_cycles = math.ceil(self.input_shape[1] * self.input_shape[2] * self.input_shape[3] / params.IACT_RAM_CELLS / (params.DMA_BITWIDTH//params.IACT_Bitwidth))

        # Calculate channel iteration metrics
        self.diff_iact_layer = math.ceil(self.input_shape[3]/self.used_channels)
        if (layer_number != max_layers - 1):
            # Store next layer's channel requirements for inter-layer optimization
            self.diff_iact_layer_next_layer = layer_parameters[max_layers - layer_number - 2].used_channels
            if (layer_parameters[max_layers - layer_number - 2].layer_name == "Dense"):
                self.diff_iact_layer_next_layer = 4

        # Total activations per PE = kernel height * channels per iteration
        self.used_iact_per_PE = self.kernel_size[1] * self.used_channels

        # === Phase 5: Calculate transmission requirements ===
        self.calculate_pe_transmissions(params)

        # === Phase 6: Calculate clustering and cycles ===
        self.calculate_used_Y_cluster(params)
        self.calculate_used_refreshes(params)
        self.calculate_computing_matrix(params)
        # Input rows the output rows need, as iact_x_add_up for the columns: ceil(iact_size_y / strideY) * strideY.
        # Equal to iact_size_y at stride 1 and for even heights; an odd height with a stride needs the bottom padding row
        # too (7 -> 8), else the last output row read whatever followed the image (bug #41d)
        self.iact_y_add_up = math.ceil(self.iact_size_y / self.strideY) * self.strideY
        x_size = (self.iact_x_add_up+2*self.padding_x-self.strideX+1)
        y_size = (self.iact_y_add_up+2*self.padding_y-self.strideY+1)
        self.iact_glb_writing_cycles = self.diff_iact_layer*y_size*x_size*self.channel_div_trans + 1
        # === Phase 7: Calculate timing parameters ===
        # Partial sum delay for accumulation pipeline
        self.psum_delay = int(max([(math.ceil(self.used_psum_per_PE) - 2) - (self.used_Y_cluster * params.PEs_Y * 2),0]))

        self.used_X_cluster = params.Clusters_X * self.Y_Cluster_Packages

        # Calculate data field lengths for DMA
        self.iact_addr_len = 1
        self.iact_data_len = math.ceil(self.used_iact_per_PE/(math.ceil(params.DMA_BITWIDTH/params.Clusters_X)/params.IACT_WOH_Bitwidth))

        # === Phase 8: Calculate GLB transmissions ===
        self.calculate_glb_transmissions(params)

        # Calculate weight address entries based on computation mode
        
        self.used_wght_addr_per_PE = (math.ceil(self.kernel_size[0] * self.channels/self.kernel_per_pe_cluster / self.iact_transmissions_pe)) + 2

        # Clamp weight addresses to hardware limit
        if(self.used_wght_addr_per_PE == (params.Wghts_Addr_per_PE + 1)):
            self.used_wght_addr_per_PE = self.used_wght_addr_per_PE - 1


        # Calculate partial sum storage requirements
        self.psum_storage_cycles = self.diff_iact_layer
        self.psum_storage_cycles = self.diff_iact_layer
        temp1 = math.ceil(self.strideX * self.iact_size_x/((params.IACT_RAM_CELLS*8)//4))
        if ((self.iact_size_x/((params.IACT_RAM_CELLS*8)//4) >= 1) & (self.iact_x_line_repetitions >= 2)):
            temp2 = 2
        else:
            temp2 = 1
        self.buffer_cycles_for_x_iact = max(temp1,temp2)
        if (self.iact_x_line_repetitions != 1):
            addition = self.kernel_size[1]
        else:
            addition = 0
        self.buffer_cycles_for_x_iact = math.ceil((self.strideX*(addition+(params.Clusters_X*params.Clusters_Y*params.PEs_X)))/(params.IACT_RAM_CELLS*(8//4)))
        self.buffer_cycles_for_x_iact = 1
        if (self.buffer_cycles_for_x_iact == 1):
            self.needed_iact_buffer_words = self.iact_x_line_repetitions*self.needed_Iact_writes*math.ceil((self.channel_div_trans*(self.kernel_size[1]+self.iact_y_add_up-self.strideY)))*2
        else :
            self.needed_iact_buffer_words = self.iact_x_line_repetitions*self.needed_Iact_writes*self.channel_div_trans*2
        if (self.buffer_cycles_for_x_iact == 1):
            self.start_param_array = (1 << math.ceil((self.different_kernels_per_calculation * self.y_lines_per_calculation * self.used_Y_cluster * math.ceil(self.iact_x_add_up / params.NUM_GLB_PSUM)))) - 1
        else:
            self.start_param_array = (1 << math.ceil((params.Clusters_X*params.Clusters_Y)/self.buffer_cycles_for_x_iact)) - 1
        # Calculated the limit of iact buffers that need activations
        if (self.used_channels == 1):
            self.limit_increase = math.floor((self.iact_size_x*2)/(2*4))
            self.initial_upper_limit = self.limit_increase
            self.overhang_discrepancy  = (self.iact_size_x*2)%(params.WORDS_PER_CYCLE*4)
        else:
            words_per_iact_glb = params.WORDS_PER_CYCLE*4
            if (self.buffer_cycles_for_x_iact == 1):
                if (self.iact_x_line_repetitions == 1):
                    self.limit_increase = (self.iact_size_x*self.used_channels*self.strideX)//words_per_iact_glb
                    self.overhang_discrepancy  = (self.iact_size_x*self.used_channels)%words_per_iact_glb
                    if (self.limit_increase == params.IACT_RAM_CELLS):
                        self.initial_upper_limit = 0
                    else:
                        self.initial_upper_limit = self.limit_increase + self.strideX
                else:
                    self.limit_increase = (self.iact_size_x*self.used_channels*self.strideX)/words_per_iact_glb
                    self.overhang_discrepancy  = math.floor(words_per_iact_glb*((self.limit_increase/self.iact_x_line_repetitions)%1))
                    self.limit_increase = math.floor(self.limit_increase/self.iact_x_line_repetitions)
                    self.initial_upper_limit = self.limit_increase + self.strideX
                    if (self.overhang_discrepancy != 0):
                        self.initial_upper_limit = self.initial_upper_limit + 2

            else :
                self.limit_increase = math.ceil(((params.Clusters_X*params.Clusters_Y*params.PEs_X*self.strideX)//self.buffer_cycles_for_x_iact)/(words_per_iact_glb//self.used_channels))
                self.initial_upper_limit = self.limit_increase + 1


        self.iteration_for_kernels = math.ceil(self.diff_iact_layer_next_layer / self.different_kernels_per_calculation)
        self.needed_wght_cycles = math.ceil(self.filters/(self.used_psum_per_PE * self.different_kernels_per_calculation))
        if ((params.Clusters_X * params.NUM_GLB_PSUM) == 4):
            psum_cycles = 2
        else:
            psum_cycles = 1
        if (layer_number != max_layers - 1):
            # SEND_PSUM_TO_IACT reads the pixels of one cluster per cycle, one per
            # write-back lane (WRITEBACK_WORDS in OpenEye_FPGA.v). The fixed 4 ended
            # the write-back half way with NUM_GLB_PSUM = 2 (bug #25).
            writeback_lanes = min(params.TRANS_WORDS, params.NUM_GLB_PSUM)
            # Count output pixels: a padded output row is iact_x_add_up / strideX wide and there are
            # ceil(iact_size_y / strideY) rows (with input sizes a strided layer wrote 4 x too many, the rows after its
            # image held junk that the next strided layer read as its bottom padding row, bug #41d)
            self.fsm_psum_limit = math.ceil((self.iact_x_add_up // self.strideX) * self.filters *
                                            math.ceil(self.iact_size_y / self.strideY) / writeback_lanes)
            self.fsm_psum_limit = self.fsm_psum_limit + 11
        else:
            self.fsm_psum_limit = ((self.iact_x_add_up * psum_cycles * self.different_kernels_per_calculation * self.needed_wght_cycles * self.used_psum_per_PE * self.iact_size_y)//8) + 12
        if (self.channels == 1):
            self.iact_converter_max_cycles = math.ceil(self.buffer_cycles_for_x_iact*self.iact_x_line_repetitions*(self.iact_size_y +  self.kernel_size[1])/2)
        else:
            """if (self.iact_x_line_repetitions != 1):
                self.iact_converter_max_cycles = self.iact_x_line_repetitions*((self.iact_size_y + self.kernel_size[1]) - 1)
            else:"""
            self.iact_converter_max_cycles = self.buffer_cycles_for_x_iact*self.iact_x_line_repetitions*((self.iact_size_y + self.kernel_size[1]) - 1)
        if (self.buffer_cycles_for_x_iact == 1):
            full_temp = self.needed_Iact_writes * self.channel_div_trans
            dilation_pes = (self.kernel_shape[0]-self.strideX) - ((math.floor(params.Clusters/self.used_Y_cluster) - 1) * params.NUM_GLB_PSUM * self.strideX)
            dilation_pes = max(0,dilation_pes)
            less_temp = full_temp - (dilation_pes * self.channel_div_trans)
            self.iact_repetitions_per_write = (self.iact_x_line_repetitions-1) * less_temp + full_temp
            self.iact_buffer_words_per_write =  self.iact_repetitions_per_write * ((self.iact_y_add_up + self.kernel_size[1]) - self.strideY) * self.diff_iact_layer

        else:
            self.iact_buffer_words_per_write = self.needed_Iact_writes * self.channel_div_trans
        self.iact_x_pos_inc = self.strideX * (params.NUM_GLB_PSUM * (self.Y_Cluster_Packages * params.Clusters_X))
        
        # Input storage is serial, while the read schedule broadcasts one
        # neighboring pixel per activation port in parallel.
        self.iact_buffer_words_per_write *= params.NUM_GLB_IACT
        self.iact_words_per_compute = ((self.needed_Iact_writes * self.kernel_size[1] ) * self.used_channels) + 1

        self.lower_bound = (self.padding_y * self.buffer_cycles_for_x_iact * self.iact_x_line_repetitions) - 1
        self.upper_bound = (self.padding_y+self.iact_size_y) * self.buffer_cycles_for_x_iact * self.iact_x_line_repetitions

        # Cycles needed to produce all output rows
        self.output_cycles = math.ceil(self.calc_Y/self.strideY) * self.iact_x_line_repetitions/ self.different_kernels_per_calculation
        self.psum_output_words = int((self.output_cycles * self.filters * params.Clusters * params.NUM_GLB_PSUM) / math.ceil(params.DMA_BITWIDTH/32))
        self.psum_x_all_cluster = self.different_kernels_per_calculation * self.iact_x_add_up
        # === Phase 9: Finalize calculations ===
        self.calculate_transmission_cycles(params)
        self.set_bias_per_filter(params)
        self.calculate_needed_refreshes_mx(params)
        self.calculate_fpga_parameters(params)
        self.get_pagu_values(params)
        self.output_logger()

    def write_convdw_layer(self, layer, params):
        """Compute all configuration parameters for a Depthwise Convolution layer.

        Depthwise convolution applies a separate filter to each input channel independently,
        unlike standard convolution which combines all channels. This requires different
        PE allocation and data routing strategies.

        Args:
            layer: Keras DepthwiseConv2D layer object
            params: OpenEye hardware parameters

        Note:
            Sets data_mode = 1 to indicate depthwise mode.
            Depthwise layers typically have filters = kernel_size[0].
        """
        # Identify layer type
        self.layer_name = "DepthwiseConvolution"
                        
            
        self.strideX = layer.strides[0]
        self.strideY = layer.strides[1]
        self.data_mode = 1
        self.filters = layer.kernel_size[0]
        self.input_shape = layer.input.shape
        self.kernel_shape = layer.kernel.shape
        self.output_shape = layer.output.shape
        self.kernel_size = layer.kernel_size
        self.calculate_total_computations()

        self.needed_Iact_writes = 3
        self.kernel_per_pe_cluster = 1
        # Calculate the number of refreshes needed for the layer
        if((self.kernel_size[0] <= params.Iacts_per_PE) & (self.kernel_size[1] <= params.PEs_Y * params.Clusters_Y)):

            self.computing_mx = [[[[1 for _ in range(params.PEs_X)]
                                            for _ in range(params.PEs_Y)]
                                            for _ in range(params.Clusters_Y)]
                                            for _ in range(params.Clusters_X)]
            if(self.kernel_size[0] < params.PEs_Y):
                for x_cluster in range(params.Clusters_X):
                    for y_cluster in range(params.Clusters_Y):
                        for y_pe in range(params.PEs_Y):
                            for x_pe in range(params.PEs_X):
                                if((1 + y_pe) > self.kernel_size[1]):
                                    self.computing_mx[x_cluster][y_cluster][y_pe][x_pe] = 0

            if(((self.output_shape[1]) % (params.PEs_X * params.Clusters_X)) != 0):
                if((self.output_shape[1] < 8) | ((self.output_shape[1] > 12) & (self.output_shape[1] < 16))):
                    yc_step = math.ceil(self.output_shape[1]/(params.PEs_X*params.Clusters_X))
                    yc_start = yc_step - 1
                    yc_end = params.Clusters_Y
                    for y_cluster in range(yc_start,yc_end,yc_step):
                        for x_cluster in range(math.floor((self.output_shape[1]%(params.Clusters_X*params.PEs_X)) / params.PEs_X),params.Clusters_X):
                            for x_pe in range(self.output_shape[1] % params.PEs_X,params.PEs_X):
                                for y_pe in range(params.PEs_Y):
                                    self.computing_mx[x_cluster][y_cluster][y_pe][x_pe] = 0
                else:
                    assert False, "Kernel cant be caclulated"

            self.used_channels = 1

            self.diff_iact_layer = math.ceil(self.input_shape[3]/self.used_channels)
            self.used_iact_per_PE = self.kernel_size[0] * self.used_channels
            self.iact_transmissions_pe = self.diff_iact_layer
            logger.debug("used_iact_per_PE " + str(self.used_iact_per_PE))
            logger.debug("iact_transmissions_pe " + str(self.iact_transmissions_pe))
            self.used_wght_per_PE = 2*self.used_iact_per_PE
            self.used_psum_per_PE = self.filters
            self.wght_transmissions_pe = 1
            if (self.output_shape[1] <= 16):
                self.single_cluster_computation = 2
            if (self.output_shape[1] <= 8):
                self.single_cluster_computation = 1

            match self.single_cluster_computation:
                case 1:
                    self.psum_transmissions_pe = math.ceil(self.output_shape[1] * self.output_shape[2]/(params.PEs_X*params.Clusters*params.Psums_per_PE))
                    self.iact_transmissions_pe = math.ceil(self.iact_transmissions_pe/params.Clusters)
                case 2:
                    self.psum_transmissions_pe = math.ceil(self.output_shape[1] * self.output_shape[2]/(params.PEs_X*params.Clusters_Y*params.Psums_per_PE))
                    self.iact_transmissions_pe = math.ceil(self.iact_transmissions_pe/params.Clusters_Y)
                case _:
                    self.psum_transmissions_pe = math.ceil(self.output_shape[1] * self.output_shape[2]/(params.PEs_X*params.Clusters*params.Psums_per_PE))
            
            #Calculation of seperate PE-Cluster
            self.used_PEs_Y    = self.kernel_size[1]
            used_PEs_per_clm     = self.used_PEs_Y/params.PEs_Y
            self.used_Y_cluster = math.ceil(used_PEs_per_clm)

            self.used_Y_cluster = (math.ceil(self.used_PEs_Y/params.PEs_Y))
            if((self.output_shape[2] % params.PEs_X)== 0):
                self.used_X_cluster = 1
            
            self.iact_data_len = math.ceil(self.used_iact_per_PE/(math.ceil(params.DMA_BITWIDTH/2)/params.IACT_WOH_Bitwidth))

            self.psum_transmissions_glb = math.ceil(((math.ceil(self.output_shape[1]/params.NUM_GLB_PSUM) * \
                                    self.output_shape[2]) / \
                                    params.Clusters_X / 2 / params.Clusters_Y) \
                                    / self.psum_transmissions_pe / self.wght_transmissions_pe / params.Psum_Mem_Addr_Words)
            
            self.needed_psum_transmissions = self.psum_transmissions_pe * self.psum_transmissions_glb
            self.wght_transmissions_glb = 1
            self.needed_wght_transmissions = self.wght_transmissions_pe * self.wght_transmissions_glb


            match self.single_cluster_computation:
                case 1:
                    self.Used_refreshes = math.ceil(math.ceil(self.output_shape[1] * self.output_shape[2])/params.PEs_X)*math.ceil(self.output_shape[3] / params.Clusters)
                case 2:
                    self.Used_refreshes = math.ceil(math.ceil(self.output_shape[1] * self.output_shape[2])/(params.PEs_X * params.Clusters_X))*math.ceil(self.output_shape[3] / params.Clusters_Y)
                case _:
                    self.Used_refreshes = math.ceil(self.output_shape[1] * self.output_shape[2]* self.output_shape[3]/(params.PEs_X*params.Clusters))

            self.used_iact_addr_per_PE = self.used_channels + 1
            logger.debug("Refreshes: " + str(self.Used_refreshes))
            logger.debug("self.used_channels : " + str(self.used_channels))
            logger.debug("self.kernel_size[0] : " + str(self.kernel_size[0]))
            logger.debug("self.needed_Iact_writes : " + str(self.needed_Iact_writes))
            logger.debug("self.needed_psum_transmissions : " + str(self.needed_psum_transmissions))
            self.iact_transmissions_glb = \
                math.ceil((self.needed_Iact_writes * math.ceil(self.Used_refreshes/self.needed_psum_transmissions/self.iact_transmissions_pe))/ \
                    math.floor(params.Iact_Mem_Addr_Words/(math.ceil((self.used_channels*self.kernel_size[0])/2))))

            match self.single_cluster_computation:
                case 1:
                    self.iact_transmissions_glb = math.ceil(self.iact_transmissions_glb/params.Clusters)
                case 2:
                    self.iact_transmissions_glb = math.ceil(self.iact_transmissions_glb/params.Clusters_Y)
                case _:
                    self.iact_transmissions_glb = self.iact_transmissions_glb


            self.needed_iact_transmissions = self.iact_transmissions_pe * self.iact_transmissions_glb

            self.needed_total_transmissions = self.needed_psum_transmissions * \
                                                        self.needed_wght_transmissions * \
                                                        self.needed_iact_transmissions
            self.needed_refreshes_mx = [[1 for _ in range(3)]
                                    for _ in range(self.needed_total_transmissions)]
            for layer_repetition in range(self.needed_total_transmissions):
                self.needed_refreshes_mx[layer_repetition][2] = math.floor(((math.floor(layer_repetition/self.iact_transmissions_pe)+1)/ \
                    self.needed_total_transmissions) * self.Used_refreshes)
                self.needed_refreshes_mx[layer_repetition][1] = math.floor((math.floor(layer_repetition/self.iact_transmissions_pe)/ \
                    self.needed_total_transmissions) * self.Used_refreshes)
                self.needed_refreshes_mx[layer_repetition][0] = self.needed_refreshes_mx[layer_repetition][2] - self.needed_refreshes_mx[layer_repetition][1]
            if (params.SERIAL == 1):
                self.psum_delay = int(max([(math.ceil(self.filters) - 4) - (self.used_Y_cluster * params.PEs_Y * 2),0]))
            else :
                self.psum_delay = int(max([(math.ceil(self.needed_refreshes_mx[layer_repetition][0]/2) - 2) - (self.used_Y_cluster * params.PEs_Y * 2),0]))
            logger.debug("Cycles: " + str(self.needed_refreshes_mx))
            logger.debug("Needed transmissions: " + str(self.needed_iact_transmissions))
            logger.debug("Needed transmissions: " + str(self.needed_wght_transmissions))
            logger.debug("Needed transmissions: " + str(self.needed_psum_transmissions))
            logger.debug("Needed transmissions: " + str(self.needed_total_transmissions))
            logger.debug("Needed transmissions IACT PE : " + str(self.iact_transmissions_pe))
            logger.debug("Needed transmissions WGHT PE : " + str(self.wght_transmissions_pe))
            logger.debug("Needed transmissions PSUM PE : " + str(self.psum_transmissions_pe))
            logger.debug("Needed transmissions IACT    : " + str(self.needed_iact_transmissions))
            logger.debug("Needed transmissions WGHT    : " + str(self.needed_wght_transmissions))
            logger.debug("Needed transmissions PSUM    : " + str(self.needed_psum_transmissions))
            logger.debug("Needed transmissions TOTAL   : " + str(self.needed_total_transmissions))
        else:
            logger.error("Can't fit model, kernel size must be adjusted.")
        return
    
    def write_dense_layer(self, layer_parameters, layer, params, layer_number, max_layers):
        """Compute all configuration parameters for a Dense (Fully Connected) layer.

        Dense layers perform matrix multiplication between flattened input and weight matrix.
        This requires different PE utilization patterns compared to convolutional layers,
        typically using only a subset of PEs in specific positions.

        Args:
            layer_parameters (list): Previously computed parameters for other layers
            layer: Keras Dense layer object
            params: OpenEye hardware parameters
            layer_number (int): Index of this layer (0-indexed)
            max_layers (int): Total number of layers in network

        Note:
            Sets fully_connected = 1 flag.
            Dense layers typically use only PE[0][0] in each cluster.
        """
        self.layer_name = "Dense"
        try:
            self.iact_size_x = layer.input.shape[3]
        except:
            self.iact_size_x = layer.input.shape[1]
        try:
            self.filters = layer.output.shape[3]
        except:
            self.filters = layer.output.shape[1]
        for f in range(self.filters):
            self.quantize[f][0] = 1
            self.quantize[f][1] = 4
        self.fully_connected = 1
        # Global dataflow selection: with DATAFLOW="output_stationary" the
        # dense layer runs with gemm_mode=1. When activation banks are shared
        # between PE rows, the converter selects each row in turn; otherwise
        # the GEMM datapath binds row j to activation bank j.
        if getattr(params, "DATAFLOW", "row_stationary") == "output_stationary":
            self.gemm_mode = 1
        self.y_lines_per_calculation = 1
        self.kernel_size = [0]
        self.used_iact_addr_per_PE = 15
        self.channels = 1
        if (layer_number == max_layers - 1):
            self.send_values_out = 1
        else:
            self.send_values_out = 0
        for f in range(self.filters):
            self.quantize[f][0] = 1
            self.quantize[f][1] = 9
        if hasattr(layer, 'quantization_factor'):
            for f in range(self.filters):
                self.quantize[f][0] = layer.quantization_factor[f][0]
                self.quantize[f][1] = layer.quantization_factor[f][1]
        self.act_min = activation_min(layer)
        self.act_mode, self.act_negative, self.act_table, self.act_round = activation_config(layer)
        self.act_keep_table = bool(getattr(layer, "activation_keep_table", False))
        if (layer_number != 0): 
            self.skipIact = 1
        self.input_shape = layer.input.shape
        self.kernel_shape = layer.kernel.shape
        self.output_shape = layer.output.shape
            
        self.used_channels = params.NUM_GLB_IACT*math.ceil(self.iact_size_x/(params.Clusters_Y*params.NUM_GLB_IACT))
        # Calculate Iact Cycles
        self.needed_Iact_writes = math.ceil(params.PEs_Y/params.NUM_GLB_IACT)
        # 83a47b6 dropped the add_up_reg register and rewired the HDL's
        # psum_x_with_add_up port to iact_x_add_up. The conv path sets that, the
        # Dense path does not, so the port fell from psum_size_x + add_up to 0.
        # Restore the value the port carried before; both terms keep their
        # defaults here because write_dense_layer does not run
        # calculate_computing_matrix.
        self.iact_x_add_up = self.iact_size_x
        self.calculate_transmission_cycles(params)
        # Calculate the number of refreshes needed for the layer
        
        temp = math.ceil(self.iact_size_x/(params.Clusters_Y*params.PEs_Y))
        temp = min(temp, 12)
        temp = math.ceil(self.iact_size_x/(params.Clusters_Y*params.PEs_Y*temp))
        self.used_iact_per_PE = math.ceil(self.iact_size_x/(temp*params.Clusters_Y*params.PEs_Y))
        # The FC converter distributes activation pairs. Round each PE's K
        # slice to an even length; padded positions have zero activations and
        # weights, so they do not change the result.
        self.used_iact_per_PE = max(2, self.used_iact_per_PE + (self.used_iact_per_PE % 2))
        self.needed_psum_transmissions = math.ceil(self.filters/(16*params.Clusters_X))
        self.diff_iact_layer = math.ceil(self.iact_size_x/(params.NUM_GLB_WGHT*self.used_iact_per_PE*params.Clusters_Y))
        self.needed_wght_transmissions = self.diff_iact_layer * self.needed_psum_transmissions
        self.output_cycles = self.needed_psum_transmissions
        self.used_wght_per_PE = self.used_iact_per_PE * math.ceil(self.filters/params.Clusters_X/params.PARALLEL_MACS/self.needed_psum_transmissions)*params.PARALLEL_MACS
        self.used_psum_per_PE = math.ceil(self.used_wght_per_PE/self.used_iact_per_PE)
        self.fsm_psum_limit = self.used_psum_per_PE + 3
        self.x_pos_inc = params.Clusters_Y * self.used_iact_per_PE * params.NUM_GLB_WGHT
        #self.needed_wght_transmissions = self.needed_wght_transmissions * 1
        self.iact_read_limit_0 = self.needed_Iact_writes * math.ceil(self.used_iact_per_PE / 2)
        self.iact_read_inc_0 = 1
        self.iact_read_limit_1 = self.diff_iact_layer - 1
        self.iact_read_inc_2 = math.ceil(self.needed_Iact_writes*self.used_iact_per_PE/2)
        self.iact_write_limit_0 = 255
        self.iact_write_inc_0 = 1
        self.iact_write_limit_1 = 255
        self.iact_write_inc_1 = 256
        self.psum_pagu_loop_limit[0] = 255
        self.psum_pagu_loop_limit[1] = 0
        self.psum_pagu_loop_limit[2] = 0
        self.psum_pagu_loop_limit[3] = 0
        self.psum_pagu_loop_limit[4] = 0
        self.psum_pagu_addr_inc[0] = 1
        self.psum_pagu_addr_inc[1] = 0
        self.psum_pagu_addr_inc[2] = 0
        self.psum_pagu_addr_inc[3] = 0
        self.psum_pagu_addr_inc[4] = 0
        self.iact_words_per_compute = math.ceil(params.NUM_GLB_WGHT/params.NUM_GLB_IACT)*self.used_iact_per_PE + 1
        self.used_Y_cluster = params.Clusters_Y
        self.used_X_cluster = 1
        self.kernel_per_pe_cluster = 1
        self.needed_iact_buffer_words = math.ceil(self.used_iact_per_PE/2) - 1
        self.iact_converter_buffer_addr_max_cycles = self.needed_iact_buffer_words

        self.computing_mx = [[[[1 for _ in range(params.PEs_X)]
                                        for _ in range(params.PEs_Y)]
                                        for _ in range(params.Clusters_Y)]
                                        for _ in range(params.Clusters_X)]
        
        for x_cluster in range(params.Clusters_X):
            for y_cluster in range(params.Clusters_Y):
                for y_pe in range(params.PEs_Y):
                    for x_pe in range(params.PEs_X):
                        if(x_pe != 0):
                            self.computing_mx[x_cluster][y_cluster][y_pe][x_pe] = 0
        
        self.psum_transmissions_pe = 1

        self.iact_transmissions_pe = math.ceil(1/(self.used_iact_per_PE * params.PEs_Y))
        self.iact_transmissions_glb = 1

        self.wght_transmissions_pe = 1
        self.wght_transmissions_glb = 1
        #self.needed_wght_transmissions = self.wght_transmissions_pe * self.wght_transmissions_glb
        self.needed_iact_transmissions = self.iact_transmissions_pe * self.iact_transmissions_glb
        self.Used_refreshes = self.iact_transmissions_pe * self.wght_transmissions_pe * self.psum_transmissions_pe
        self.needed_cycles = self.Used_refreshes
        self.iact_data_len = math.ceil(self.used_iact_per_PE/(math.ceil(params.DMA_BITWIDTH/2)/params.IACT_WOH_Bitwidth))
        self.psum_delay = int(max([((self.used_wght_per_PE/2/self.used_iact_per_PE) - 2) - (self.used_Y_cluster * params.PEs_Y * 2),0]))
        self.used_wght_addr_per_PE = (self.used_iact_per_PE) + 2
        if (self.used_wght_addr_per_PE >= 16):
            self.used_wght_addr_per_PE = 16

        self.needed_total_transmissions = 1
        self.needed_refreshes_mx = [[1 for _ in range(3)] for _ in range(self.needed_total_transmissions)]
        for layer_repetition in range(self.needed_total_transmissions):
            self.needed_refreshes_mx[layer_repetition][2] = self.diff_iact_layer * self.needed_psum_transmissions
            self.needed_refreshes_mx[layer_repetition][1] = 0
            self.needed_refreshes_mx[layer_repetition][0] = self.needed_refreshes_mx[layer_repetition][2] - self.needed_refreshes_mx[layer_repetition][1]
        self.psum_storage_cycles = self.diff_iact_layer
        if (params.Clusters_Y == 1):
            self.psum_delay = 5
        self.limit_increase = math.floor((params.NUM_GLB_WGHT*self.used_iact_per_PE)/8)
        #self.limit_increase = math.floor((params.NUM_GLB_WGHT*self.used_iact_per_PE)%8)
        self.initial_upper_limit = self.limit_increase + 9
        self.iteration_for_kernels = math.ceil(self.diff_iact_layer_next_layer / self.different_kernels_per_calculation)
        self.buffer_cycles_for_x_iact = params.Clusters_Y
        self.iact_converter_max_cycles = 1
        # Pad complete K tiles across all cluster rows. Each converter accepts
        # its own row's pairs, distributing them round-robin across PE banks.
        self.iact_size_c = (self.used_iact_per_PE * params.PEs_Y * params.Clusters_Y
                            * self.diff_iact_layer)
        self.iact_buffer_words_per_write = self.diff_iact_layer * math.ceil(self.used_iact_per_PE/2) * params.NUM_GLB_WGHT
        # CONVERT_IACT emits pairs from fsm_cycle=2 through this inclusive limit.
        self.iact_glb_writing_cycles = self.iact_size_c // 2 + 1

        # Must equal len(DenseWghtStreamMapper.get_wght_stream()). That
        # stream is built per-PE by create_pe_data_wght_stream, which packs
        # ceil(used_wght_per_PE/2) transmission words per PE (it breaks out
        # of its packing loop once line_counter reaches that count - the
        # Wghts_per_PE constant it otherwise iterates up to is unrelated to
        # any single layer's actual weight count), and
        # create_complete_wght_stream then time-multiplexes every
        # (cl_y, router) pair - i.e. Clusters_Y * NUM_GLB_WGHT copies - into
        # the flat stream for SERIAL mode. The previous formula used
        # used_iact_per_PE in place of used_wght_per_PE/2 and folded in
        # Clusters_Y in a way that didn't match this construction, so it
        # silently mis-sized the stream and left GET_WGHT reading stale/X
        # data for the back portion of the weight load.
        self.trans_cycles_wght = self.needed_wght_transmissions * params.Clusters_Y * params.NUM_GLB_WGHT * math.ceil(self.used_wght_per_PE / params.PARALLEL_MACS) * 3
        # Must equal len(DensePsumStreamMapper.get_psum_stream()): the test
        # harness sends each DMA section on a fixed schedule with no flow
        # control, so GET_BIAS (psum_pipeline.v) must consume exactly this
        # many cycles or it desyncs with the quantize/offset sections that
        # follow. psum_pipeline.v's fully_connected_layer branch advances the
        # bias buffer address every cycle (one bias word per cycle), so this
        # is simply the stream length, not scaled by
        # PSUM_CYCLES_ONE_WORD_ALL_CELLS like Conv's packed-word scheme. The
        # stream carries one bias word per filter per cluster column.
        self.trans_cycles_psum = self.used_psum_per_PE * params.Clusters_X
        self.lower_bound = (self.padding_y * self.buffer_cycles_for_x_iact * self.iact_x_line_repetitions) - 1
        self.upper_bound = (self.padding_y+self.iact_size_y) * self.buffer_cycles_for_x_iact * self.iact_x_line_repetitions
        self.overhang_discrepancy = (self.used_channels*params.NUM_GLB_WGHT)%(params.WORDS_PER_CYCLE*4)
        # PSUM_SEND_RESULTS in FC mode emits one DMA word per cluster column per
        # psum-buffer address, and each word carries a single psum (only GLB 0
        # of cluster row 0 holds a result; the rest of the word is zero). So
        # the count is addresses (used_psum_per_PE) times cluster columns. The
        # old Clusters*NUM_GLB_PSUM factor asked for 4x too many words (the
        # surplus read back as X), and dividing by PARALLEL_MACS asked for
        # half, dropping cluster column 1 and the upper buffer addresses.
        self.psum_output_words = int(self.output_cycles * self.used_psum_per_PE
                                     * params.Clusters_X * self.needed_wght_cycles)
        self.iact_x_pos_inc = math.ceil(params.NUM_GLB_WGHT*self.used_iact_per_PE/2) * params.Clusters_Y
        if self.send_values_out == 0:
            self.configure_fc_writeback(params)
        logger.debug("Needed transmissions: " + str(self.needed_wght_transmissions))
        logger.debug("Needed transmissions: " + str(self.needed_psum_transmissions))
        logger.debug("Needed transmissions: " + str(self.needed_total_transmissions))
            
        logger.debug("Needed transmissions IACT PE : " + str(self.iact_transmissions_pe))
        logger.debug("Needed transmissions WGHT PE : " + str(self.wght_transmissions_pe))
        logger.debug("Needed transmissions PSUM PE : " + str(self.psum_transmissions_pe))
        logger.debug("Needed transmissions IACT    : " + str(self.needed_iact_transmissions))
        logger.debug("Needed transmissions WGHT    : " + str(self.needed_wght_transmissions))
        logger.debug("Needed transmissions PSUM    : " + str(self.needed_psum_transmissions))
        logger.debug("Needed transmissions TOTAL   : " + str(self.needed_total_transmissions))
        return

    def configure_fc_writeback(self, params):
        """Write-back registers of a Dense layer that keeps its output on chip (bug #26).

        The result of filter f = r*CX*P + c*P + a sits in GLB 0 of cluster
        column c (cluster row 0) at psum buffer address r*P + a (P =
        used_psum_per_PE, CX = cluster columns, r = psum transmission), the
        layout DensePsumStreamMapper writes the bias in. SEND_PSUM_TO_IACT reads
        one cluster per cycle (lane 0 = its GLB 0), so the read loops walk the
        filters in order: P addresses per column, CX columns, the next
        transmission P addresses further on. RECEIVE_PSUMS_TO_IACT keeps lane 0
        of every group (iact_size_x = 1 in dense_mapper), which writes the
        outputs as the flat input of the next Dense layer.

        The main FSM captures from cycle 7 of the state on and keeps group j
        (values W*j .. W*j+W-1, W = WRITEBACK_WORDS) at cycle 8 + W*(j+1), so
        a buffer row of 8*IACT_RAM_CELLS values is complete at cycle
        8 + 8*IACT_RAM_CELLS*m. Ending SEND_PSUM_TO_IACT one cycle after
        the last group of a full buffer row leaves the storage counter at 0, so
        the flush in PSUM_IDLE stops at once instead of shifting copies of the
        last group into the row. The reads past the last filter wrap to filter
        0, so no unwritten address is read; those values land behind the N
        outputs, where the next layer's weights are zero.
        See doc/experiments/2026-10-24_bug26_dense_writeback.md.
        """
        p = self.used_psum_per_PE
        cx = params.Clusters_X
        reps = self.needed_psum_transmissions
        row = 8 * params.IACT_RAM_CELLS
        self.fsm_psum_limit = 8 + row * math.ceil(reps * cx * p / row)
        self.psum_pagu_loop_limit[:5] = [p - 1, cx - 1, reps - 1, 255, 0]
        self.psum_pagu_addr_inc[:5] = [1, 0, p, 0, 0]
        self.psum_pagu_cs_limit[:3] = [p - 1, cx - 1, 0]
        self.psum_pagu_cs_inc[:3] = [0, 1, 0]

    def write_gemm_layer(self, layer_parameters, layer, params, layer_number, max_layers):
        """Compute configuration parameters for a GEMM layer (output-stationary).

        A GEMM layer computes C = A x B (+ bias). The mapping reuses the dense
        layer machinery: the inner dimension K is split across cluster rows,
        PE rows and the per-PE iact SPad, while each PE keeps its output tile
        stationary in the local psum SPad. In contrast to the dense path the
        gemm_mode flag is always set, which makes the PE clusters bind iact
        GLB bank j to PE row j in hardware (see PE_cluster.gemm_mode_i).

        Args:
            layer_parameters (list): Previously computed parameters for other layers
            layer: Layer object with input/kernel/output shapes (dense-compatible)
            params: OpenEye hardware parameters
            layer_number (int): Index of this layer (0-indexed)
            max_layers (int): Total number of layers in network

        Note:
            Sets fully_connected = 1 (shared FPGA datapath) and gemm_mode = 1
            (output-stationary routing).
        """
        self.write_dense_layer(layer_parameters, layer, params, layer_number, max_layers)
        self.layer_name = "Gemm"
        self.gemm_mode = 1
        return

    def write_pooling_layer(self, layer_parameters, layer, params, layer_number, max_layers):
        """Compute all configuration parameters for a Max Pooling layer.

        Pooling layers reduce spatial dimensions by taking the maximum value in each
        pooling window. Unlike other layers, pooling doesn't require weight loading
        and has simpler PE requirements.

        Args:
            layer_parameters (list): Previously computed parameters for other layers
            layer: Keras MaxPooling2D layer object
            params: OpenEye hardware parameters
            layer_number (int): Index of this layer (0-indexed)
            max_layers (int): Total number of layers in network

        Note:
            Sets max_pooling = 1 flag.
            Sets skipIact, skipWght, skipPsum = 1 (no weight/bias operations).
            Always sends output values to DRAM (send_values_out = 1).
        """
        self.layer_name = "Pooling"
        if ("max" in layer.name):
            self.pooling_mode = 0
        else:
            self.pooling_mode = 1
        self.input_shape = layer.input.shape
        self.output_shape = layer.output.shape
        self.skipIact = 1
        self.skipWght = 1
        self.skipPsum = 1
        self.channels = self.input_shape[3]
        self.max_pooling = 1
        self.send_values_out = 1
        self.strideX = layer.strides[0]
        self.strideY = layer.strides[1]
        # The window and padding of the model (the RTL pools 2 x 2 windows with stride 2): check_pooling_geometry
        window = getattr(layer, "pool_size", None) or getattr(layer, "kernel_size", None)
        self.pool_size = tuple(window) if window is not None else None
        self.model_padding = model_padding(layer)
        self.iact_size_x = self.input_shape[1]
        self.iact_size_y = self.input_shape[2]
        self.computing_mx = [[[[1 for _ in range(params.PEs_X)]
                                        for _ in range(params.PEs_Y)]
                                        for _ in range(params.Clusters_Y)]
                                        for _ in range(params.Clusters_X)]
        self.diff_iact_layer = self.input_shape[3]
        if ((layer_parameters[max_layers - layer_number - 2].layer_name == "Dense") & (self.pooling_mode == 0)):
            self.used_channels = 1
        else:
            self.used_channels = 4
        self.diff_iact_layer_next_layer = layer_parameters[max_layers - layer_number - 2].used_channels
        if (self.pooling_mode == 0):
            self.iact_converter_buffer_addr_max_cycles = math.ceil((((self.iact_size_y*self.diff_iact_layer))/(self.strideY*4)))
        else:
            self.iact_converter_buffer_addr_max_cycles = math.ceil(self.diff_iact_layer/4)

        return

    def print_layer_parameters(self, debug_file):
        """Print summary of computed layer parameters for debugging/analysis.

        Outputs key parameter values including PE allocation, memory usage per PE,
        and execution cycle counts. Useful for analyzing layer mapping and
        identifying performance bottlenecks.

        Args:
            debug_file: Debug file handle (currently unused, output goes to logger)

        Note:
            Uses logger.info() for output, so appears at INFO log level.
        """
        logger.info("params.PEs X: " + str(self.used_PEs_X) + "\n")
        logger.info("params.PEs Y: " + str(self.used_PEs_Y) + "\n")
        logger.info("Iact PE: " + str(self.used_iact_per_PE) + "\n")
        logger.info("Wght PE: " + str(self.used_wght_per_PE) + "\n")
        logger.info("Psum PE: " + str(self.used_psum_per_PE) + "\n")
        logger.info("Needed Cycles: " + str(self.Used_refreshes) + "\n")
        logger.info("Factor: " + str(self.current_highest_number) + "\n")
        logger.info("Real Factor: " + str(self.realfactor) + "\n")
        logger.info("End of Layer")
