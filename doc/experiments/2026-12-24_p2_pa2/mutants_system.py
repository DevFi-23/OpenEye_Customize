# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P2.4: mutants of the early start and of the system wiring (PASS_OVERLAP = 2), each in its own copy of the
sources (the repository is not touched).
  venv/bin/python doc/experiments/2026-12-24_p2_pa2/mutants_system.py <work directory> [names]
Q: test/cocotb_pass_sequencer (unit); F: three or four cases of test/cocotb_fpga/test_pass_overlap.py (system)."""
import os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
M = os.path.abspath(sys.argv[1])
Q, L, K, W, C = ("hdl/pass_sequencer.v", "hdl/OpenEye_Parallel.v", "hdl/PE_cluster.v", "hdl/pe_wght_unit.v",
                 "hdl/pe_ctrl.v")
MUT = {
 "none_q": ("Q", []),
 "early_ignored": ("Q", [(Q, "(early_i & ~first_pass) ? (pes_worked & pes_idle_i) : psum_ok", "psum_ok")]),
 "early_first_pass": ("Q", [(Q, "(early_i & ~first_pass) ?", "early_i ?")]),
 "early_every_layer": ("Q", [(Q, "(early_i & ~first_pass) ?", "~first_pass ?")]),
 "idle_not_seen_fall": ("Q", [(Q, "(pes_worked & pes_idle_i)", "pes_idle_i")]),
 "idle_ignored": ("Q", [(Q, "(pes_worked & pes_idle_i)", "pes_worked")]),
 "worked_kept": ("Q", [(Q, "        pes_worked <= 1'b0;\n        first_pass <= 1'b0;", "        first_pass <= 1'b0;")]),
 "none_f": ("F", []),
 "early_all_kernels": ("F", [(L, "((PASS_OVERLAP >= 2) & (needed_y_cls_i_reg == 1))", "(PASS_OVERLAP >= 2)")]),
 "one_cluster_idle": ("F", [(L, ".pes_idle_i        (&pes_idle)", ".pes_idle_i        (pes_idle[0])")]),
 "one_pe_idle": ("F", [(K, "pes_idle_q <= &pe_free_next;", "pes_idle_q <= pe_free_next[0];")]),
 "bottom_pe_idle": ("F", [(K, "pes_idle_q <= &pe_free_next;", "pes_idle_q <= pe_free_next[PES-1];")]),   # idle first
 "start_before_idle": ("F", [(Q, "(pes_worked & pes_idle_i)", "pes_worked")]),
 "wght_never_swapped": ("F", [(W, "bank_q <= bank_q ^ fresh;", "bank_q <= bank_q;")]),
 "wght_always_swapped": ("F", [(W, "bank_q <= bank_q ^ fresh;", "bank_q <= ~bank_q;")]),
 "wght_ready_falls": ("F", [(C, "wght_ready_o  <= overlap_wght;", "wght_ready_o  <= 1'b0;")]),
}
CASES = ["c4_f32", "c8_f16", "k5_c8_f16"]
def prepare(name):
    d = os.path.join(M, name); shutil.rmtree(d, ignore_errors=True); os.makedirs(d + "/test")
    for sub in ("hdl", "src/open_eye", "test/cocotb_fpga", "test/cocotb_pass_sequencer"):
        shutil.copytree(os.path.join(R, sub), os.path.join(d, sub), ignore=shutil.ignore_patterns("__pycache__", "sim_build", ".temp"))
    for f in os.listdir(R + "/test"):
        if os.path.isfile(R + "/test/" + f): shutil.copy(R + "/test/" + f, d + "/test/")
    shutil.copy(R + "/pyproject.toml", d)
    for path, a, b in MUT[name][1]:
        s = open(os.path.join(d, path)).read(); assert s.count(a) == 1, (name, s.count(a)); open(os.path.join(d, path), "w").write(s.replace(a, b))
def job(args):
    name, target, label = args
    d = os.path.join(M, name)
    try:
        r = subprocess.run([R + "/venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", target], cwd=d,
                       env=dict(os.environ, PYTHONPATH=d + "/src"), capture_output=True, text=True, timeout=900)
        text = r.stdout + r.stderr; res = "pass" if r.returncode == 0 else "FAIL"
    except subprocess.TimeoutExpired as e:
        text = str(e.stdout); res = "FAIL (timeout)"
    open(f"{d}/{label}.log", "w").write(text)
    why = re.findall(r"^E\s+(?:AssertionError: )?(.{0,110})", text, re.M)
    return name, label, res, why[0] if why and res != "pass" else ""
names = sys.argv[2:] or list(MUT)
for n in names: prepare(n)
jobs = []
for n in names:
    if MUT[n][0] == "Q": jobs.append((n, "test/cocotb_pass_sequencer", "unit"))
    else: jobs += [(n, f"test/cocotb_fpga/test_pass_overlap.py::test_pass_overlap[{c}]", c) for c in CASES]
with ThreadPoolExecutor(10) as ex:
    for name, label, res, why in ex.map(job, jobs):
        print(f"{name:20s} {label:13s} {res:15s} {why}", flush=True)
