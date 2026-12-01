# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""Simulator choice for the cocotb runners that go through test_conv_const._run_conv_const.

OPENEYE_SIM=icarus (default, also when unset): every call is passed unchanged to cocotb_test.simulator.run, so the
Icarus flow, its arguments and its results stay exactly as before.

OPENEYE_SIM=verilator: the model is built once per hardware configuration and reused by every later run with the same
configuration (doc/experiments/2026-11-30_verilator.md):
  * the cache key is a SHA-256 over the Verilator / cocotb versions, the build flags, the defines and parameters, the
    top level, and the content of every Verilog source and of every generated include of the run directory
    (parameters_*.vh, regmap_params.vh, dma_storage.v); a changed RTL line or build parameter gives a new build;
  * builds live in test/.temp/verilator_cache/<key>/ (src/ = copies of the generated files, obj/ = the model); a file
    lock lets parallel runs share one build safely (the first builds, the others wait and reuse it);
  * the run itself executes the cached model with its working directory in the run's own sim_build directory, so
    demo/, profile.json, cocotb_sim.log and the results file land where the Icarus flow puts them.
Verilator is a two-state simulator (--x-assign/--x-initial fast): X values do not exist, so bugs that show up as X on
Icarus can stay hidden. Use Icarus for the regression and for debugging, Verilator for long runs and sweeps.

Other variables: OPENEYE_VERILATOR_OPT=1 (default: C++ -O1, the fastest build) or 3 (Verilator -O3 and C++ -O3, slower
build, about the same run time here); OPENEYE_SIM_JOBS (make -j, default min(8, CPUs)); OPENEYE_VERILATOR
(the verilator executable, default ~/tools/verilator-5.044/bin/verilator when present, else the one on PATH);
OPENEYE_VERILATOR_CACHE (cache directory); OPENEYE_VERILATOR_KEEP_OBJ=1 keeps the build intermediates (by default only
the executable stays, about 5 MB per configuration). The cache can be deleted at any time.

OPENEYE_PE=b (step S2.5 of the sparsity split): every run gets the define USE_PE_B, so PE_cluster.v instantiates the
block-structured pe_b.v instead of PE.v (both simulators; the define is part of the Verilator cache key). Unset or
"pe": PE.v, nothing changes. test/cocotb_fpga/conftest.py installs this module for every runner of the directory.
"""
import fcntl
import hashlib
import json
import logging
import os
import shutil
import subprocess
import time

import cocotb
import cocotb_test.simulator

logger = logging.getLogger("cocotb")

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir))
DEFAULT_CACHE = os.path.join(REPO, "test", ".temp", "verilator_cache")
DEFAULT_VERILATOR = os.path.expanduser("~/tools/verilator-5.044/bin/verilator")
GENERATED_SUFFIXES = (".vh", ".v")          # files of the run directory that belong to the build

_original_run = None


def install():
    """Route cocotb_test.simulator.run through this module (idempotent). Wrappers that patch
    cocotb_test.simulator.run later still see every call, because they capture this function as the "real" run."""
    global _original_run
    if _original_run is None:
        _original_run = cocotb_test.simulator.run
        cocotb_test.simulator.run = run


def selected():
    """The simulator of this process: "icarus" or "verilator"."""
    sim = os.environ.get("OPENEYE_SIM", "icarus").strip().lower() or "icarus"
    if sim not in ("icarus", "verilator"):
        raise ValueError(f"OPENEYE_SIM={sim!r}: use icarus or verilator")
    return sim


def pe_variant():
    """The PE of this process (OPENEYE_PE): "PE" (PE.v, default) or "b" (pe_b.v, define USE_PE_B)."""
    pe = os.environ.get("OPENEYE_PE", "").strip().lower()
    if pe in ("", "pe", "old"):
        return "PE"
    if pe in ("b", "pe_b"):
        return "b"
    raise ValueError(f"OPENEYE_PE={pe!r}: use pe (PE.v, default) or b (pe_b.v)")


def with_pe_define(kw):
    """Add USE_PE_B to the run's defines when OPENEYE_PE=b (dict or list form, as cocotb_test takes them)."""
    if pe_variant() != "b":
        return kw
    defines = kw.get("defines")
    if defines is None:
        defines = {}
    if isinstance(defines, dict):
        defines = dict(defines, USE_PE_B="1")
    else:
        defines = list(defines) + ["USE_PE_B=1"]
    return dict(kw, defines=defines)


def run(simulator=None, **kw):
    """cocotb_test.simulator.run with the simulator chosen by OPENEYE_SIM (and pe_b when OPENEYE_PE=b)."""
    kw = with_pe_define(kw)
    if selected() == "icarus":
        return (_original_run or cocotb_test.simulator.run)(simulator=simulator, **kw)
    return run_verilator(**kw)


# ------------------------------------------------------------------ Verilator
def verilator_exe():
    exe = os.environ.get("OPENEYE_VERILATOR")
    if exe:
        return exe
    if os.path.exists(DEFAULT_VERILATOR):
        return DEFAULT_VERILATOR
    found = shutil.which("verilator")
    if not found:
        raise FileNotFoundError("Verilator not found: set OPENEYE_VERILATOR or put verilator on PATH")
    return found


