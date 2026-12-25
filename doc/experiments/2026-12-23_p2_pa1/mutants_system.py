# This file is part of the OpenEye project.
# SPDX-License-Identifier: SHL-2.1
"""N:M0 P2.2: mutants of the pass sequencer and of the system wiring (PASS_OVERLAP = 1), each in its own copy of the
sources (the repository is not touched).
  venv/bin/python doc/experiments/2026-12-23_p2_pa1/mutants_system.py <work directory> [names]
Q: test/cocotb_pass_sequencer (unit); F: three or four cases of test/cocotb_fpga/test_pass_overlap.py (system)."""
import os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3))
M = os.path.abspath(sys.argv[1])
Q, P, L, F = "hdl/pass_sequencer.v", "hdl/psum_pipeline.v", "hdl/OpenEye_Parallel.v", "hdl/OpenEye_FPGA.v"
MUT = {
 "none_q": ("Q", []),
 "settle_shorter": ("Q", [(Q, "{needed_y_cls_i, 1'b0};", "{needed_y_cls_i, 1'b0} - 1'b1;")]),
 "psum_level": ("Q", [(Q, "if (psum_transmitted_i & ~psum_transmitted_q) psum_ok", "if (psum_transmitted_i) psum_ok")]),
 "iact_flag_kept": ("Q", [(Q, "      if (start_o) begin\n        iact_seen  <= 1'b0;\n", "      if (start_o) begin\n")]),
 "wght_flag_kept": ("Q", [(Q, "        wght_seen  <= 1'b0;\n        psum_ok    <= 1'b0;\n        first", "        psum_ok    <= 1'b0;\n        first")]),
 "psum_flag_kept": ("Q", [(Q, "        psum_ok    <= 1'b0;\n        first", "        first")]),
 "first_pass_ignored": ("Q", [(Q, "(wght_once_i & ~first_pass)", "wght_once_i")]),
 "once_ignored": ("Q", [(Q, "(wght_once_i & ~first_pass)", "1'b0")]),
 "pass_start_early": ("Q", [(Q, "pass_start_o <= start_q[1];", "pass_start_o <= start_q[0];")]),
 "send_ignored": ("Q", [(Q, "iact_settled & ~iact_send_i", "iact_settled")]),
 "overlap_ignored": ("Q", [(Q, "overlap_i & run_i &", "run_i &")]),
 "none_f": ("F", []),
 # positive control of the RTL error check: must fail with "the RTL reports errors"
 "always_error": ("F", [("hdl/pe_ctrl.v", "    if (overlap && compute_i && !idle) begin", "    if (compute_i) $error(\"pe_ctrl: positive control\");\n    if (overlap && compute_i && !idle) begin")]),
 "calc_too_early": ("F", [(P, "PASS_TO_CALC = 4'd14", "PASS_TO_CALC = 4'd4")]),
 "psum_ignores_start": ("F", [(P, "(overlap_layer ? pass_running :", "(overlap_layer ? 1'b1 :")]),
 "pe_bit_missing": ("F", [(L, "{4'd0, pass_overlap_reg, 7'd0}", "12'd0")]),
 "fpga_old_detection": ("F", [(F, "overlap_layer ? pass_start : (iact_ready", "(iact_ready")]),
 "fc_overlapped": ("F", [(F, "(PASS_OVERLAP != 0) && !fully_connected_layer && !gemm_mode", "(PASS_OVERLAP != 0) && !gemm_mode")]),
 "seq_settle_none": ("F", [(Q, "{needed_y_cls_i, 1'b0};", "{QW{1'b0}};")]),
 "bank_not_swapped": ("F", [("hdl/pe_iact_unit.v", "else if (load_clear_i) wr_bank <= ~wr_bank;", "")]),
}
CASES = ["c4_f4", "c8_f8", "empty_middle", "dense_chain"]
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
                       env=dict(os.environ, PYTHONPATH=d + "/src"), capture_output=True, text=True, timeout=240)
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
