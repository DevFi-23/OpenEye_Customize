#!/usr/bin/env python3
"""DMA Register Map Generator for OpenEye Neural Network Accelerator.

This module generates the DMA register map infrastructure from a YAML specification.
It produces three critical files that enable efficient parameter transfer to hardware:

1. **regmap_params.vh** - Verilog parameter definitions for bit positions
2. **regmap_pack.py** - Python pack/unpack functions for software
3. **dma_storage.v** - Pipelined Verilog module that receives and unpacks DMA transmissions

Optimized for ultra-low LUT footprint using a hardware shift-pipeline architecture.
"""
import yaml
from pathlib import Path
import sys
import os
import math
import json

import open_eye.open_eye_parameters as oep
import logging

logger = logging.getLogger("cocotb")

# Context for evaluating expressions in YAML (e.g., "ceil(log2(CLUSTER_ROWS))")
context = {
    "dma_bitwidth": 64,           # DMA bus width in bits
    "iact_buffer_size": 4096,     # Input activation buffer size
    "num_pes": 14,                # Number of processing elements

    # Math functions for width calculations
    "ceil": math.ceil,
    "log2": math.log2,
    "int": int,
    "max": max
}


def eval_width(width, ctx):
    """Evaluate register width, supporting both literal integers and expressions."""
    if isinstance(width, int):
        return max(width, 1)
    elif isinstance(width, str):
        return max(int(eval(width, {"__builtins__": {}}, ctx)), 1)
    else:
        raise TypeError("Invalid width type")


def layout_registers(regmap_yaml_path):
    """Evaluate the register widths of regmap.yaml and pack them into DMA words.

    Returns (transmissions, dma_bitwidth), where transmissions is a list of
    DMA words, each a list of {name, width, trans, pos} entries. This is the
    single definition of the status-word layout: the regmap files written
    below and the TRANSMISSIONS count in parameters_FPGA.vh
    (vh_file_creator) must both come from it, because widths scale with the
    array configuration and so does the number of words.
    """
    YAML_FILE = os.path.join(regmap_yaml_path, "regmap.yaml")

    # Load YAML
    with open(YAML_FILE, "r") as f:
        config = yaml.safe_load(f)

    try:
        DMA_BITWIDTH = int(os.getenv("DMA_BITWIDTH"))
    except:
        DMA_BITWIDTH = 64 
    dma_bitwidth = DMA_BITWIDTH
    registers = config["registers"]
    # Width expressions in regmap.yaml refer to OpenEye configuration
    # parameters. Seed them from the parameter object (which already applies the
    # env overrides and the defaults) so a register does not break every caller
    # that happens not to export that one variable, then let the raw environment
    # win as before.
    openeye_parameter = oep.get_oep(serial=False)
    oep_ctx = {
        name: value
        for name, value in vars(openeye_parameter).items()
        if isinstance(value, int) and not isinstance(value, bool)
    }
    # Two cluster dimensions carry a different name in the Verilog parameter
    # file than on the parameter object (see vh_file_creator.create_vh_file).
    oep_ctx["CLUSTER_ROWS"] = openeye_parameter.Clusters_Y
    oep_ctx["CLUSTER_COLUMNS"] = openeye_parameter.Clusters_X
    env_ctx = dict(os.environ)
    comb_ctx = context | oep_ctx | env_ctx
    for reg in registers:
        reg["width"] = eval_width(reg["width"], comb_ctx)

    transmissions = []      
    current_trans = []      
    bitpos = 0              
    trans_id = 0            

    for reg in registers:
        width = int(reg["width"])

        if bitpos + width > dma_bitwidth:
            transmissions.append(current_trans)
            current_trans = []
            bitpos = 0
            trans_id += 1

        reg_entry = {
            "name": reg["name"],      
            "width": width,           
            "trans": trans_id,        
            "pos": bitpos             
        }
        current_trans.append(reg_entry)
        bitpos += width  

    if current_trans:
        transmissions.append(current_trans)

    num_transmissions = len(transmissions)

    return transmissions, dma_bitwidth


def regmap_transmissions(regmap_yaml_path):
    """Number of DMA status words regmap.yaml packs into for this configuration."""
    transmissions, _ = layout_registers(regmap_yaml_path)
    return len(transmissions)