def build_flags(waves=False):
    """Verilator compile arguments. -Wno-fatal: the RTL still has lint warnings (tools/lint_baseline)."""
    opt = os.environ.get("OPENEYE_VERILATOR_OPT", "1").strip()
    flags = ["-Wno-fatal", "-Wno-lint", "-Wno-style", "--x-assign", "fast", "--x-initial", "fast"]
    flags += ["-O3", "-CFLAGS", "-O3"] if opt == "3" else ["-CFLAGS", "-O1"]
    if waves:
        flags += ["--trace-fst", "--trace-structs"]
    return flags


def _digest_file(h, path, name):
    h.update(name.encode() + b"\0")
    with open(path, "rb") as f:
        h.update(f.read())
    h.update(b"\0")


def cache_key(sources, run_dir, includes, defines, parameters, toplevel, flags, exe):
    """Key of one build. Generated files of the run directory are hashed by base name (every run writes its own copy),
    the other sources by path relative to the repository."""
    h = hashlib.sha256()
    version = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip()
    h.update(json.dumps({"verilator": version, "cocotb": cocotb.__version__, "flags": flags, "toplevel": toplevel,
                         "defines": defines, "parameters": parameters}, sort_keys=True, default=str).encode())
    for src in sources:
        local = os.path.dirname(os.path.abspath(src)) == run_dir
        _digest_file(h, src, os.path.basename(src) if local else os.path.relpath(src, REPO))
    for inc in includes:
        _digest_file(h, inc, os.path.basename(inc))
    return h.hexdigest()


class _CachedVerilator(cocotb_test.simulator.Verilator):
    """Runs an already built model: no verilator / make step."""

    def __init__(self, exe_path, **kw):
        super().__init__(**kw)
        self.exe_path = exe_path

    def build_command(self):
        return [[self.exe_path] + self.plus_args]


def _normalize_defines(defines):
    if isinstance(defines, dict):
        return [f"{k}={v}" for k, v in sorted(defines.items())]
    return list(defines or [])


def run_verilator(**kw):
    """Build (once per configuration) and run one simulation with Verilator."""
    run_dir = os.path.abspath(kw.pop("sim_build", "sim_build"))
    os.makedirs(run_dir, exist_ok=True)
    kw.pop("force_compile", None)
    kw.pop("compile_args", None)        # Icarus arguments of the caller, if any
    waves = bool(kw.pop("waves", None) or int(os.environ.get("WAVES", "0") or 0))
    toplevel = kw["toplevel"]
    defines = _normalize_defines(kw.pop("defines", None))
    parameters = kw.pop("parameters", None) or {}
    sources = [os.path.abspath(s) for s in kw.pop("verilog_sources")]
    includes = sorted(os.path.join(run_dir, f) for f in os.listdir(run_dir) if f.endswith(".vh"))
    exe = verilator_exe()
    flags = build_flags(waves)
    key = cache_key(sources, run_dir, includes, defines, parameters, toplevel, flags, exe)

    cache = os.path.join(os.environ.get("OPENEYE_VERILATOR_CACHE", DEFAULT_CACHE), key[:20])
    src_dir, obj_dir = os.path.join(cache, "src"), os.path.join(cache, "obj")
    model = os.path.join(obj_dir, toplevel)
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(cache, ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.exists(model):
            logger.info("sim_backend: Verilator model %s reused", key[:20])
        else:
            start = time.time()
            os.makedirs(src_dir, exist_ok=True)
            build_sources = []
            for src in sources:
                if os.path.dirname(src) == run_dir:           # generated per run: build from a cached copy
                    dst = os.path.join(src_dir, os.path.basename(src))
                    shutil.copy2(src, dst)
                    build_sources.append(dst)
                else:
                    build_sources.append(src)
            for inc in includes:
                shutil.copy2(inc, os.path.join(src_dir, os.path.basename(inc)))
            jobs = os.environ.get("OPENEYE_SIM_JOBS") or str(min(8, os.cpu_count() or 1))
            env_path = os.path.dirname(exe) + os.pathsep + os.environ.get("PATH", "")
            old_path = os.environ.get("PATH")
            os.environ["PATH"] = env_path      # cocotb_test looks verilator up on PATH; conda's g++ sits next to it
            try:
                builder = cocotb_test.simulator.Verilator(
                    make_args=["-j", jobs], toplevel=toplevel, module=kw.get("module"), sim_build=obj_dir,
                    python_search=kw.get("python_search"), verilog_sources=build_sources, includes=[src_dir],
                    defines=defines, parameters=parameters, compile_args=flags, compile_only=True,
                    extra_env=kw.get("extra_env"))
                builder.run()
            finally:
                if old_path is None:
                    os.environ.pop("PATH", None)
                else:
                    os.environ["PATH"] = old_path
            seconds = time.time() - start
            if os.environ.get("OPENEYE_VERILATOR_KEEP_OBJ", "0") != "1":
                # the model links everything it needs: keep only the executable (about 5 MB instead of about 285 MB)
                for name in os.listdir(obj_dir):
                    path = os.path.join(obj_dir, name)
                    if path != model:
                        shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
            with open(os.path.join(cache, "info.json"), "w") as f:
                json.dump({"key": key, "toplevel": toplevel, "flags": flags, "defines": defines,
                           "parameters": parameters, "includes": [os.path.basename(i) for i in includes],
                           "build_seconds": round(seconds, 1), "verilator": exe}, f, indent=1)
            logger.info("sim_backend: Verilator model %s built in %.0f s", key[:20], seconds)
    sim = _CachedVerilator(model, sim_build=run_dir, verilog_sources=sources, **kw)
    return sim.run()
