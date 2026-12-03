# Vivado place and route of the dense build (0,0) with pe_b: 2026-12-02, xczu7ev-ffvc1156-2-e, 4 ns

Run with Vivado 2024.2 (win64): `synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl`, batch mode from WSL, on its own
(15 min). Exported with `tools/export_vivado.py --clock-ns 4 --name s3_dense --set SPARSITY_EN=0` from `dev` at `cba1714`
+ the working tree of steps D and S3 (pe_b the only PE). Reference for the three-mode comparison of step S3
(`2026-12-02_route4ns_mixed_zu7ev/SUMMARY.md`, `doc/experiments/2026-12-02_s3_mixed.md`).

| | (0,0) with pe_b (this run) | (0,0) with PE.v, 2026-11-10 (`2026-11-10_route4ns_dense4647_zu7ev`, older RTL) |
|---|---:|---:|
| ERROR / CRITICAL WARNING / WARNING | 0 / 0 / 299 | 0 / 0 / 303 |
| WNS post-synthesis / post-route at 4 ns | +0.209 / **+0.126 ns** | +0.202 / +0.123 ns |
| CLB LUT post-synthesis / post-route | 45,154 / **43,944** | 44,109 / 43,523 |
| FF post-synthesis / post-route | 30,627 / **30,743** | 28,674 / 28,797 |
| Block RAM tile / URAM / DSP | 184 / 10 / 4 | 184 / 10 / 4 |
| 48 PEs post-synthesis: LUT / FF (per PE) | 33,033 / 23,002 (688 / 479) | 31,902 / 21,165 (665 / 441) |

The 2026-11-10 run predates bugs #50/#51, the per-filter bias and STRIDE changes, so only the per-PE numbers compare:
pe_b in dense mode has about +23 LUT / +38 FF per PE (the pipeline / handshake registers between its blocks, as in
step S2.6 for (1,1)).

- **Worst post-route path of the design** (+0.126 ns): `psum_pipeline_inst/psum_buffer_en_r_reg` -> psum buffer BRAM
  enable, outside the PEs.
- **Worst post-route path through a PE** (+0.216 ns, `pe_paths_route.txt`): `pe_ctrl` configuration register ->
  `dense_beats` (N x words per column, 12 levels), the dense pass-length product of pe_ctrl.

Files as in the earlier runs; checkpoints in `C:/openeye_vivado/s3_dense/reports/`.
