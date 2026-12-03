# Vivado place and route of step S3, sparse activations + dense 8-bit weights (1,0): 2026-12-02, xczu7ev-ffvc1156-2-e, 4 ns

Run with Vivado 2024.2 (win64): `synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl`, batch mode from WSL, on its own
(46 min). Exported with `tools/export_vivado.py --clock-ns 4 --name s3_mixed --set WGHT_SPARSITY_EN=0` from `dev` at
`cba1714` + the working tree of steps D and S3 (`doc/experiments/2026-12-02_s3_mixed.md`): default configuration with
(IACT_SPARSITY_EN, WGHT_SPARSITY_EN) = (1, 0); pe_b is the only PE (PE.v removed in step D). Compared with the same
working tree in the other two modes: (1,1) is identical in every number to `2026-12-01_route4ns_peb_zu7ev` (re-run
2026-12-03, export `s3_default`, not stored again), (0,0) is `2026-12-02_route4ns_dense_peb_zu7ev`.

| | (1,1) sparse | **(1,0)** | (0,0) dense |
|---|---:|---:|---:|
| ERROR / CRITICAL WARNING / WARNING | 0 / 0 / 306 | **0 / 0 / 307** | 0 / 0 / 299 |
| WNS post-synthesis / post-route at 4 ns | +0.210 / +0.046 ns | +0.207 / **+0.086 ns** (~256 MHz) | +0.209 / +0.126 ns |
| CLB LUT post-synthesis / post-route | 61,255 / 59,698 | 47,971 / **46,636** (-21.9 %) | 45,154 / 43,944 |
| of which LUT as memory (post-route) | 2,562 | 2,177 | 1,985 |
| FF post-synthesis / post-route | 41,546 / 41,547 | 32,372 / **32,481** (-21.8 %) | 30,627 / 30,743 |
| CARRY8 (post-route) | 3,008 | 1,948 | 2,091 |
| Block RAM tile / URAM / DSP | 188 / 12 / 4 | **188 / 10 / 4** | 184 / 10 / 4 |
| 48 PEs post-synthesis: LUT (per PE) | 48,035 (1,001) | **35,055 (730)** | 33,033 (688) |
| 48 PEs post-synthesis: FF (per PE) | 33,711 (702) | **24,729 (515)** | 23,002 (479) |
| 48 PEs: LUTRAM / RAMB18 | 2,304 / 48 | 1,920 / 48 | 1,536 / 48 |
| Rest of the design post-synthesis: LUT / FF | 13,220 / 7,835 | 12,916 / 7,643 | 12,121 / 7,625 |

- URAM 12 -> 10: the weight buffer row is 192 bits instead of 288 (3 DMA words instead of 5). BRAM 188 as (1,1): the
  iact path keeps 12-bit sparse activations ((0,0): 184).
- The weight data SPad stays one RAMB18 per PE (now 8-bit lanes); the weight address SPad and the CSC decoder of
  data_pipeline_wght are gone.

PE (0,0) of cluster (0,0), post-synthesis (`pe00_hier.txt`, LUT / FF; `flatten_hierarchy rebuilt` moves some logic
between levels, so compare totals first):

| block | (1,1) | (1,0) | (0,0) |
|---|---:|---:|---:|
| pe_b total | 998 / 701 | **740 / 514** | 652 / 478 |
| pe_ctrl | 45 / 29 | 52 / 28 | 67 / 40 |
| pe_iact_unit | 136 / 134 | 192 / 134 | 97 / 88 |
| pe_mac_unit | 137 / 294 | 239 / 254 | 251 / 254 |
| pe_wght_unit (writer, data SPad, address SPad) | 318 / 244 (125 / 142, 83, 102 / 8) | 257 / 98 (51 / 51, 110, none) | 241 / 96 (49 / 51, 111, none) |

- **Worst post-route path of the design** (+0.086 ns, `timing_summary_route.txt`): the reset synchroniser of one cluster
  (`rst_sync_top/sync_stages_reg[0]` -> a replica of `sync_stages_reg[1]`, placement), outside the PEs. Post-synthesis the
  worst path is `dma_storage/pipe_chain_reg` -> `fsm_iact_params_reg` (+0.207 ns).
- **Worst post-route path through a PE** (`pe_paths_route.txt`): +0.224 ns, `router_mode_wght_reg` -> weight writer word
  count (CE, 2 levels); the first path inside a PE is +0.260 ns, weight data SPad (RAMB18) -> multiplier product register
  (7 levels). The column-start multiplier of step S3 (token position x words per column, into the registered `e_ptr`) is
  not among the 10 worst PE paths.

Files as in the earlier runs (`utilization*.txt`, `timing_*.txt`, `openeye_result.txt`, `vivado_warnings.txt` with the
paths stripped, `config.json`, `pe00_hier.txt` and `pe_paths_route.txt` from `s26_detail.tcl`). Checkpoints in
`C:/openeye_vivado/s3_mixed/reports/`.
