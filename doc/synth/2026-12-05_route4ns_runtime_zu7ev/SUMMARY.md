# Vivado place and route of the runtime build (SPARSITY_RUNTIME_EN = 1): 2026-12-05, xczu7ev-ffvc1156-2-e, 4 ns

Run with Vivado 2024.2 (win64): `synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl`, batch mode from WSL, on its own
(26 min together with `s26_detail.tcl`: PE breakdown, worst PE paths). Exported with
`tools/export_vivado.py --clock-ns 4 --name rt_2026-12-05 --set SPARSITY_RUNTIME_EN=1` from `dev` at `a4aa913` + the
working tree of `doc/experiments/2026-12-05_runtime_sparsity.md`: default configuration, (IACT_SPARSITY_EN,
WGHT_SPARSITY_EN) = (1, 1), and every layer may choose dense activations and / or dense weights at run time (regmap
fields `layer_iact_dense`, `layer_wght_dense`). Script: `doc/experiments/2026-12-05_runtime_sparsity/vivado_rerun.sh`;
table from `doc/experiments/2026-12-01_s2_6_vivado/compare.py` (`vivado_compare.md`). The (0, 1) build of the same run
is `2026-12-05_route4ns_fixed01_zu7ev`.

| | (1,1) sparse | (1,0) | (0,0) dense | (0,1) | **runtime** |
|---|---:|---:|---:|---:|---:|
| report | `2026-12-01_route4ns_peb_zu7ev` | `2026-12-02_route4ns_mixed_zu7ev` | `2026-12-02_route4ns_dense_peb_zu7ev` | `2026-12-05_route4ns_fixed01_zu7ev` | this |
| WNS post-synthesis / post-route at 4 ns | +0.210 / +0.046 | +0.207 / +0.086 | +0.209 / +0.126 | +0.208 / +0.029 | +0.172 / **+0.004** (~250.3 MHz) |
| CLB LUT post-synthesis / post-route | 61,255 / 59,698 | 47,971 / 46,636 | 45,154 / 43,944 | 58,978 / 57,539 | 68,046 / **66,208** (+10.9 % vs (1,1)) |
| of which LUT as memory (post-route) | 2,562 | 2,177 | 1,985 | 2,370 | 2,562 |
| FF post-synthesis / post-route | 41,546 / 41,547 | 32,372 / 32,481 | 30,627 / 30,743 | 39,690 / 39,727 | 43,027 / **43,130** (+3.8 %) |
| CARRY8 (post-route) | 3,008 | 1,948 | 2,091 | 3,008 | 3,343 |
| Block RAM tile / URAM / DSP | 188 / 12 / 4 | 188 / 10 / 4 | 184 / 10 / 4 | 184 / 12 / 4 | **188 / 12 / 4** |
| 48 PEs post-synthesis: LUT (per PE) | 48,035 (1,001) | 35,055 (730) | 33,033 (688) | 46,606 (971) | **55,360 (1,153)** |
| 48 PEs post-synthesis: FF (per PE) | 33,711 (702) | 24,729 (515) | 23,002 (479) | 31,877 (664) | **35,198 (733)** |
| 48 PEs: LUTRAM / RAMB18 | 2,304 / 48 | 1,920 / 48 | 1,536 / 48 | 1,920 / 48 | 2,304 / 48 |
| Rest of the design post-synthesis: LUT / FF | 13,220 / 7,835 | 12,916 / 7,643 | 12,121 / 7,625 | 12,372 / 7,813 | 12,686 / 7,829 |
| ERROR / CRITICAL WARNING / WARNING | 0 / 0 / 306 | 0 / 0 / 307 | 0 / 0 / 299 | 0 / 0 / 299 | 0 / 1* / 308 |

\* The one CRITICAL WARNING ([Vivado 12-4439], 111,035 objects in `report_timing -through`) comes from the read-only
report of `s26_detail.tcl`, not from the design: the earlier runs kept that report's log apart (`detail.log`), here both
logs are one (`vivado_warnings.txt`).

- **Cost of the runtime switch:** +6,510 LUT post-route (+10.9 %) and +1,583 FF (+3.8 %) over the (1, 1) build; the
  same BRAM, URAM and DSP (the weight buffer keeps its 288-bit CSC rows, dense rows are widened into them). Almost all
  of it is in the PEs (+7,325 LUT post-synthesis, 1,001 -> 1,153 per PE): both data paths of each operand (CSC and
  dense weight reader, zero skipping and kept zeros) with the per-layer selects. The rest of the design is 534 LUT
  smaller (placement, `flatten_hierarchy rebuilt`); the row widening of `gen_wght_row_runtime` is plain wiring.
- Against the fixed (1, 0) build (the fastest uniform code on the 12 profiler cases, `per_layer.txt`) the runtime
  build is +42 % LUT. It pays only on a network that needs both weight formats (layers with pruned weights next to
  dense ones); with the trained MNIST weights (0-5 % zeros) the best per-layer choice is -0.1 % cycles against `10`.
- **Worst post-route path of the design** (+0.004 ns, `timing_summary_route.txt`): `psum_pipeline`
  `psum_buffer_addr_array_reg` -> address pin of a psum buffer BRAM, 0 logic levels, 3.61 of 3.69 ns routing: the known
  route-critical wires from the psum pipeline to the psum buffers (`2026-10-13_route4ns_zu7ev`), longer in the larger
  design; no runtime logic on it. Post-synthesis worst path +0.172 ns.
- **Worst post-route path through a PE** (`pe_paths_route.txt`): +0.086 ns, `router_configurator` `router_mode_iact_o`
  -> iact writer `second_spad_words_o` (9 levels).

PE (0,0) of cluster (0,0), post-synthesis (`pe00_hier.txt`, LUT / FF; `flatten_hierarchy rebuilt` moves logic between
levels, so compare totals first): runtime 1,085 LUT (pe_ctrl 74, pe_iact_unit 178, pe_mac_unit 227, pe_wght_unit 511
of which writer 166 and weight data SPad 197); (1, 1) 998 (45, 136, 137, 318).

Files as in the earlier runs (`utilization*.txt`, `timing_*.txt`, `openeye_result.txt`, `vivado_warnings.txt` with the
paths stripped, `config.json`, `pe00_hier.txt`, `pe_paths_route.txt`). Checkpoints in `C:/openeye_vivado/rt_2026-12-05/reports/`.
