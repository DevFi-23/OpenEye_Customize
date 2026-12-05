# Vivado place and route of the (0,1) build (dense activations, CSC weights): 2026-12-05, xczu7ev-ffvc1156-2-e, 4 ns

Run with Vivado 2024.2 (win64): `synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl`, batch mode from WSL, on its own
(15 min with `s26_detail.tcl`). Exported with
`tools/export_vivado.py --clock-ns 4 --name fixed01_2026-12-05 --set IACT_SPARSITY_EN=0 --set WGHT_SPARSITY_EN=1` from
`dev` at `a4aa913` + the working tree of `doc/experiments/2026-12-05_runtime_sparsity.md` (the (0, 1) pair, refused
before 2026-12-05, now built and verified: 12 profiler cases identical to the runtime build with code `01`).
Comparison with the other builds: `../2026-12-05_route4ns_runtime_zu7ev/SUMMARY.md`.

| | (1,1) sparse | **(0,1)** | (0,0) dense |
|---|---:|---:|---:|
| WNS post-synthesis / post-route at 4 ns | +0.210 / +0.046 | +0.208 / **+0.029** (~251.8 MHz) | +0.209 / +0.126 |
| CLB LUT post-synthesis / post-route | 61,255 / 59,698 | 58,978 / **57,539** (-3.6 %) | 45,154 / 43,944 |
| FF post-synthesis / post-route | 41,546 / 41,547 | 39,690 / **39,727** (-4.4 %) | 30,627 / 30,743 |
| Block RAM tile / URAM / DSP | 188 / 12 / 4 | **184 / 12 / 4** | 184 / 10 / 4 |
| 48 PEs post-synthesis: LUT (per PE) | 48,035 (1,001) | **46,606 (971)** | 33,033 (688) |
| 48 PEs post-synthesis: FF (per PE) | 33,711 (702) | **31,877 (664)** | 23,002 (479) |
| ERROR / CRITICAL WARNING / WARNING | 0 / 0 / 306 | 0 / 0 / 299 | 0 / 0 / 299 |

- BRAM 184 as (0, 0): the activation path holds 8-bit activations (no position tag); URAM 12 as (1, 1): the weight
  buffer keeps the 288-bit CSC rows. The PEs lose the activation zero skipping and keep the CSC weight reader.
- **Worst post-route path** (+0.029 ns): `dma_storage/pipe_chain_reg` -> `fsm_row_offset_reg` CE (16 levels, 6 CARRY8),
  outside the PEs. **Worst path through a PE** (`pe_paths_route.txt`): +0.050 ns, `router_configurator`
  `router_mode_iact_o` -> iact writer `payload_reg` CE (5 levels).
- PE (0,0) post-synthesis (`pe00_hier.txt`): 957 LUT (pe_ctrl 59, pe_iact_unit 88, pe_mac_unit 93, pe_wght_unit 446).

Files as in the earlier runs. Checkpoints in `C:/openeye_vivado/fixed01_2026-12-05/reports/`.