def _default_regmap_dir():
    """Authoritative regmap.yaml location (test/cocotb_fpga); REGMAP_DIR overrides."""
    return os.environ.get("REGMAP_DIR", os.path.join(
        os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir, "test", "cocotb_fpga"))


def pack_registers(values, regmap_yaml_path=None):
    """Pack register values into DMA status words for the current configuration.

    Same result as the generated regmap_pack.pack_registers, but the layout is
    computed here from regmap.yaml and this process's configuration instead of
    being read from src/open_eye/regmap_pack.py. That file is shared by every
    runner and rewritten with each test's configuration, so tests running in
    parallel packed their status words with another test's layout (register
    widths scale with CLUSTER_ROWS etc.) and the DUT decoded shifted fields.
    """
    transmissions, _ = layout_registers(regmap_yaml_path or _default_regmap_dir())
    known = {reg["name"] for regs in transmissions for reg in regs}
    # A caller key that matches no register is silently dropped while the
    # register it was meant for stays 0, so a single misspelling in a mapper
    # sends a wrong configuration to the DUT with no visible error. Raise
    # instead: the register names are a fixed contract with regmap.yaml.
    unknown = sorted(set(values) - known)
    if unknown:
        raise KeyError(
            "pack_registers: %d key(s) match no register in regmap.yaml: %s. "
            "Check the spelling against the register list." % (len(unknown), ", ".join(unknown)))
    check_register_overflow(values, transmissions)
    words = [0] * len(transmissions)
    for regs in transmissions:
        for reg in regs:
            val = values.get(reg["name"], 0)
            mask = (1 << reg["width"]) - 1
            words[reg["trans"]] |= (val & mask) << reg["pos"]
    return words


# Fields whose value may exceed the field width, because the RTL never uses the bits that are cut off or the cut value
# has the same effect (doc/experiments/2026-12-06_vgg16_blockers.md section 2 and doc/experiments/2026-12-06_v1_widths.md
# section 2.2: they overflow on models that run bit-exact, and the RTL was read for each). A field maps to the test
# its value must pass, given (value, field width, all register values of the layer); every other field must fit.
def _harmless_iact_channels_per_pe_next_layer(value, width, values):
    # psum_pipeline / OpenEye_FPGA only compare it with 4 (pooling before Dense: 1,568 at MNIST); a value that wraps
    # to 4 would take the 4-channel branch, so that one stays an error
    return (value & ((1 << width) - 1) == 4) == (value == 4)


def _cluster_count():
    params = oep.get_oep(serial=False)
    return (int(os.environ.get("CLUSTER_ROWS", params.Clusters_Y)) *
            int(os.environ.get("CLUSTER_COLUMNS", params.Clusters_X)))


def _harmless_cluster_per_conv_cycle(value, width, values):
    # OpenEye_FPGA.v rotates the CLUSTERS-bit mask conv_array_reg by it (x << k | x >> (CLUSTERS - k), a rotation for
    # 0 <= k <= CLUSTERS): the cut value must rotate by the same amount. CLUSTER_ROWS 1 x CLUSTER_COLUMNS 2 (Table 3):
    # 4 in 2 bits is 0, both rotate 2 clusters by 0
    clusters = _cluster_count()
    cut = value & ((1 << width) - 1)
    return cut <= clusters and cut % clusters == value % clusters


def _harmless_dense_size(value, width, values):
    # a fully connected layer (never a pooling one); in Conv / Pooling layers the field is the channel count or the
    # output width and a cut value is an error
    return bool(values.get("fully_connected_layer")) and not values.get("max_pooling")


def _harmless_psum_select_limit(level):
    # Write-back cluster select of psum_pipeline (SEND_PSUM_TO_IACT, 4-level counter cascade, psum_pipeline.v:971):
    # at a step of level k the selects take select_k + psum_pagu_cs_inc_k, at the limit of level 3 they return to 0.
    # With the increments of level k and of the levels above at 0, select_k.. select_3 stay 0, so a step and a wrap of
    # these levels both give 0 and the limits of levels k..3 have no effect (MNIST and Table 3: limit_2 55..111 with
    # inc_2 = inc_3 = 0; Table 3 CR 8: limit_3 27 with inc_3 = 0). With one cluster the cascade is not used at all
    # (CLUSTERS == 1 branch). Otherwise the limit is an error.
    def harmless(value, width, values):
        return _cluster_count() == 1 or all(values.get(f"psum_pagu_cs_inc_{k}", 0) == 0 for k in range(level, 4))
    return harmless


