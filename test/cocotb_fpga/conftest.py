# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Route every cocotb runner of this directory through sim_backend (OPENEYE_SIM, OPENEYE_PE), not only those that
import test_conv_const (test_gemm_layer, test_nets, test_single_layers, ... call cocotb_test.simulator.run directly).
With neither variable set, sim_backend passes every call on unchanged."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sim_backend  # noqa: E402

sim_backend.install()
