// This file is part of the OpenEye project.
// © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
// SPDX-License-Identifier: SHL-2.1
// For more details, see the LICENSE file in the root directory of this project.

`timescale 1ns / 1ps

/// Module: pe_mac_unit
///
/// MAC and partial-sum block of the block-structured PE pe_b (step S2.1 of the sparsity split,
/// doc/experiments/2026-11-30_pe_b_interface.md section 6, doc/experiments/2026-12-01_s2_1_pe_mac_unit.md).
/// It replaces the multiplier / adder / psum SPad / forwarding / read-out part of PE.v; the FSMs of PE.v
/// drive those through a dozen registers, here the whole datapath is behind two small interfaces.
///
/// Beat stream (from the weight block), one beat per cycle at most:
///   beat_valid_i, beat_iact_i, and per lane p < PARALLEL_MACS: beat_wght_i[p], beat_addr_i[p] (psum address,
///   the filter index), beat_lane_en_i[p] (0: no product for this lane, e.g. the padding lane of an odd M0).
///   A beat accepted in cycle t is multiplied at the end of t, added in t+1 and written to the lane's psum SPad
///   in t+2 (the pipeline of PE.v). There is no stall: the unit always accepts.
///   Read-after-write: the same lane and address again after d cycles takes
///     d = 1: the adder output (the previous beat's sum, not yet written),
///     d = 2: the sum captured in the cycle it was written (the SPad read is skipped in that cycle: a read and a
///            write of one address in the same cycle is an error of RAM_DP_generic),
///     d >= 3: the SPad,
///   newest first, as adder_summand_1 of PE.v. The first product of an address in a pass adds to 0 (bitmap
///   `used`, cleared while clear_i is high, i.e. while the PE is idle, as in PE.v).
///   PE.v also writes back after invalid beats and suppresses the write on a read collision; both only rewrite
///   values that are already there, so the sums are the same.
///
/// Read-out (from the PE control): rd_en_i reads psum address k in the k-th consecutive cycle with rd_en_i high
/// (the address restarts at 0 when rd_en_i is low). As in PE.v (SERIAL = 1), with L = 3 for PARALLEL_MACS <= 2:
///   psum_data_o(t+L) = psum_data_i(t) + sum over the lanes of (used ? SPad[lane][k] : 0),
///   psum_enable_o(t+L) = psum_enable_i(t) & psum_ready_i(t).
/// L = 2 + the register stages of the adder tree (4 for PARALLEL_MACS = 4, where PE.v kept 3 and was off by one).
/// The control raises rd_en_i only when no beat is in flight (busy_o low; PE.v reads out 5 or more cycles after
/// the last psum write, doc/experiments/2026-11-30_pe_b_interface.md 11.5).
///
/// Only the SERIAL = 1 organisation of PE.v (one psum SPad per lane, summed by the adder tree at read-out) and
/// the fabric multiplier / adder (USE_DSP = 0) are implemented: that is what the FPGA flow builds.
module pe_mac_unit #(
    parameter integer PARALLEL_MACS      = 2,
    parameter integer DATA_IACT_BITWIDTH = 8,
    parameter integer DATA_WGHT_BITWIDTH = 8,
    parameter integer DATA_PSUM_BITWIDTH = 20,
    parameter integer PSUM_ADDR          = 32   // psum words per lane
) (
    input                                                      clk_i,
    input                                                      rst_ni,
    input                                                      clear_i,
    // beat stream
    input                                                      beat_valid_i,
    input      [                     DATA_IACT_BITWIDTH-1 : 0] beat_iact_i,
    input      [       PARALLEL_MACS*DATA_WGHT_BITWIDTH-1 : 0] beat_wght_i,
    input      [PARALLEL_MACS*$clog2(PSUM_ADDR)-1 : 0]         beat_addr_i,
    input      [                          PARALLEL_MACS-1 : 0] beat_lane_en_i,
    output                                                     busy_o,
    // read-out
    input                                                      rd_en_i,
    input      [                     DATA_PSUM_BITWIDTH-1 : 0] psum_data_i,
    input                                                      psum_enable_i,
    input                                                      psum_ready_i,
    output     [                     DATA_PSUM_BITWIDTH-1 : 0] psum_data_o,
    output reg                                                 psum_enable_o
);

  localparam integer AB = $clog2(PSUM_ADDR);
  localparam integer DP = DATA_PSUM_BITWIDTH;
  // Register stages of adder_tree; psum_enable_o is delayed to match the data: 1 (SPad read) + 1 (lane adder)
  // + TREE_STAGES. PE.v always delays by 3, which is right for PARALLEL_MACS <= 2 only (with 4 lanes its data
  // came one cycle after psum_enable_o, doc/experiments/2026-12-01_s2_1_pe_mac_unit.md).
  localparam integer TREE_STAGES = (PARALLEL_MACS <= 1) ? 1 : $clog2(PARALLEL_MACS);
  localparam integer EN_DELAY    = 2 + TREE_STAGES;

  // Read-out address, stage flags, psum input and enable pipeline (PE.v: psum_spad_addr_mem in SEND_PSUM,
  // psum_data_delay, psum_enable / psum_enable_2 / psum_enable_o).
  reg  [AB-1:0] rd_addr;
  reg           rd_1;          // a read-out read was issued last cycle (lane adders add it now)
  reg           rd_2;          // the lane sums of a read-out word are in the adder outputs (adder tree adds them)
  reg  [DP-1:0] psum_in_q;
  reg  [EN_DELAY-2:0] psum_en_q;

  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      rd_addr       <= {AB{1'b0}};
      rd_1          <= 1'b0;
      rd_2          <= 1'b0;
      psum_in_q     <= {DP{1'b0}};
      psum_en_q     <= {(EN_DELAY-1){1'b0}};
      psum_enable_o <= 1'b0;
    end else begin
      rd_addr       <= rd_en_i ? rd_addr + 1'b1 : {AB{1'b0}};
      rd_1          <= rd_en_i;
      rd_2          <= rd_1;
      psum_in_q     <= psum_data_i;
      psum_en_q     <= {psum_en_q[EN_DELAY-3:0], psum_enable_i & psum_ready_i};
      psum_enable_o <= psum_en_q[EN_DELAY-2];
    end
  end

  wire [PARALLEL_MACS-1:0]    busy_lane;
  wire [PARALLEL_MACS*DP-1:0] lane_sum;

  genvar p;
  generate
    for (p = 0; p < PARALLEL_MACS; p = p + 1) begin : gen_lane
      wire          v_0 = beat_valid_i & beat_lane_en_i[p];   // beat of this lane in cycle t
      wire [AB-1:0] a_0 = beat_addr_i[p*AB +: AB];

      reg           v_1, v_2;      // the same beat in t+1 (adder) and t+2 (write)
      reg  [AB-1:0] a_1, a_2;
      reg           use_1;         // accumulate onto the old value (the address was written earlier in the pass)
      reg           fwd2_1;        // d = 2: take fwd2_data
      reg  [DP-1:0] fwd2_data;
      reg           use_rd_1;      // read-out: the address holds a value of this pass
      reg  [PSUM_ADDR-1:0] used;

      wire [DP-1:0] product;
      wire [DP-1:0] sum;
      wire [DP-1:0] spad_q;

      // A write (beat t-2) and the read of beat t to the same address in one cycle: no read, forward instead.
      wire collide  = v_2 & (a_2 == a_0);
      wire rd_mac   = v_0 & used[a_0] & ~collide;
      wire d1       = v_2 & (a_2 == a_1);           // in t+1: the previous beat wrote the same address
      wire [DP-1:0] old_value = d1 ? sum : (fwd2_1 ? fwd2_data : spad_q);
      wire [DP-1:0] summand_1 = rd_1 ? (use_rd_1 ? spad_q : {DP{1'b0}}) : (use_1 ? old_value : {DP{1'b0}});
      wire [DP-1:0] summand_2 = rd_1 ? ((p == 0) ? psum_in_q : {DP{1'b0}}) : product;

      always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
          v_1       <= 1'b0;
          v_2       <= 1'b0;
          a_1       <= {AB{1'b0}};
          a_2       <= {AB{1'b0}};
          use_1     <= 1'b0;
          fwd2_1    <= 1'b0;
          fwd2_data <= {DP{1'b0}};
          use_rd_1  <= 1'b0;
          used      <= {PSUM_ADDR{1'b0}};
        end else begin
          v_1       <= v_0;
          v_2       <= v_1;
          a_1       <= a_0;
          a_2       <= a_1;
          use_1     <= v_0 & used[a_0];
          fwd2_1    <= v_0 & collide;
          fwd2_data <= sum;
          use_rd_1  <= rd_en_i & used[rd_addr];
          if (clear_i) begin
            used <= {PSUM_ADDR{1'b0}};
          end else if (v_0) begin
            used[a_0] <= 1'b1;
          end
        end
      end

      multiplier #(
          .DATA_WIDTH_FAC1(DATA_WGHT_BITWIDTH),
          .DATA_WIDTH_FAC2(DATA_IACT_BITWIDTH),
          .DATA_WIDTH_PROD(DP)
      ) mult (
          .clk_i          (clk_i),
          .rst_ni         (rst_ni),
          .multiplier_en_i(v_0),
          .factor_1       (beat_wght_i[p*DATA_WGHT_BITWIDTH +: DATA_WGHT_BITWIDTH]),
          .factor_2       (beat_iact_i),
          .product        (product)
      );

      adder #(
          .DATA_WIDTH_SUM(DP)
      ) add (
          .clk_i      (clk_i),
          .rst_ni     (rst_ni),
          .adder_en_i (v_1 | rd_1),
          .summand_1_i(summand_1),
          .summand_2_i(summand_2),
          .sum_o      (sum)
      );

      SPad_DP #(
          .DATA_WIDTH(DP),
          .ADDR_WIDTH(AB)
      ) psum_spad (
          .clk_i   (clk_i),
          .re_i    (rd_mac | rd_en_i),
          .we_i    (v_2),
          .addr_r_i(rd_en_i ? rd_addr : a_0),
          .addr_w_i(a_2),
          .data_i  (sum),
          .data_o  (spad_q)
      );

      assign busy_lane[p]           = v_1 | v_2;
      assign lane_sum[p*DP +: DP]   = sum;

`ifndef SYNTHESIS
      always @(posedge clk_i) begin
        if (rd_en_i && (v_0 || v_1 || v_2)) begin
          $fatal(1, "pe_mac_unit: read-out while a beat is in flight (lane %0d)", p);
        end
      end
`endif
    end
  endgenerate

  assign busy_o = |busy_lane;

  /* verilator lint_off UNUSEDSIGNAL */
  wire tree_valid;   // the adder tree's own valid pipeline; psum_enable_o is the reference
  /* verilator lint_on UNUSEDSIGNAL */

  adder_tree #(
      .NUM_INPUTS(PARALLEL_MACS),
      .DATA_WIDTH(DP)
  ) lane_tree (
      .clk_i  (clk_i),
      .rst_ni (rst_ni),
      .en_i   (rd_2),
      .data_i (lane_sum),
      .data_o (psum_data_o),
      .valid_o(tree_valid)
  );

endmodule
