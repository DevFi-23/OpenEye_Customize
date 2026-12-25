// This file is part of the OpenEye project.
// © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
// SPDX-License-Identifier: SHL-2.1
// For more details, see the LICENSE file in the root directory of this project.

`timescale 1ns / 1ps

/// Module: pe_b
///
/// The processing element built from blocks (step S2.4 of the sparsity split, doc/experiments/2026-11-30_pe_b_interface.md,
/// doc/experiments/2026-12-01_s2_4_pe_b.md): pe_ctrl (pass control), pe_iact_unit (activations -> tokens),
/// pe_wght_unit (tokens -> MAC beats), pe_mac_unit (MACs, psums, read-out). Same parameters and ports as the former
/// PE.v (plus free_next_o, stage PA2 of P2); PE_cluster.v instantiates it by default (PE_MODULE macro). PE.v was removed on 2026-12-02 (step D,
/// doc/experiments/2026-12-02_pe_b_default.md; last version in commit cba1714); "PE.v" in the comments of the pe_*
/// files refers to that version.
///
/// Supported: SERIAL = 1 and USE_DSP = 0 (the FPGA build); (IACT_SPARSITY_EN, WGHT_SPARSITY_EN) = (1, 1), (0, 0),
/// since step S3 (doc/experiments/2026-12-02_s3_mixed.md) (1, 0): sparse activations with dense 8-bit weights, and
/// since 2026-12-05 (0, 1): dense activations with CSC weights (refused until then; it runs as the blocks are).
/// SPARSITY_RUNTIME_EN = 1 (doc/experiments/2026-12-05_runtime_sparsity.md): the two flags give the formats the PE
/// can read, and each layer's configuration stream can turn either one dense (pe_ctrl), so hardware built with (1, 1)
/// runs every layer in any of the four combinations, each as the build of that combination does.
/// SYSTOLIC_GEMM_EN keeps PE.v's pass-through ports but the MAC path does not take the streamed activation (the FPGA
/// flow never sets it).
module pe_b #(

    `ifdef USE_INTERNAL_PARAMS_PE
      parameter integer PARALLEL_MACS = 2,
      parameter integer SPARSITY_EN   = 1,
    `else
      `include "parameters_PE.vh"
    `endif
    parameter integer NUM_GLB_IACT       = 3,
    parameter integer DATA_PSUM_BITWIDTH = 20,
    /* verilator lint_off UNUSEDPARAM */
    parameter IS_TOPLEVEL = 1,          // PE.v: waveform dump when simulated alone; not used here
    /* verilator lint_on UNUSEDPARAM */
    parameter SERIAL      = 1,
    parameter integer USE_DSP          = 0,
    parameter integer SYSTOLIC_GEMM_EN = 0,
    parameter integer DATA_IACT_BITWIDTH     = 8,
    parameter integer DATA_WGHT_BITWIDTH     = 8,
    parameter integer DATA_IACT_OVERHEAD     = 4,
    parameter integer DATA_WGHT_IGNORE_ZEROS = 4,
    parameter integer IACT_DATA_ADDR = 16,
    parameter integer IACT_ADDR_ADDR = 9,
    parameter integer WGHT_DATA_ADDR = 96,
    parameter integer WGHT_ADDR_ADDR = 64,
    parameter integer PSUM_ADDR = 32,
    parameter integer TRANS_BITWIDTH_IACT = 24,
    parameter integer IACT_SPARSITY_EN = SPARSITY_EN,
    parameter integer WGHT_SPARSITY_EN = SPARSITY_EN,
    parameter integer SPARSITY_RUNTIME_EN = 0,
    parameter integer PASS_OVERLAP = 0,   // != 0: a pass is loaded while the previous one computes (1 iacts, 2 also weights)
    localparam integer WGHT_WORDWIDTH_SINGLE = (WGHT_SPARSITY_EN != 0) ? (DATA_WGHT_BITWIDTH + DATA_WGHT_IGNORE_ZEROS)
                                                                         : DATA_WGHT_BITWIDTH,
    localparam integer WGHT_DATA_DATA = WGHT_WORDWIDTH_SINGLE * PARALLEL_MACS,
    localparam integer TRANS_BITWIDTH_PSUM = DATA_PSUM_BITWIDTH
) (
    input                                             clk_i,
    input                                             rst_ni,
    input      [          $clog2(NUM_GLB_IACT+1)-1:0] iact_select_i,
    input      [TRANS_BITWIDTH_IACT*NUM_GLB_IACT-1:0] iact_data_i,
    input      [                    NUM_GLB_IACT-1:0] iact_enable_i,
    output     [                    NUM_GLB_IACT-1:0] iact_ready_o,
    input      [                  WGHT_DATA_DATA-1:0] wght_data_i,
    input                                             wght_enable_i,
    output                                            wght_ready_o,
    input      [             TRANS_BITWIDTH_PSUM-1:0] psum_data_i,
    input                                             psum_enable_i,
    output                                            psum_ready_o,
    output     [             TRANS_BITWIDTH_PSUM-1:0] psum_data_o,
    output                                            psum_enable_o,
    input                                             psum_ready_i,
    input                                             compute_i,
    input                                             enable_stream_i,
    input      [                                11:0] data_stream_i,
    input      [              DATA_IACT_BITWIDTH-1:0] iact_pass_data_i,
    input                                             iact_pass_enable_i,
    output                                            iact_pass_ready_o,
    output     [              DATA_IACT_BITWIDTH-1:0] iact_pass_data_o,
    output                                            iact_pass_enable_o,
    input                                             iact_pass_ready_i,
    output                                            free_next_o   // idle in the next cycle unless a pass starts (pe_ctrl.v)
);

  localparam integer FILTERS_M0_BITS = $clog2(WGHT_ADDR_ADDR + 1) + 1;
  localparam integer IACT_ADDR_DATA  = $clog2(IACT_DATA_ADDR);
  localparam integer PB              = $clog2(PSUM_ADDR);

  // ---------------------------------------------------------------------------------------------------------------
  // Build checks (elaboration stops on an unsupported combination)
  // ---------------------------------------------------------------------------------------------------------------
  generate
    if (SERIAL != 1) begin : gen_check_serial
      ERROR_pe_b_supports_SERIAL_1_only check_serial ();
    end
    if (USE_DSP != 0) begin : gen_check_dsp
      ERROR_pe_b_supports_USE_DSP_0_only check_dsp ();
    end
  endgenerate

  // ---------------------------------------------------------------------------------------------------------------
  // Activation source mux and the systolic pass-through ports (as PE.v)
  // ---------------------------------------------------------------------------------------------------------------
  wire [TRANS_BITWIDTH_IACT-1:0] iact_word;
  wire                           iact_word_en;
  wire                           iact_ready;

  mux_iact #(
      .WIDTH  (TRANS_BITWIDTH_IACT),
      .I_COUNT(NUM_GLB_IACT)
  ) iact_mux (
      .a_i  (iact_data_i),
      .b_i  (iact_enable_i),
      .c_i  (iact_ready),
      .sel_i(iact_select_i),
      .a_o  (iact_word),
      .b_o  (iact_word_en),
      .c_o  (iact_ready_o)
  );

  generate
    if (SYSTOLIC_GEMM_EN != 0) begin : gen_systolic_pass
      reg [DATA_IACT_BITWIDTH-1:0] pass_data_q;
      reg                          pass_en_q;
      always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
          pass_data_q <= {DATA_IACT_BITWIDTH{1'b0}};
          pass_en_q   <= 1'b0;
        end else begin
          pass_data_q <= iact_pass_data_i;
          pass_en_q   <= iact_pass_enable_i;
        end
      end
      assign iact_pass_data_o   = pass_data_q;
      assign iact_pass_enable_o = pass_en_q;
      assign iact_pass_ready_o  = 1'b1;
    end else begin : gen_no_systolic_pass
      assign iact_pass_data_o   = {DATA_IACT_BITWIDTH{1'b0}};
      assign iact_pass_enable_o = 1'b0;
      assign iact_pass_ready_o  = 1'b0;
      /* verilator lint_off UNUSEDSIGNAL */
      wire unused_pass = |{iact_pass_data_i, iact_pass_enable_i};
      /* verilator lint_on UNUSEDSIGNAL */
    end
  endgenerate
  /* verilator lint_off UNUSEDSIGNAL */
  wire unused_pass_ready = iact_pass_ready_i;
  /* verilator lint_on UNUSEDSIGNAL */

  // ---------------------------------------------------------------------------------------------------------------
  // Blocks
  // ---------------------------------------------------------------------------------------------------------------
  wire [FILTERS_M0_BITS-1:0] cfg_m0;
  wire [                3:0] cfg_c0;
  wire [ IACT_ADDR_DATA-1:0] cfg_iact_addr_max;
  wire [                3:0] cfg_x_line_rep;
  wire                       cfg_raw_wght;
  wire                       csc, iact_sparse;          // formats of the layer (pe_ctrl)
  wire                       load_clear, pass_start, run, clear_used, rd_en;
  wire                       psum_select;
  wire [                3:0] state_code;

  wire [$clog2(IACT_ADDR_ADDR+1)-1:0] iact_addr_words;
  wire [$clog2(IACT_DATA_ADDR+1)-1:0] iact_words;
  wire [$clog2(WGHT_ADDR_ADDR+1)-1:0] wght_addr_words;
  wire [  $clog2(WGHT_DATA_ADDR)-1:0] wght_words;

  wire                          tok_valid, tok_ready, tok_last;
  wire [DATA_IACT_BITWIDTH-1:0] tok_value;
  wire [DATA_IACT_OVERHEAD-1:0] tok_col;
  wire                          iact_busy;

  wire                                       beat_valid;
  wire [DATA_IACT_BITWIDTH-1:0]              beat_iact;
  wire [PARALLEL_MACS*DATA_WGHT_BITWIDTH-1:0] beat_wght;
  wire [PARALLEL_MACS*PB-1:0]                beat_addr;
  wire [PARALLEL_MACS-1:0]                   beat_lane_en;
  wire                                       last_beat, wght_done, wght_busy, mac_busy, read_last_word;

  pe_ctrl #(
      .CSC_TIMING     (WGHT_SPARSITY_EN),
      .IACT_SPARSE    (IACT_SPARSITY_EN),
      .SPARSITY_RUNTIME_EN(SPARSITY_RUNTIME_EN),
      .PASS_OVERLAP   (PASS_OVERLAP),
      .PARALLEL_MACS  (PARALLEL_MACS),
      .FILTERS_M0_BITS(FILTERS_M0_BITS),
      .IACT_ADDR_DATA (IACT_ADDR_DATA),
      .IACT_WORDS_W   ($clog2(IACT_DATA_ADDR+1)),
      .WGHT_WORDS_W   ($clog2(WGHT_DATA_ADDR))
  ) ctrl (
      .clk_i              (clk_i),
      .rst_ni             (rst_ni),
      .enable_stream_i    (enable_stream_i),
      .data_stream_i      (data_stream_i),
      .compute_i          (compute_i),
      .iact_arrives_i     (iact_word_en),
      .wght_enable_i      (wght_enable_i),
      .cfg_m0_o           (cfg_m0),
      .cfg_c0_o           (cfg_c0),
      .cfg_iact_addr_max_o(cfg_iact_addr_max),
      .cfg_x_line_rep_o   (cfg_x_line_rep),
      .cfg_raw_wght_o     (cfg_raw_wght),
      .csc_o              (csc),
      .iact_sparse_o      (iact_sparse),
      .iact_words_i       (iact_words),
      .wght_words_i       (wght_words),
      .load_clear_o       (load_clear),
      .pass_start_o       (pass_start),
      .run_o              (run),
      .last_beat_i        (last_beat),
      .read_last_word_i   (read_last_word),
      .wght_done_i        (wght_done),
      .clear_used_o       (clear_used),
      .rd_en_o            (rd_en),
      .iact_ready_o       (iact_ready),
      .wght_ready_o       (wght_ready_o),
      .psum_select_o      (psum_select),
      .psum_enable_i      (psum_enable_i),
      .free_next_o        (free_next_o),
      .state_o            (state_code)
  );

  pe_iact_unit #(
      .TRANS_BITWIDTH_IACT(TRANS_BITWIDTH_IACT),
      .IACT_SPARSITY_EN   (IACT_SPARSITY_EN),
      .DATA_IACT_BITWIDTH (DATA_IACT_BITWIDTH),
      .DATA_IACT_OVERHEAD (DATA_IACT_OVERHEAD),
      .IACT_DATA_ADDR     (IACT_DATA_ADDR),
      .IACT_ADDR_ADDR     (IACT_ADDR_ADDR),
      .PASS_OVERLAP       (PASS_OVERLAP)
  ) iact_unit (
      .clk_i              (clk_i),
      .rst_ni             (rst_ni),
      .load_data_i        (iact_word),
      .load_enable_i      (iact_word_en),
      .load_clear_i       (load_clear),
      .cfg_c0_i           (cfg_c0),
      .cfg_iact_addr_max_i(cfg_iact_addr_max),
      .cfg_x_line_rep_i   (cfg_x_line_rep),
      .sparse_i           (iact_sparse),
      .addr_words_o       (iact_addr_words),
      .data_words_o       (iact_words),
      .pass_start_i       (pass_start),
      .busy_o             (iact_busy),
      .tok_valid_o        (tok_valid),
      .tok_ready_i        (tok_ready),
      .tok_value_o        (tok_value),
      .tok_col_o          (tok_col),
      .tok_last_o         (tok_last)
  );

  pe_wght_unit #(
      .PARALLEL_MACS         (PARALLEL_MACS),
      .WGHT_SPARSITY_EN      (WGHT_SPARSITY_EN),
      .IACT_SPARSITY_EN      (IACT_SPARSITY_EN),
      .DATA_IACT_BITWIDTH    (DATA_IACT_BITWIDTH),
      .DATA_IACT_OVERHEAD    (DATA_IACT_OVERHEAD),
      .DATA_WGHT_BITWIDTH    (DATA_WGHT_BITWIDTH),
      .DATA_WGHT_IGNORE_ZEROS(DATA_WGHT_IGNORE_ZEROS),
      .WGHT_DATA_ADDR        (WGHT_DATA_ADDR),
      .WGHT_ADDR_ADDR        (WGHT_ADDR_ADDR),
      .PSUM_ADDR             (PSUM_ADDR),
      .PASS_OVERLAP          (PASS_OVERLAP)
  ) wght_unit (
      .clk_i         (clk_i),
      .rst_ni        (rst_ni),
      .load_data_i   (wght_data_i),
      .load_enable_i (wght_enable_i),
      .load_clear_i  (load_clear),
      .cfg_m0_i      (cfg_m0),
      .cfg_raw_wght_i(cfg_raw_wght),
      .csc_i         (csc),
      .iact_sparse_i (iact_sparse),
      .addr_words_o  (wght_addr_words),
      .data_words_o  (wght_words),
      .pass_start_i  (pass_start),
      .run_i         (run),
      .busy_o        (wght_busy),
      .done_o        (wght_done),
      .tok_valid_i   (tok_valid),
      .tok_ready_o   (tok_ready),
      .tok_value_i   (tok_value),
      .tok_col_i     (tok_col),
      .tok_last_i    (tok_last),
      .beat_valid_o  (beat_valid),
      .beat_iact_o   (beat_iact),
      .beat_wght_o   (beat_wght),
      .beat_addr_o   (beat_addr),
      .beat_lane_en_o(beat_lane_en),
      .last_beat_o   (last_beat),
      .read_last_word_o(read_last_word)
  );

  pe_mac_unit #(
      .PARALLEL_MACS     (PARALLEL_MACS),
      .DATA_IACT_BITWIDTH(DATA_IACT_BITWIDTH),
      .DATA_WGHT_BITWIDTH(DATA_WGHT_BITWIDTH),
      .DATA_PSUM_BITWIDTH(DATA_PSUM_BITWIDTH),
      .PSUM_ADDR         (PSUM_ADDR)
  ) mac_unit (
      .clk_i         (clk_i),
      .rst_ni        (rst_ni),
      .clear_i       (clear_used),
      .beat_valid_i  (beat_valid),
      .beat_iact_i   (beat_iact),
      .beat_wght_i   (beat_wght),
      .beat_addr_i   (beat_addr),
      .beat_lane_en_i(beat_lane_en),
      .busy_o        (mac_busy),
      .rd_en_i       (rd_en),
      .psum_data_i   (psum_data_i),
      .psum_enable_i (psum_enable_i),
      .psum_ready_i  (psum_ready_i),
      .psum_data_o   (psum_data_o),
      .psum_enable_o (psum_enable_o)
  );

  assign psum_ready_o = psum_ready_i & psum_select;

  // ---------------------------------------------------------------------------------------------------------------
  // Signals that the testbench monitors read under PE.v's names (and IACT_DATA_DATA, the iact data SPad word width
  // that test/cocotb_PE/PE_tb.py reads; no hardware)
  // ---------------------------------------------------------------------------------------------------------------
  /* verilator lint_off UNUSEDPARAM */
  localparam integer IACT_DATA_DATA = DATA_IACT_BITWIDTH + ((IACT_SPARSITY_EN != 0) ? DATA_IACT_OVERHEAD : 0);
  /* verilator lint_on UNUSEDPARAM */
  wire [3:0] current_state_computing = state_code;
  wire       values_valid            = beat_valid;
  wire       data_set                = ctrl.data_set;
  wire [$clog2(IACT_DATA_ADDR+1)-1:0] second_spad_words_iact = iact_words;
  wire [  $clog2(WGHT_DATA_ADDR)-1:0] second_spad_words_wght = wght_words;
  /* verilator lint_off UNUSEDSIGNAL */
  wire unused_obs = |{current_state_computing, values_valid, data_set, second_spad_words_iact, second_spad_words_wght,
                      iact_addr_words, wght_addr_words, iact_busy, wght_busy, mac_busy};
  /* verilator lint_on UNUSEDSIGNAL */

endmodule
