# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""cocotb testbench of ring_buffer_pipelined, the running-max store of 2 x 2 max pooling (bug #27, 2026-12-07).

The pooling FSM of OpenEye_FPGA uses the ring as a delay loop: with a push every cycle, the word on data_o is the word
pushed N - 1 cycles earlier, N = limit_i + 1 = the pooled row length, so the FSM folds the value of the same pixel of
the row before into each new push. The sequence follows the FSM: GET_QUANTIZE pushes the start value -128 (here 32
times, every entry of the 5-bit ring; in the system runs at least 31 pushes before the first pooled row) and resets the
pointers, MAXPOOLING_READ waits a few cycles (no push, data_o must show -128), then pushes every
cycle through READ / SEND / WAIT. Checked: data_o in the wait, and data_o(c) = data_i(c - limit_i) in the push stream
(-128 before the stream). Before the fix, rings of 1 and 2 entries (pooling inputs 2 and 4 pixels wide) failed."""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

FILL = 0x80808080          # -128 in each of the 4 channel bytes


@cocotb.test()
async def test_delay_loop(dut):
    n = int(os.environ["RING_ENTRIES"])
    seed = int(os.environ.get("RING_SEED", "1"))
    rng = random.Random(seed)
    cocotb.start_soon(Clock(dut.clk_i, 10, units="ns").start())
    dut.rst_n.value = 0
    dut.ready_i.value = 0
    dut.set_pointer_start_i.value = 0
    dut.data_i.value = 0
    dut.limit_i.value = n - 1
    await Timer(25, units="ns")
    dut.rst_n.value = 1
    await FallingEdge(dut.clk_i)

    # GET_QUANTIZE: pushes of the start value into every entry, then pointer reset (ready low)
    dut.data_i.value = FILL
    dut.ready_i.value = 1
    for _ in range(32):
        await FallingEdge(dut.clk_i)
    dut.ready_i.value = 0
    dut.set_pointer_start_i.value = 1
    await FallingEdge(dut.clk_i)
    dut.set_pointer_start_i.value = 0
    dut.data_i.value = rng.getrandbits(32)      # warm-up garbage of the FSM: must not reach data_o
    errors = []
    for c in range(3):                          # MAXPOOLING_READ warm-up: no push
        await Timer(1, units="ns")
        if int(dut.data_o.value) != FILL:
            errors.append(f"wait cycle {c}: data_o {int(dut.data_o.value):#010x}, expected {FILL:#010x}")
        await FallingEdge(dut.clk_i)
        dut.data_i.value = rng.getrandbits(32)

    # push every cycle
    stream = []
    dut.ready_i.value = 1
    for c in range(8 * max(n, 4) + 20):
        word = rng.getrandbits(32)
        dut.data_i.value = word
        stream.append(word)
        await Timer(1, units="ns")
        k = c - (n - 1)
        expected = stream[k] if k >= 0 else FILL
        got = dut.data_o.value
        if not got.is_resolvable or int(got) != expected:
            errors.append(f"push cycle {c}: data_o {got}, expected {expected:#010x} (data_i of cycle {k})")
        await FallingEdge(dut.clk_i)
    await RisingEdge(dut.clk_i)
    assert not errors, f"{len(errors)} wrong cycles of {len(stream) + 3}, N = {n}: " + "; ".join(errors[:5])
