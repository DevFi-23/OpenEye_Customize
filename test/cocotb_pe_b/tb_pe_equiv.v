// This file is part of the OpenEye project.
// SPDX-License-Identifier: SHL-2.1
//
// Side-by-side bench of step S2.4 (doc/experiments/2026-12-01_s2_4_pe_b.md): PE.v and pe_b get the same inputs
// (one iact source, PARALLEL_MACS 2, the SPad sizes of the FPGA build); pe_equiv_tb.py drives them as a cluster
// does and compares their outputs in every cycle.
`timescale 1ns / 1ps

module tb_pe_equiv #(
    parameter integer SPARSITY_EN         = 1,
    parameter integer TRANS_BITWIDTH_IACT = 24,
    localparam integer WGHT_DATA_DATA     = 2 * ((SPARSITY_EN != 0) ? 12 : 8)
) (
    input                            clk_i,
    input                            rst_ni,
    input  [TRANS_BITWIDTH_IACT-1:0] iact_data_i,
    input                            iact_enable_i,
    input  [     WGHT_DATA_DATA-1:0] wght_data_i,
    input                            wght_enable_i,
    input  [                   19:0] psum_data_i,
    input                            psum_enable_i,
    input                            psum_ready_i,
    input                            compute_i,
    input                            enable_stream_i,
    input  [                   11:0] data_stream_i,
    output                           old_iact_ready,
    output                           new_iact_ready,
    output                           old_wght_ready,
    output                           new_wght_ready,
    output                           old_psum_ready,
    output                           new_psum_ready,
    output [                   19:0] old_psum_data,
    output [                   19:0] new_psum_data,
    output                           old_psum_enable,
    output                           new_psum_enable
);

  /* verilator lint_off UNUSEDSIGNAL */
  wire [7:0] old_pass_data, new_pass_data;
  wire       old_pass_en, new_pass_en, old_pass_ready, new_pass_ready;
  /* verilator lint_on UNUSEDSIGNAL */

  PE #(
      .PARALLEL_MACS      (2),
      .SPARSITY_EN        (SPARSITY_EN),
      .NUM_GLB_IACT       (1),
      .IS_TOPLEVEL        (0),
      .SERIAL             (1),
      .IACT_DATA_ADDR     (16),
      .IACT_ADDR_ADDR     (9),
      .WGHT_DATA_ADDR     (192),
      .WGHT_ADDR_ADDR     (64),
      .PSUM_ADDR          (32),
      .TRANS_BITWIDTH_IACT(TRANS_BITWIDTH_IACT)
  ) old_pe (
      .clk_i(clk_i), .rst_ni(rst_ni), .iact_select_i(1'b0), .iact_data_i(iact_data_i), .iact_enable_i(iact_enable_i),
      .iact_ready_o(old_iact_ready), .wght_data_i(wght_data_i), .wght_enable_i(wght_enable_i),
      .wght_ready_o(old_wght_ready), .psum_data_i(psum_data_i), .psum_enable_i(psum_enable_i),
      .psum_ready_o(old_psum_ready), .psum_data_o(old_psum_data), .psum_enable_o(old_psum_enable),
      .psum_ready_i(psum_ready_i), .compute_i(compute_i), .enable_stream_i(enable_stream_i),
      .data_stream_i(data_stream_i), .iact_pass_data_i(8'd0), .iact_pass_enable_i(1'b0),
      .iact_pass_ready_o(old_pass_ready), .iact_pass_data_o(old_pass_data), .iact_pass_enable_o(old_pass_en),
      .iact_pass_ready_i(1'b0)
  );

  pe_b #(
      .PARALLEL_MACS      (2),
      .SPARSITY_EN        (SPARSITY_EN),
      .NUM_GLB_IACT       (1),
      .IS_TOPLEVEL        (0),
      .SERIAL             (1),
      .IACT_DATA_ADDR     (16),
      .IACT_ADDR_ADDR     (9),
      .WGHT_DATA_ADDR     (192),
      .WGHT_ADDR_ADDR     (64),
      .PSUM_ADDR          (32),
      .TRANS_BITWIDTH_IACT(TRANS_BITWIDTH_IACT)
  ) new_pe (
      .clk_i(clk_i), .rst_ni(rst_ni), .iact_select_i(1'b0), .iact_data_i(iact_data_i), .iact_enable_i(iact_enable_i),
      .iact_ready_o(new_iact_ready), .wght_data_i(wght_data_i), .wght_enable_i(wght_enable_i),
      .wght_ready_o(new_wght_ready), .psum_data_i(psum_data_i), .psum_enable_i(psum_enable_i),
      .psum_ready_o(new_psum_ready), .psum_data_o(new_psum_data), .psum_enable_o(new_psum_enable),
      .psum_ready_i(psum_ready_i), .compute_i(compute_i), .enable_stream_i(enable_stream_i),
      .data_stream_i(data_stream_i), .iact_pass_data_i(8'd0), .iact_pass_enable_i(1'b0),
      .iact_pass_ready_o(new_pass_ready), .iact_pass_data_o(new_pass_data), .iact_pass_enable_o(new_pass_en),
      .iact_pass_ready_i(1'b0)
  );

endmodule