HARMLESS_OVERFLOW = {
    # address step of the iact buffer writer: the sum is taken modulo 2^IACT_BUFFER_ADDR_WIDTH, the address width
    "iact_write_inc_1": lambda value, width, values: True,
    # port needed_x_cls_i of OpenEye_Parallel is not used
    "needed_x_cls_reg": lambda value, width, values: True,
    # 2^k - 1 enables k clusters; OpenEye_FPGA keeps reg [CLUSTERS-1:0], so a wider mask is "every cluster"
    "start_param_array": lambda value, width, values: value & (value + 1) == 0,
    "cluster_per_conv_cycle": _harmless_cluster_per_conv_cycle,
    "psum_pagu_cs_limit_0": _harmless_psum_select_limit(0),
    "psum_pagu_cs_limit_1": _harmless_psum_select_limit(1),
    "psum_pagu_cs_limit_2": _harmless_psum_select_limit(2),
    "psum_pagu_cs_limit_3": _harmless_psum_select_limit(3),
    "iact_channels_per_pe_next_layer": _harmless_iact_channels_per_pe_next_layer,
    # Dense with K >= 4096 (test_dense_input, bit-exact since #50): iact_size_c is read only by the channel wrap of the
    # convolution branch of the iact converter set-up (OpenEye_FPGA.v:1036, else branch of fully_connected_layer) and
    # by fc_storage_valid_q, which feeds the unused port fc_storage_valid_i of iact_stream_constructor
    "iact_size_c": _harmless_dense_size,
    # psum_size_x: RECEIVE_PSUMS_TO_IACT takes iact_size_x for a fully connected layer (OpenEye_FPGA.v:2384), the
    # MAXPOOLING states and the pooling ring buffer limit only run for pooling, psum_pipeline.v:833 sets
    # sending_cluster_rows, which nothing reads
    "psum_size_x": _harmless_dense_size,
    # outputs of dma_storage that no RTL reads
    "wght_cycles_reg": lambda value, width, values: True,
    "iact_needed_cycles": lambda value, width, values: True,
}


def overflowing_fields(values, transmissions):
    """Every register value that does not fit its field: (name, value, width, harmless) with harmless True when
    HARMLESS_OVERFLOW lets it through. Negative values are not overflows (packed as two's complement of the field)."""
    over = []
    for regs in transmissions:
        for reg in regs:
            value = values.get(reg["name"], 0)
            if not isinstance(value, int) or value < (1 << reg["width"]):
                continue
            harmless = HARMLESS_OVERFLOW.get(reg["name"])
            over.append((reg["name"], value, reg["width"],
                         harmless is not None and bool(harmless(value, reg["width"], values))))
    return over


def check_register_overflow(values, transmissions):
    """Raise when a register value does not fit its field: the packing below keeps only the low bits, so the RTL
    would get a truncated value and the layer would be wrong without any message (2026-12-06: the 8-bit
    iact_channel_max_cycles at pooling with 256 channels, doc/experiments/2026-12-06_vgg16_blockers.md).
    Fields of HARMLESS_OVERFLOW are let through when their test passes. Negative values are packed as before (two's
    complement of the field)."""
    errors = []
    for name, value, width, harmless in overflowing_fields(values, transmissions):
        if harmless:
            logger.debug("status field %s = %d exceeds %d bit (known harmless, sent truncated)", name, value, width)
        else:
            errors.append(f"{name} = {value} > {(1 << width) - 1} ({width} bit)")
    if errors:
        raise NotImplementedError(
            "status field overflow, the RTL would get a truncated value: " + "; ".join(errors) +
            ". Build with a wider field (CHANNEL_CYCLE_WIDTH, IACT_BUFFER_ADDR_WIDTH, BUFFER_WIDTH_WGHT ...) or split the "
            "layer")


