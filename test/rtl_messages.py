# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Fails a test when the RTL printed an error. $error neither stops an Icarus simulation nor reaches the cocotb result;
cocotb_test logs the simulator's output, where rtl_messages looks for it (pytest's caplog at INFO)."""
import re

RTL_MESSAGE = re.compile(r"^(?:ERROR|FATAL|WARNING): \S+\.v:\d+: .*$", re.M)


def assert_no_rtl_messages(caplog):
    out = "\n".join(record.getMessage() for record in caplog.records)
    assert "TESTS=" in out, "the simulator's output is not in the log, its errors would go unseen"
    messages = RTL_MESSAGE.findall(out)
    assert not messages, f"{len(messages)} messages of the RTL, first: {messages[:3]}"
