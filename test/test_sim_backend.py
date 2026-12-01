# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Unit tests of test/cocotb_fpga/sim_backend.py (no simulator is started)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "cocotb_fpga"))
import sim_backend  # noqa: E402


def test_icarus_is_the_default_and_passes_everything_through(monkeypatch):
    seen = {}

    def fake(simulator=None, **kw):
        seen.update(kw, simulator=simulator)
        return "results.xml"

    monkeypatch.delenv("OPENEYE_SIM", raising=False)
    monkeypatch.setattr(sim_backend, "_original_run", fake)
    assert sim_backend.run(simulator="icarus", toplevel="T", sim_build="x", force_compile=True) == "results.xml"
    assert seen == {"simulator": "icarus", "toplevel": "T", "sim_build": "x", "force_compile": True}
    monkeypatch.setenv("OPENEYE_SIM", "icarus")
    assert sim_backend.selected() == "icarus"


def test_unknown_simulator_is_refused(monkeypatch):
    monkeypatch.setenv("OPENEYE_SIM", "questa")
    with pytest.raises(ValueError):
        sim_backend.selected()


def test_install_is_idempotent_and_wrappers_still_see_calls(monkeypatch):
    import cocotb_test.simulator as cts
    monkeypatch.setattr(sim_backend, "_original_run", None)
    original = cts.run
    monkeypatch.setattr(cts, "run", original)
    sim_backend.install()
    sim_backend.install()
    assert cts.run is sim_backend.run and sim_backend._original_run is original


def _files(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "parameters_FPGA.vh").write_text("parameter CLUSTER_ROWS = 2,\n")
    (run_dir / "dma_storage.v").write_text("module dma_storage; endmodule\n")
    rtl = tmp_path / "PE.v"
    rtl.write_text("module PE; endmodule\n")
    return run_dir, rtl


def test_cache_key_follows_sources_includes_and_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(sim_backend.subprocess, "run",
                        lambda *a, **k: type("R", (), {"stdout": "Verilator 5.044"})())
    run_dir, rtl = _files(tmp_path)
    inc = [str(run_dir / "parameters_FPGA.vh")]
    src = [str(rtl), str(run_dir / "dma_storage.v")]
    key = lambda flags=("-O1",), defs=("NO_TRACE=TRUE",): sim_backend.cache_key(  # noqa: E731
        src, str(run_dir), inc, list(defs), {}, "OpenEye_FPGA", list(flags), "verilator")
    base = key()
    assert key() == base                                         # stable
    other = tmp_path / "run2"
    other.mkdir()
    for f in ("parameters_FPGA.vh", "dma_storage.v"):            # same generated files in another run directory
        (other / f).write_text((run_dir / f).read_text())
    assert sim_backend.cache_key([str(rtl), str(other / "dma_storage.v")], str(other),
                                 [str(other / "parameters_FPGA.vh")], ["NO_TRACE=TRUE"], {}, "OpenEye_FPGA",
                                 ["-O1"], "verilator") == base
    (run_dir / "parameters_FPGA.vh").write_text("parameter CLUSTER_ROWS = 4,\n")
    assert key() != base                                         # hardware parameter changed
    (run_dir / "parameters_FPGA.vh").write_text("parameter CLUSTER_ROWS = 2,\n")
    rtl.write_text("module PE; wire a; endmodule\n")
    assert key() != base                                         # RTL changed
    rtl.write_text("module PE; endmodule\n")
    assert key(flags=("-O3",)) != base and key(defs=()) != base


def test_build_once_then_reuse(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENEYE_VERILATOR_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("OPENEYE_VERILATOR", "verilator")
    monkeypatch.setattr(sim_backend.subprocess, "run",
                        lambda *a, **k: type("R", (), {"stdout": "Verilator 5.044"})())
    builds, runs = [], []

    class FakeBuild:
        def __init__(self, **kw):
            self.kw = kw

        def run(self):
            builds.append(self.kw)
            os.makedirs(self.kw["sim_build"], exist_ok=True)
            open(os.path.join(self.kw["sim_build"], self.kw["toplevel"]), "w").close()
            open(os.path.join(self.kw["sim_build"], "Vtop__ALL.a"), "w").close()     # build intermediate

    class FakeRun:
        def __init__(self, exe_path, **kw):
            self.exe_path, self.kw = exe_path, kw

        def run(self):
            runs.append((self.exe_path, self.kw["sim_build"]))
            return "ok"

    monkeypatch.setattr(sim_backend.cocotb_test.simulator, "Verilator", FakeBuild)
    monkeypatch.setattr(sim_backend, "_CachedVerilator", FakeRun)
    run_dir, rtl = _files(tmp_path)
    args = dict(toplevel="OpenEye_FPGA", module="OpenEye_FPGA_tb", testcase="t", python_search=[],
                verilog_sources=[str(rtl), str(run_dir / "dma_storage.v")], defines={"NO_TRACE": "TRUE"},
                force_compile=True, extra_env={})
    assert sim_backend.run_verilator(sim_build=str(run_dir), **args) == "ok"
    assert sim_backend.run_verilator(sim_build=str(run_dir), **args) == "ok"
    assert len(builds) == 1 and len(runs) == 2
    obj = builds[0]["sim_build"]
    assert os.listdir(obj) == ["OpenEye_FPGA"]                    # intermediates removed, the model kept
    # the build reads cached copies of the generated files, never the run directory
    assert all(not s.startswith(str(run_dir)) for s in builds[0]["verilog_sources"])
    assert runs[0][1] == str(run_dir)


def test_pe_variant_default_and_b(monkeypatch):
    """OPENEYE_PE (step S2.5): unset keeps the defines; b adds USE_PE_B in dict or list form."""
    monkeypatch.delenv("OPENEYE_PE", raising=False)
    assert sim_backend.pe_variant() == "PE"
    assert sim_backend.with_pe_define({"defines": {"NO_TRACE": "TRUE"}}) == {"defines": {"NO_TRACE": "TRUE"}}
    monkeypatch.setenv("OPENEYE_PE", "b")
    assert sim_backend.with_pe_define({"defines": {"NO_TRACE": "TRUE"}})["defines"] == {"NO_TRACE": "TRUE",
                                                                                        "USE_PE_B": "1"}
    assert sim_backend.with_pe_define({"defines": ["A=1"]})["defines"] == ["A=1", "USE_PE_B=1"]
    assert sim_backend.with_pe_define({})["defines"] == {"USE_PE_B": "1"}


def test_pe_variant_rejects_unknown(monkeypatch):
    monkeypatch.setenv("OPENEYE_PE", "simple")
    with pytest.raises(ValueError):
        sim_backend.pe_variant()
