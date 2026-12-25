// This file is part of the OpenEye project.
// SPDX-License-Identifier: SHL-2.1
//
// Bench of the whole PE pe_b (step D, doc/experiments/2026-12-02_pe_b_default.md; replaces the side-by-side bench
// tb_pe_equiv.v of step S2.4, which needed PE.v): one iact source, PARALLEL_MACS 2, the SPad sizes of the FPGA build.
// pe_b_tb.py drives it as a cluster does and checks every read-out word against a Python model of the psums.
`timescale 1ns / 1ps

module tb_pe_b #(
    parameter integer IACT_SPARSITY_EN    = 1,
    parameter integer WGHT_SPARSITY_EN    = 1,
    parameter integer TRANS_BITWIDTH_IACT = 24,
    parameter integer SPARSITY_RUNTIME_EN = 0,
    parameter integer PASS_OVERLAP        = 0,
    localparam integer WGHT_DATA_DATA     = 2 * ((WGHT_SPARSITY_EN != 0) ? 12 : 8)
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
    output                           iact_ready,
    output                           wght_ready,
    output                           psum_ready,
    output [                   19:0] psum_data,
    output                           psum_enable,
    output                           free_next
);

  /* verilator lint_off UNUSEDSIGNAL */
  wire [7:0] pass_data;
  wire       pass_en, pass_ready;
  /* verilator lint_on UNUSEDSIGNAL */

  pe_b #(
      .PARALLEL_MACS      (2),
      .SPARSITY_EN        (IACT_SPARSITY_EN),
      .IACT_SPARSITY_EN   (IACT_SPARSITY_EN),
      .WGHT_SPARSITY_EN   (WGHT_SPARSITY_EN),
      .SPARSITY_RUNTIME_EN(SPARSITY_RUNTIME_EN),
      .PASS_OVERLAP       (PASS_OVERLAP),
      .NUM_GLB_IACT       (1),
      .IS_TOPLEVEL        (0),
      .SERIAL             (1),
      .IACT_DATA_ADDR     (16),
      .IACT_ADDR_ADDR     (9),
      .WGHT_DATA_ADDR     (192),
      .WGHT_ADDR_ADDR     (64),
      .PSUM_ADDR          (32),
      .TRANS_BITWIDTH_IACT(TRANS_BITWIDTH_IACT)
  ) pe (
      .clk_i(clk_i), .rst_ni(rst_ni), .iact_select_i(1'b0), .iact_data_i(iact_data_i), .iact_enable_i(iact_enable_i),
      .iact_ready_o(iact_ready), .wght_data_i(wght_data_i), .wght_enable_i(wght_enable_i),
      .wght_ready_o(wght_ready), .psum_data_i(psum_data_i), .psum_enable_i(psum_enable_i),
      .psum_ready_o(psum_ready), .psum_data_o(psum_data), .psum_enable_o(psum_enable),
      .psum_ready_i(psum_ready_i), .compute_i(compute_i), .enable_stream_i(enable_stream_i),
      .data_stream_i(data_stream_i), .iact_pass_data_i(8'd0), .iact_pass_enable_i(1'b0),
      .iact_pass_ready_o(pass_ready), .iact_pass_data_o(pass_data), .iact_pass_enable_o(pass_en),
      .iact_pass_ready_i(1'b0), .free_next_o(free_next)
  );

endmodule
