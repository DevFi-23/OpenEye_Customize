# Vivado place and route with the block PE pe_b: 2026-12-01, xczu7ev-ffvc1156-2-e, clock 4 ns

Run with Vivado 2024.2 (win64): `synth_ooc.tcl -tclargs xczu7ev-ffvc1156-2-e 4 impl`, in batch mode from WSL, run on its
own (34 min). Exported with `tools/export_vivado.py --clock-ns 4 --name s26_pe_b --define USE_PE_B` from `dev` at
`6e61211` (step S2.5), default configuration (`config.json` identical to `2026-11-22_route4ns_fix51_zu7ev`); the define
makes `PE_cluster.v` instantiate `pe_b.v` instead of `PE.v` (step S2 of the sparsity split,
`doc/experiments/2026-12-01_s2_6_vivado.md`). The same commit without the define is
`2026-12-01_route4ns_default_zu7ev` (same netlist as fix51: every number identical).

| | fix51 2026-11-22 / default 2026-12-01 (PE.v) | **pe_b** | change |
|---|---:|---:|---:|
| ERROR / CRITICAL WARNING | 0 / 0 | **0 / 0** | |
| Warnings | 310 | 306 | PE-related 17 / 17: PE.v's own 4 gone ("set and reset with same priority" on adder_tree_en, adder_tree connections, zero replication), 4 new "unused sequential element removed" (dense-only registers dense_beats, wpc, e_k, m_k in this CSC build); outside the PE 4 fewer "pooling_regs removed" lines in OpenEye_FPGA.v (same message, fewer bits) |
| WNS post-synthesis / post-route at 4 ns | +0.210 / +0.114 ns | +0.210 / **+0.046 ns** (~253 MHz) | 250 MHz met |
| CLB LUT post-synthesis / post-route | 61,956 / 59,933 | 61,255 / **59,698** | −701 / −235 |
| of which LUT as memory (post-route) | 2,562 | 2,562 | 0 |
| FF post-synthesis / post-route | 39,527 / 39,568 | 41,546 / **41,547** | +2,019 / +1,979 |
| CARRY8 (post-route) | 3,248 | 3,008 | −240 |
| Block RAM tile / URAM / DSP | 188 / 12 / 4 | **188 / 12 / 4** | 0 |
| 48 PEs post-synthesis: LUT (per PE) | 48,769 (1,016) | 48,035 (1,001) | −734 (−1.5 %) |
| 48 PEs post-synthesis: FF (per PE) | 31,692 (660) | 33,711 (702) | +2,019 (+42 per PE, +6.4 %) |
| 48 PEs: LUTRAM / RAMB18 | 2,304 / 48 | 2,304 / 48 | 0 (same SPads) |
| Rest of the design post-synthesis: LUT / FF | 13,187 / 7,835 | 13,220 / 7,835 | +33 LUT (noise) |

PE (0,0) of cluster (0,0), post-synthesis (`pe00_hier.txt`; `flatten_hierarchy rebuilt` moves some logic to the
parent level):

| PE.v (1,016 LUT / 659 FF) | LUT / FF | pe_b (998 LUT / 701 FF) | LUT / FF |
|---|---:|---|---:|
| FSMs and datapath glue (PE itself) | 436 / 293 | pe_b itself (glue, multiplier / address logic Vivado kept at this level) | 398 / 0 |
| weight data SPad (RAMB18 + address mux) | 174 / 0 | pe_ctrl | 45 / 29 |
| data_pipeline_wght | 208 / 149 | pe_iact_unit (writer 58 / 62, address SPad 18 / 4, data SPad 39 / 12, reader + FIFO 21 / 56) | 136 / 134 |
| weight address SPad | 62 / 8 | pe_mac_unit (psum SPads 34 / 20 + 33 / 20, adder tree 20 / 20, multipliers, adders, pipeline + forwarding 40 / 162) | 137 / 294 |
| iact data SPad, address SPad, data_pipeline_iact | 38 / 12, 23 / 4, 39 / 61 | pe_wght_unit (writer 125 / 142, address SPad 102 / 8, data SPad 83 / 0 + RAMB18, F / E stages 8 / 94) | 318 / 244 |
| psum SPads, adder tree, multipliers, adders | 25 / 40, 20 / 20, 40 / 32, 22 / 40 | | |

- **FF +42 per PE**: pipeline and handshake registers of the blocks (iact token FIFO 2 × 13 bits, weight F / E stage
  pointers, the MAC stage registers and the distance-2 forwarding value per lane, read-out address). LUT −15 per PE.
- **Worst post-route path of the design** (+0.046 ns): `fsm_cycle_reg` -> `router_configurator_inst/router_mode_psum_o`
  CE, 13 levels: the top-level path of 2026-11-02 (placement variation), outside the PEs.
- **Worst post-route path through a PE** (`pe_paths_route.txt`): +0.087 ns, weight data SPad (RAMB18 output) ->
  overhead accumulation (psum address) -> same-address compare -> `mac_unit/gen_lane[1].fwd2_1` (6 levels); PE.v's
  worst through a PE is +0.263 ns (weight SPad -> `used_psum_memory`). The 10 worst PE paths of pe_b are +0.087 to
  +0.216 ns, of PE.v +0.263 to +0.309 ns. Candidate if margin is needed: register the overhead fields or compute the
  collision from the registered address one stage earlier (step S4).

Files as in the earlier runs (`utilization*.txt`, `timing_*.txt`, `openeye_result.txt`, `vivado_warnings.txt` with the
paths stripped, `config.json`) plus `pe00_hier.txt` and `pe_paths_route.txt` (`s26_detail.tcl`, read-only on the
checkpoints). The checkpoints stay in `C:/openeye_vivado/s26_pe_b/reports/`.