def unpack_registers(words, regmap_yaml_path=None):
    """Inverse of pack_registers for the current configuration."""
    transmissions, _ = layout_registers(regmap_yaml_path or _default_regmap_dir())
    values = {}
    for regs in transmissions:
        for reg in regs:
            mask = (1 << reg["width"]) - 1
            values[reg["name"]] = (words[reg["trans"]] >> reg["pos"]) & mask
    return values


def create_regmap_params_vh_file(regmap_yaml_path, output_vh_path=None, output_v_path=None, output_py_path=None):
    """Generate DMA register map files from YAML specification."""

    if output_vh_path is None:
        output_vh_path = os.path.join(os.path.dirname(regmap_yaml_path), "include")
    Path(output_vh_path).mkdir(parents=True, exist_ok=True)
    if output_v_path is None:
        output_v_path = os.path.join(os.path.dirname(regmap_yaml_path))
    Path(output_v_path).mkdir(parents=True, exist_ok=True)
    if output_py_path is None:
        output_py_path = Path(__file__).resolve().parent
    Path(output_py_path).mkdir(parents=True, exist_ok=True)

    YAML_FILE = os.path.join(regmap_yaml_path, "regmap.yaml")
    VERILOG_PARAMS_OUT = os.path.join(output_vh_path, "regmap_params.vh")
    PYTHON_OUT = os.path.join(output_py_path, "regmap_pack.py")
    DMA_STORAGE_OUT = os.path.join(output_v_path, "dma_storage.v")

    transmissions, dma_bitwidth = layout_registers(regmap_yaml_path)
    num_transmissions = len(transmissions)

    config_data = {
        "TRANSMISSIONS": num_transmissions
    }

    with open("shared_config.json", "w") as f:
        json.dump(config_data, f)
    # 1) Write Verilog parameter file (regmap_params.vh)
    with open(VERILOG_PARAMS_OUT, "w+") as vf:
        vf.write("`ifndef REGMAP_PARAMS_VH\n`define REGMAP_PARAMS_VH\n\n")
        vf.write("// Auto-generated from {}\n\n".format(YAML_FILE))
        vf.write(f"parameter DMA_BITWIDTH = {dma_bitwidth};\n")
        vf.write(f"parameter TRANSMISSIONS = {num_transmissions};\n\n")

        for tid, regs in enumerate(transmissions):
            vf.write(f"// Transmission {tid} Offsets\n")
            for i, reg in enumerate(regs):
                pname = f"PARAMETER_POS_{tid}_{i}"
                if i == 0:
                    vf.write(f"parameter {pname} = 0;\n")
                else:
                    prev_name = f"PARAMETER_POS_{tid}_{i-1}"
                    prev_width = regs[i-1]['width']
                    vf.write(f"parameter {pname} = {prev_name} + {prev_width};\n")
            vf.write("\n")
        vf.write("`endif // REGMAP_PARAMS_VH\n")

    print(f"[OK] Verilog parameters written to {VERILOG_PARAMS_OUT}.")

    # 2) Write Python pack/unpack module (regmap_pack.py)
    with open(PYTHON_OUT, "w+") as pf:
        pf.write("# Auto-generated from {}\n".format(YAML_FILE))
        pf.write(f"DMA_BITWIDTH = {dma_bitwidth}\n")
        pf.write(f"TRANSMISSIONS = {num_transmissions}\n\n")
        pf.write("REGISTERS = [\n")
        for regs in transmissions:
            for reg in regs:
                pf.write(f"    {{'name': '{reg['name']}', 'width': {reg['width']}, 'trans': {reg['trans']}, 'pos': {reg['pos']}}},\n")
        pf.write("]\n\n")

        pf.write("def pack_registers(values):\n")
        pf.write("    words = [0] * TRANSMISSIONS\n")
        pf.write("    for reg in REGISTERS:\n")
        pf.write("        val = values.get(reg['name'], 0)\n")
        pf.write("        mask = (1 << reg['width']) - 1\n")
        pf.write("        words[reg['trans']] |= (val & mask) << reg['pos']\n")
        pf.write("    return words\n\n")

        pf.write("def unpack_registers(words):\n")
        pf.write("    values = {}\n")
        pf.write("    for reg in REGISTERS:\n")
        pf.write("        mask = (1 << reg['width']) - 1\n")
        pf.write("        values[reg['name']] = (words[reg['trans']] >> reg['pos']) & mask\n")
        pf.write("    return values\n")

    print(f"[OK] Python pack/unpack written to {PYTHON_OUT}.")

    # 3) Write ULTRA-LOW-LUT dma_storage.v module (Pipelined Shift Structure)
    with open(DMA_STORAGE_OUT, "w+") as dv:

        dv.write("// Auto-generated from {}\n//\n".format(YAML_FILE))
        dv.write("// DMA Storage Module - Pipelined Shift Register Architecture\n//\n")
        dv.write("// Optimized for minimum LUT footprint. Eliminates the address decoder completely.\n")
        dv.write("// Data is shifted sequentially into a configuration pipe register chain.\n\n")
        dv.write("\n`timescale 1ns / 1ps\n")
        dv.write("`include \"regmap_params.vh\"\n\n")

        # Module header
        dv.write("module dma_storage (\n")
        dv.write("    input  wire                  clk_i,\n")
        dv.write("    input  wire                  rst_ni,           // Active-low reset\n")
        dv.write("    input  wire                  write_en,         // Write enable from DMA\n")
        dv.write(f"    input  wire [DMA_BITWIDTH-1:0] dma_data_i,  // Packed 64-bit data\n")

        # Output ports changed to WIRE!
        for regs in transmissions:
            for reg in regs:
                dv.write(f"    output wire [{reg['width']-1}:0] {reg['name']},\n")
        dv.seek(dv.tell()-2)  # Last comma removal
        dv.write("\n);\n\n")

        # Internal Pipeline Register Chain
        dv.write("  // Flat pipeline chain register to capture all transmissions\n")
        dv.write("  reg [(DMA_BITWIDTH * TRANSMISSIONS)-1:0] pipe_chain_reg;\n\n")

        # Pipelined Shift Block
        dv.write("  // Sequential Shift Register Logic\n")
        dv.write("  always @(posedge clk_i, negedge rst_ni) begin\n")
        dv.write("      if (!rst_ni) begin\n")
        dv.write("          pipe_chain_reg <= {(DMA_BITWIDTH * TRANSMISSIONS){1'b0}};\n")
        dv.write("      end else if (write_en) begin\n")
        dv.write("          // Shift old data left, shift new data into the LSB stage\n")
        dv.write("          pipe_chain_reg <= {pipe_chain_reg[(DMA_BITWIDTH * (TRANSMISSIONS-1))-1:0], dma_data_i};\n")
        dv.write("      end\n")
        dv.write("  end\n\n")

        # Continuous Assignments for Zero-LUT Bit Slicing
        dv.write("  // Continuous Assignments: Fixed wire routing from respective pipeline stages\n")
        dv.write("  // Since Transmission 0 enters first, it gets shifted up to the highest stage.\n")
        for tid, regs in enumerate(transmissions):
            dv.write(f"\n  // --- Extraction for Transmission {tid} ---\n")
            for i, reg in enumerate(regs):
                pname = f"PARAMETER_POS_{tid}_{i}"
                # Calculation of the exact bit offset within the global shift register array
                dv.write(f"  assign {reg['name']} = pipe_chain_reg[((TRANSMISSIONS - 1 - {tid}) * DMA_BITWIDTH) + {pname} + {reg['width']-1} : ((TRANSMISSIONS - 1 - {tid}) * DMA_BITWIDTH) + {pname}];\n")

        dv.write("\nendmodule\n")

    print(f"[OK] Pipelined dma_storage module written to {DMA_STORAGE_OUT}.")


if __name__ == "__main__":
    try:
        path = sys.argv[1]
    except:
        path = os.getcwd()

    try:
        output_pathvh = sys.argv[2]
    except:
        output_pathvh = path

    try:
        output_pathv = sys.argv[3]
    except:
        output_pathv = path

    try:
        output_pathpy = sys.argv[4]
    except:
        output_pathpy = None
    create_regmap_params_vh_file(path, output_pathvh, output_pathv, output_pathpy)