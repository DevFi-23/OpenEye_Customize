// This file is part of the OpenEye project.
// © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
// SPDX-License-Identifier: SHL-2.1

`timescale 1ns / 1ps

/// Module: psum_pipeline
///
/// Extracted partial-sum FSM for OpenEye_FPGA. It owns the PSUM sequencing,
/// maintains the psum staging-buffer address and control signals, and drives
/// the DMA output / quantization write-back paths.
module psum_pipeline #(
    parameter CLUSTER_ROWS = 2,
    parameter CLUSTER_COLUMNS = 2,
    parameter NUM_GLB_IACT = 3,
    parameter NUM_GLB_PSUM = 4,
    parameter NUM_GLB_WGHT = 3,
    parameter CLUSTERS = CLUSTER_COLUMNS * CLUSTER_ROWS,
    parameter PARALLEL_MACS = 2,
    parameter TRANS_WORDS = 8,
    parameter TRANS_BITWIDTH_PSUM = 32,
    parameter BUFFER_WIDTH = 10,
    parameter DMA_BITWIDTH = 64,
    parameter ROUTER_MODES_PSUM = 3,
    parameter QUANT_AMOUNT = 32,
    parameter DATA_PSUM_BITWIDTH = 32,
    parameter PSUM_PER_PE = 32,
    parameter PSUM_CYCLES_ONE_WORD_ALL_CELLS = 2,
    parameter PSUM_OUTPUT_WORDS = 2,
    // 1: a Conv layer may send its bias once per filter (status bit bias_per_filter); the psum buffer is then
    // rewritten from a bias table while the main FSM goes on (doc/experiments/2026-11-17_bias_per_filter.md).
    // 0: only the old per-output bias stream, no table (the hardware of before 2026-11-17). Default 1 since 2026-11-17.
    parameter BIAS_PER_FILTER_EN = 1,
    // Width of iact_channel_max_cycles and of its counter (OpenEye_FPGA.v CHANNEL_CYCLE_WIDTH): 8 bits before
    // 2026-12-06, so pooling with 256 or more channels counted wrong (doc/experiments/2026-12-06_vgg16_blockers.md B4)
    parameter CHANNEL_CYCLE_WIDTH = 10
) (
    input wire clk_i,
    input wire rst_n,

    input wire [DMA_BITWIDTH-1:0] data_dma_i_reg,
    input wire [TRANS_BITWIDTH_PSUM*CLUSTERS*NUM_GLB_PSUM-1:0] psum_buffer_data_r,
    input wire enable_dma_i_reg,
    input wire ready_dma_i,

    input wire [CLUSTERS*NUM_GLB_PSUM-1:0] psum_ready_o_reg,
    input wire [TRANS_BITWIDTH_PSUM*CLUSTERS*NUM_GLB_PSUM-1:0] psum_data_o_w,
    input wire [CLUSTERS*NUM_GLB_PSUM-1:0] psum_enable_o,
    input wire [ROUTER_MODES_PSUM*CLUSTERS*NUM_GLB_PSUM-1:0] router_mode_psum,
    input wire [CLUSTERS*NUM_GLB_WGHT-1:0] wght_enable_i_reg,
    input wire [CLUSTERS*NUM_GLB_IACT-1:0] iact_enable_i_oep_w,
    input wire compute_reg,
    input wire status_reg_enable_reg,
    // Overlapped passes (OpenEye_FPGA.v PASS_OVERLAP): overlap_layer marks such a layer, pass_start comes two cycles
    // after the PEs' compute pulse. Both 0 in every other layer.
    input wire overlap_layer,
    input wire pass_start,
    input wire [3:0] fsm_current_state,

    input wire [11:0] psum_size_x,
    input wire [7:0] psum_size_y,
    input wire [7:0] iact_x_line_repetitions,
    input wire [4:0] kernels_per_calc,
    input wire [7:0] needed_wght_cycles,
    input wire [$clog2(CLUSTER_ROWS+1)-1:0] needed_y_cls_reg,
    input wire [7:0] needed_psum_storage_cycles_reg,
    input wire [CHANNEL_CYCLE_WIDTH-1:0] iact_channel_max_cycles,
    input wire [3:0] iact_channels_per_pe_next_layer,
    input wire [5:0] filters,
    input wire [11:0] psum_x_with_add_up,
    input wire [15:0] psum_x_all_cluster,
    input wire [3:0] iteration_for_kernels,
    input wire [17:0] needed_cycles,
    input wire [15:0] trans_cycles_psum,
    input wire [7:0] iact_size_y,
    input wire [11:0] iact_size_x,
    input wire       fully_connected_layer,
    input wire       store_in_psum,
    input wire       send_data_out,
    // Bias per filter: GET_BIAS receives ceil(filters / PSUM_OUTPUT_WORDS) words of biases (filter f at slot
    // f % PSUM_OUTPUT_WORDS of word f / PSUM_OUTPUT_WORDS) instead of the whole map; bias_groups = filters of the
    // layer / kernels_per_calc, the psum buffer addresses of one output row.
    input wire        bias_per_filter,
    input wire [10:0] bias_groups,

    input wire [8*QUANT_AMOUNT-1:0] quant_offset_flat,
    input wire [7*QUANT_AMOUNT-1:0] quant_exp_flat,
    input wire [25*QUANT_AMOUNT-1:0] quant_mant_flat,
    // Lower saturation bound of the quantizers + 128 (register quant_clamp_low):
    // 0 -> -128 (plain int8 saturation), 128 -> 0 (ReLU with zero point 0).
    input wire [7:0] quant_clamp_low,
    // Activation of the layer (doc/experiments/2026-11-02_activation_rtl_design.md): mode 0 clamp only
    // (none / ReLU through quant_clamp_low), 1 Leaky ReLU (act_neg_mant / act_neg_shift for negative
    // sums), 2 table (activation_table after the quantizer of every write-back lane); act_round rounds
    // half up instead of the floor. The table is written from data_dma_i_reg in GET_ACTIVATION.
    input wire [1:0] act_mode,
    input wire       act_round,
    input wire [7:0] act_neg_mant,
    input wire [6:0] act_neg_shift,
    input wire       act_table_we,
    input wire [$clog2(2048 / DMA_BITWIDTH)-1:0] act_table_addr,   // table word, 256 entries x 8 bit
    input wire [ 16:0] fsm_psum_limit,
    input wire [ 15:0] output_words,
    input wire [  3:0] psum_cluster_limit_0,
    input wire [  3:0] psum_cluster_limit_1,
    input wire [  3:0] psum_cluster_limit_2,
    input wire [  3:0] psum_cluster_limit_3,
    input wire [  3:0] psum_cluster_inc_0,
    input wire [  3:0] psum_cluster_inc_1,
    input wire [  3:0] psum_cluster_inc_2,
    input wire [  3:0] psum_cluster_inc_3,
    input wire [8-1:0] psum_cycle_loop_limit_0,
    input wire [8-1:0] psum_cycle_loop_limit_1,
    input wire [8-1:0] psum_cycle_loop_limit_2,
    input wire [8-1:0] psum_cycle_loop_limit_3,
    input wire [8-1:0] psum_cycle_loop_limit_4,
    input wire [8-1:0] psum_cycle_addr_inc_0,
    input wire [8-1:0] psum_cycle_addr_inc_1,
    input wire [8-1:0] psum_cycle_addr_inc_2,
    input wire [8-1:0] psum_cycle_addr_inc_3,
    input wire [8-1:0] psum_cycle_addr_inc_4,

    output reg [(CLUSTERS*(NUM_GLB_PSUM+1)/2)-1:0] psum_buffer_en_r,
    output reg [(CLUSTERS*(NUM_GLB_PSUM+1)/2)-1:0] psum_buffer_en_w,
    output     [(BUFFER_WIDTH*CLUSTERS*((NUM_GLB_PSUM+1)/2))-1:0] psum_buffer_addr,
    output reg [TRANS_BITWIDTH_PSUM*CLUSTERS*NUM_GLB_PSUM-1:0] psum_buffer_data_w,
    output reg [TRANS_BITWIDTH_PSUM*CLUSTERS*NUM_GLB_PSUM-1:0] psum_data_i_reg,
    output reg [CLUSTERS*NUM_GLB_PSUM-1:0] psum_enable_i_reg,
    output reg [CLUSTERS*NUM_GLB_PSUM-1:0] psum_ready_i_reg,
    output     [8*TRANS_WORDS-1:0] quantized_value_flat,
    output reg [DMA_BITWIDTH-1:0] data_dma_o,
    output reg enable_dma_o,
    output reg last_data_o,
    output reg [3:0] fsm_psum_last_state,
    output reg [3:0] fsm_psum_current_state,
    output reg [15:0] fsm_psum_cycle,
    output reg psum_transmitted,
    output reg psum_router_set_reg,
    output reg start_new_cycle,
    output reg [BUFFER_WIDTH-1:0] psum_cnt,
    output reg [7:0] current_filter
);

  localparam PSUM_IDLE                 = 0;
  localparam WAIT_TO_SEND_READY_SIGNAL = 1;
  localparam CALCULATE_PSUM            = 2;
  localparam PSUM_GET_RESULTS          = 3;
  localparam WAIT_FOR_SENDING_RESULTS  = 4;
  localparam PSUM_SEND_RESULTS         = 5;
  localparam SEND_PSUM_TO_IACT         = 6;

  localparam GET_PARAMETERS =  4'd1;
  localparam GET_BIAS = 4'd5;

  localparam PSUM_CLSUTER_SELECT_WIDTH = CLUSTERS == 1 ? 1 : $clog2(CLUSTERS);
  // Match the activation packer's active lanes, independently of how many
  // quantization units were instantiated.
  localparam WRITEBACK_WORDS = TRANS_WORDS < NUM_GLB_PSUM ? TRANS_WORDS : NUM_GLB_PSUM;

  reg [7:0] storage_cycles;
  reg [4:0] psum_select_cnt_0;
  reg [4:0] psum_select_cnt_1;
  reg [4:0] psum_select_cnt_2;
  reg [4:0] psum_select_cnt_3;
  reg [15:0] psum_cycle_loop_cnt_0;
  reg [7:0] psum_cycle_loop_cnt_1;
  reg [7:0] psum_cycle_loop_cnt_2;
  reg [7:0] psum_cycle_loop_cnt_3;
  reg [7:0] psum_cycle_loop_cnt_4;
  reg [3:0] sending_cluster_rows;
  reg [3:0]  psum_cluster_select_0;
  reg [3:0]  psum_cluster_select_1;
  reg [3:0]  psum_cluster_select_2;
  reg [3:0]  psum_cluster_select_3;
  reg [11:0] psum_cycle_addr_0;
  reg [11:0] psum_cycle_addr_1;
  reg [11:0] psum_cycle_addr_2;
  reg [11:0] psum_cycle_addr_3;
  reg [11:0] psum_cycle_addr_4;
  reg [CHANNEL_CYCLE_WIDTH-1:0] iact_channel_counter_reg;
  reg [17:0] finished_cycles_psum;
  reg [BUFFER_WIDTH-1:0] psum_buffer_addr_storage;
  reg [BUFFER_WIDTH-1:0] psum_buffer_addr_array [CLUSTER_COLUMNS-1:0][CLUSTER_ROWS-1:0][((NUM_GLB_PSUM+1)/2)-1:0];
  reg [CLUSTER_COLUMNS-1:0][CLUSTER_ROWS-1:0][((NUM_GLB_PSUM+1)/2)-1:0] psum_buffer_en_w_int;
  reg [CLUSTER_COLUMNS-1:0][CLUSTER_ROWS-1:0][((NUM_GLB_PSUM+1)/2)-1:0] psum_buffer_en_r_int;
  reg [1:0] fsm_x_cl_psum;
  reg [7:0] fsm_y_cl_psum;
  reg [PSUM_CLSUTER_SELECT_WIDTH-1:0] psum_cluster_select;
  reg [3:0] fsm_psum_r;
  reg [3:0] fsm_psum_r_q;
  reg [7:0] fsm_x_cl_psum_reg;
  reg [7:0] fsm_y_cl_psum_reg;
  reg [DMA_BITWIDTH-1:0] data_dma_o_q1;
  reg [DMA_BITWIDTH-1:0] data_dma_o_q2;
  reg [2:0] data_dma_o_counter;
  // CALCULATE_PSUM: sticky flag, set in the first cycle every chain-start PE reports
  // psum_ready (results_ready_calc below). PSUM_GET_RESULTS: held at 1. Written with
  // non-blocking assignments only (bug #14, see all_psum_ready / all_psum_enable).
  reg results_ready;
  reg [7:0] psum_cycle_loop_limit;
  reg [7:0] psum_cycle_count;
  reg [7:0] psum_cycle_loop_cnt;
  wire [13:0] calc_filters_wght = filters * needed_wght_cycles;
  wire [6:0] current_shift;
  wire [8-1:0] quant_offset[QUANT_AMOUNT-1:0];
  wire [7-1:0] quant_exp[QUANT_AMOUNT-1:0];
  wire [25-1:0] quant_mant[QUANT_AMOUNT-1:0];
  reg [TRANS_BITWIDTH_PSUM-1:0] pre_quantized_value[TRANS_WORDS-1:0];
  wire [TRANS_BITWIDTH_PSUM*TRANS_WORDS-1:0] pre_quantized_value_flat;
  wire [8-1:0] quant_result[TRANS_WORDS-1:0];
  wire [8-1:0] quant_unit_out[TRANS_WORDS-1:0];   // quantizer outputs, before the table
  // Read-out registers: the psum bus, or CLUSTER_COLUMNS DMA words when that is wider. A fully-connected layer puts
  // cluster column cc's result at bit cc*DMA_BITWIDTH (psum_readout_src below); with the bus width alone (80 bits at
  // CLUSTER_ROWS 1, NUM_GLB_PSUM 2) column 1's result did not fit and was read out as 0 (bug #36,
  // doc/experiments/2026-11-03_table3_cr1.md). Every other configuration keeps the old width.
  localparam PSUM_BUS_WIDTH = TRANS_BITWIDTH_PSUM*CLUSTERS*NUM_GLB_PSUM;
  localparam READOUT_WIDTH  = (CLUSTER_COLUMNS*DMA_BITWIDTH > PSUM_BUS_WIDTH) ? CLUSTER_COLUMNS*DMA_BITWIDTH : PSUM_BUS_WIDTH;
  reg [READOUT_WIDTH-1:0] psum_buffer_data_temp_reg;
  // Convolution emits PSUM_OUTPUT_WORDS tightly packed accumulator values
  // per DMA beat, with unused high DMA bits zero. Advancing by DMA_BITWIDTH
  // drops bits whenever the accumulator width is less than a DMA slot.
  localparam CONV_DMA_PAYLOAD_WIDTH = PSUM_OUTPUT_WORDS * TRANS_BITWIDTH_PSUM;
  localparam CONV_BIAS_CYCLES = (CLUSTERS * NUM_GLB_PSUM + PSUM_OUTPUT_WORDS - 1) / PSUM_OUTPUT_WORDS;

  // ---------------------------------------------------------------------------------------------------------------
  // Bias per filter (BIAS_PER_FILTER_EN, doc/experiments/2026-11-17_bias_per_filter.md).
  // The old Conv stream sends, for every x pass and output row, the words of every filter group: for a group of
  // kernels_per_calc filters f0 .. f0+k-1, filter f0+k-1 first, each filter in CONV_BIAS_CYCLES / k words that carry
  // its bias in each of the PSUM_OUTPUT_WORDS slots; GET_BIAS shifts CONV_BIAS_CYCLES words into one buffer address.
  // So the address of (x pass, row, group g) always holds the same word, built from the biases of group g only.
  // With bias_per_filter, GET_BIAS stores the biases in bias_table, then the rewrite below builds the word of group g
  // with the same shifts (one per cycle, the table in place of the DMA) and writes it to the group's addresses,
  // g, g + groups, g + 2 groups, ... (rows x x passes of them), one address per cycle: the buffer ends up exactly as
  // after the old stream. It runs in PSUM_IDLE while the main FSM goes on (GET_QUANTIZE ... the weight send);
  // a compute start that arrives before it ends is held in compute_pending.
  // ---------------------------------------------------------------------------------------------------------------
  localparam BIAS_TABLE_ROWS = (QUANT_AMOUNT + PSUM_OUTPUT_WORDS - 1) / PSUM_OUTPUT_WORDS;
  localparam BIAS_ROW_WIDTH  = BIAS_TABLE_ROWS > 1 ? $clog2(BIAS_TABLE_ROWS) : 1;
  localparam BIAS_FILTER_WIDTH = 12;                 // filter index (QUANT_AMOUNT <= 2048 entries)
  wire bias_mode = (BIAS_PER_FILTER_EN == 1) & bias_per_filter & !fully_connected_layer;
  reg                          bias_regen;           // rewriting the psum buffer from bias_table
  reg                          bias_writing;         // 0: shifting the group word together, 1: writing it
  reg                          compute_pending;      // compute_reg seen during the rewrite
  reg [10:0]                   bias_group;           // group being written
  reg [BIAS_FILTER_WIDTH-1:0]  bias_filter;          // filter whose bias is shifted in this cycle
  reg [4:0]                    bias_q;               // filters of the group still to come after bias_filter
  reg [7:0]                    bias_rep;             // words of bias_filter shifted in so far
  reg [7:0]                    bias_block_len;       // words per filter: CONV_BIAS_CYCLES / kernels_per_calc
  reg [7:0]                    bias_row;             // output row of the address being written
  reg [7:0]                    bias_xrep;            // x pass of the address being written
  reg [BUFFER_WIDTH-1:0]       bias_addr;            // address being written
  wire [TRANS_BITWIDTH_PSUM-1:0] bias_value;         // bias_table entry of bias_filter
  wire [4:0] bias_kernels = (kernels_per_calc == 5'd0) ? 5'd1 : kernels_per_calc;
  generate
    if (BIAS_PER_FILTER_EN == 1) begin : gen_bias_table
      // One DMA word per row (LUTRAM: one write port, read without a clock).
      reg  [PSUM_OUTPUT_WORDS*TRANS_BITWIDTH_PSUM-1:0] bias_table [0:BIAS_TABLE_ROWS-1];
      wire [BIAS_ROW_WIDTH-1:0]    bias_row_index = BIAS_ROW_WIDTH'(bias_filter / BIAS_FILTER_WIDTH'(PSUM_OUTPUT_WORDS));
      wire [BIAS_FILTER_WIDTH-1:0] bias_slot      = bias_filter % BIAS_FILTER_WIDTH'(PSUM_OUTPUT_WORDS);
      wire [PSUM_OUTPUT_WORDS*TRANS_BITWIDTH_PSUM-1:0] bias_row_data = bias_table[bias_row_index];
      always @(posedge clk_i) begin
        if ((fsm_current_state == GET_BIAS) & enable_dma_i_reg & bias_mode) begin
          bias_table[fsm_psum_cycle[BIAS_ROW_WIDTH-1:0]] <= data_dma_i_reg[0+:PSUM_OUTPUT_WORDS*TRANS_BITWIDTH_PSUM];
        end
      end
      assign bias_value = bias_row_data[bias_slot*TRANS_BITWIDTH_PSUM+:TRANS_BITWIDTH_PSUM];
    end else begin : gen_no_bias_table
      assign bias_value = {TRANS_BITWIDTH_PSUM{1'b0}};
    end
  endgenerate

  wire [DMA_BITWIDTH-1:0] psum_dma_word = fully_connected_layer ?
      psum_buffer_data_temp_reg[0+:DMA_BITWIDTH] :
      {{(DMA_BITWIDTH-CONV_DMA_PAYLOAD_WIDTH){1'b0}},
       psum_buffer_data_temp_reg[0+:CONV_DMA_PAYLOAD_WIDTH]};

  // Read-out source for PSUM_SEND_RESULTS. A fully-connected layer leaves one
  // result per cluster column per buffer address, in GLB 0 of cluster row 0
  // (the same slots the FC branch of SEND_PSUM_TO_IACT reads), and the FC
  // branch below steps fsm_x_cl_psum once per DMA word. So DMA word cc must
  // carry cluster column cc's GLB-0 psum. Shifting the raw buffer bus
  // instead emitted cluster (0,0)'s unused GLB 2/3 slot as every second word
  // and never reached cluster column 1.
  reg [READOUT_WIDTH-1:0] psum_readout_src;
  integer cc_fc;
  always @(*) begin
    psum_readout_src = 0;
    psum_readout_src[PSUM_BUS_WIDTH-1:0] = psum_buffer_data_r;
    if (fully_connected_layer) begin
      psum_readout_src = 0;
      for (cc_fc = 0; cc_fc < CLUSTER_COLUMNS; cc_fc = cc_fc + 1) begin
        if (cc_fc*DMA_BITWIDTH + TRANS_BITWIDTH_PSUM <= READOUT_WIDTH) begin
          psum_readout_src[cc_fc*DMA_BITWIDTH+:TRANS_BITWIDTH_PSUM] =
            psum_buffer_data_r[cc_fc*TRANS_BITWIDTH_PSUM*NUM_GLB_PSUM+:TRANS_BITWIDTH_PSUM];
        end
      end
    end
  end

  // Handshake of the psum chains: only the PE at the start of a chain counts
  // (router_mode_psum bit 2, or every PE when CLUSTER_ROWS == 1). These AND
  // terms used to be accumulated with blocking assignments into the
  // results_ready register inside the FSM block, which also gets non-blocking
  // assignments. Simulation and Vivado let the non-blocking write win, Yosys
  // lets the later blocking write win (its netlist hangs in PSUM_GET_RESULTS)
  // and Verilator rejects it (BLKANDNBLK). Bug #14, doc/experiments/2026-10-16_bug14_results_ready.md.
  localparam PSUM_GLB_PAIRS = (NUM_GLB_PSUM+1)/2;
  wire [CLUSTERS*PSUM_GLB_PAIRS-1:0] chain_ready_terms;
  wire [CLUSTERS*PSUM_GLB_PAIRS-1:0] chain_enable_terms;
  genvar rr_cc, rr_cr, rr_g;
  generate
    for (rr_cc = 0; rr_cc < CLUSTER_COLUMNS; rr_cc = rr_cc + 1) begin : gen_rr_cc
      for (rr_cr = 0; rr_cr < CLUSTER_ROWS; rr_cr = rr_cr + 1) begin : gen_rr_cr
        for (rr_g = 0; rr_g < PSUM_GLB_PAIRS; rr_g = rr_g + 1) begin : gen_rr_g
          localparam integer TERM = (rr_cc*CLUSTER_ROWS + rr_cr)*PSUM_GLB_PAIRS + rr_g;
          localparam integer GLB  = rr_cc*NUM_GLB_PSUM + rr_cr*CLUSTER_COLUMNS*NUM_GLB_PSUM + rr_g*2;
          localparam integer MODE = rr_cc*NUM_GLB_PSUM*ROUTER_MODES_PSUM + rr_cr*CLUSTER_COLUMNS*NUM_GLB_PSUM*ROUTER_MODES_PSUM
                                  + rr_g*ROUTER_MODES_PSUM*2 + 2;
          wire not_chain_start = (router_mode_psum[MODE] == 0) & (CLUSTER_ROWS != 1);
          // At CLUSTER_ROWS == 1 every PE column starts a chain, the odd GLB of a pair too. Waiting for the even
          // one only let the collection start while the odd column still computed; when it finished 3 or more
          // cycles late, its PE rows handed their psums up out of step and one output pixel came out wrong
          // (bug #28, data dependent through zero skipping; doc/experiments/2026-11-03_table3_cr1.md).
          if ((CLUSTER_ROWS == 1) && (rr_g*2 + 1 < NUM_GLB_PSUM)) begin : gen_pair_ready
            assign chain_ready_terms[TERM] = psum_ready_o_reg[GLB] & psum_ready_o_reg[GLB+1];
          end else if (rr_g*2 + 1 < NUM_GLB_PSUM) begin : gen_pair_ready_rows
            // The same at CLUSTER_ROWS >= 2 when the odd GLB starts a chain too (its own router_mode_psum bit 2):
            // at CR 2 X 2 every GLB does, and an odd column that finished late was collected out of step, one pixel
            // wrong in many filters (bug #49, data dependent through zero skipping, Table 2 network with ReLU;
            // doc/experiments/2026-11-17_bug49.md).
            wire not_chain_start_odd = (router_mode_psum[MODE + ROUTER_MODES_PSUM] == 0);
            assign chain_ready_terms[TERM] = (psum_ready_o_reg[GLB] | not_chain_start) &
                                             (psum_ready_o_reg[GLB+1] | not_chain_start_odd);
          end else begin : gen_even_ready
            assign chain_ready_terms[TERM] = psum_ready_o_reg[GLB] | not_chain_start;
          end
          assign chain_enable_terms[TERM] = psum_enable_o[GLB]    | not_chain_start;
        end
      end
    end
  endgenerate
  wire all_psum_ready  = &chain_ready_terms;   // CALCULATE_PSUM: every chain start reports psum_ready
  wire all_psum_enable = &chain_enable_terms;  // PSUM_GET_RESULTS: every chain start streams a result
  // Next value of the sticky CALCULATE_PSUM flag, also used in the cycle it is set.
  wire results_ready_calc = results_ready | ((psum_ready_i_reg != 0) & all_psum_ready);

  // Overlapped passes: WAIT_TO_SEND_READY_SIGNAL cannot count quiet send lines (the activations of the next pass are on
  // them), so it waits until PASS_TO_CALC cycles after the compute pulse of the pass whose results are read next. That
  // is the distance of the original flow (one cluster row per kernel); by then the PEs' psum ready of the previous pass
  // is gone. pass_start comes in cycle 2 after the pulse, pass_cnt is 1 in cycle 3, CALCULATE_PSUM begins in PASS_TO_CALC.
  localparam [3:0] PASS_TO_CALC = 4'd14;
  reg              pass_seen;       // a pass has started whose results have not been asked for
  reg  [3:0]       pass_cnt;
  wire             pass_running = pass_seen & (pass_cnt == PASS_TO_CALC - 4'd3);
  always @(posedge clk_i, negedge rst_n) begin
    if (!rst_n) begin
      pass_seen <= 0;
      pass_cnt  <= 0;
    end else begin
      if (pass_start) begin
        pass_seen <= 1;
        pass_cnt  <= 1;
      end else if (pass_seen & !pass_running) begin
        pass_cnt  <= pass_cnt + 1;
      end else if (fsm_psum_current_state == WAIT_TO_SEND_READY_SIGNAL) begin
        pass_seen <= 0;
      end
      if (status_reg_enable_reg) begin
        pass_seen <= 0;
      end
    end
  end
  reg                                                 ready_dma_i_q1;
  reg                                                 ready_dma_i_q2;
  assign current_shift = quant_exp[current_filter];

  
  wire [3:0] psum_cluster_select_0_next;
  wire [3:0] psum_cluster_select_1_next;
  wire [3:0] psum_cluster_select_2_next;
  wire [3:0] psum_cluster_select_3_next;
  assign psum_cluster_select_0_next = psum_cluster_select_0 + psum_cluster_inc_0 >= CLUSTERS ? psum_cluster_select_0 + psum_cluster_inc_0 - CLUSTERS : psum_cluster_select_0 + psum_cluster_inc_0;
  assign psum_cluster_select_1_next = psum_cluster_select_1 + psum_cluster_inc_1 >= CLUSTERS ? psum_cluster_select_1 + psum_cluster_inc_1 - CLUSTERS : psum_cluster_select_1 + psum_cluster_inc_1;
  assign psum_cluster_select_2_next = psum_cluster_select_2 + psum_cluster_inc_2 >= CLUSTERS ? psum_cluster_select_2 + psum_cluster_inc_2 - CLUSTERS : psum_cluster_select_2 + psum_cluster_inc_2;
  assign psum_cluster_select_3_next = psum_cluster_select_3 + psum_cluster_inc_3 >= CLUSTERS ? psum_cluster_select_3 + psum_cluster_inc_3 - CLUSTERS : psum_cluster_select_3 + psum_cluster_inc_3;
  wire [BUFFER_WIDTH-1:0] psum_cycle_addr_0_next;
  wire [BUFFER_WIDTH-1:0] psum_cycle_addr_1_next;
  wire [BUFFER_WIDTH-1:0] psum_cycle_addr_2_next;
  wire [BUFFER_WIDTH-1:0] psum_cycle_addr_3_next;
  wire [BUFFER_WIDTH-1:0] psum_cycle_addr_4_next;
  assign psum_cycle_addr_0_next = psum_cycle_addr_0 + psum_cycle_addr_inc_0;
  assign psum_cycle_addr_1_next = psum_cycle_addr_1 + psum_cycle_addr_inc_1;
  assign psum_cycle_addr_2_next = psum_cycle_addr_2 + psum_cycle_addr_inc_2;
  assign psum_cycle_addr_3_next = psum_cycle_addr_3 + psum_cycle_addr_inc_3;
  assign psum_cycle_addr_4_next = psum_cycle_addr_4 + psum_cycle_addr_inc_4;

  integer g_psum, b_psum, cc_psum, cr_psum, trans_idx;
  genvar i_addr, j_addr, g_addr, quant_flat_gen, trans_gen;
  generate
    for (quant_flat_gen = 0; quant_flat_gen < QUANT_AMOUNT; quant_flat_gen=quant_flat_gen+1) begin : gen_flat_quant_wires
      assign quant_offset[quant_flat_gen] = quant_offset_flat[8*quant_flat_gen+:8];
      assign quant_exp[quant_flat_gen] = quant_exp_flat[7*quant_flat_gen+:7];
      assign quant_mant[quant_flat_gen] = quant_mant_flat[25*quant_flat_gen+:25];
    end
    for (trans_gen = 0; trans_gen < TRANS_WORDS; trans_gen=trans_gen+1) begin : gen_trans_quant_wires
      assign quantized_value_flat[8*trans_gen+:8] = quant_result[trans_gen];
    end
    for (i_addr = 0; i_addr < CLUSTER_COLUMNS; i_addr = i_addr + 1) begin : ADDR_X
      for (j_addr = 0; j_addr < CLUSTER_ROWS; j_addr = j_addr + 1) begin : ADDR_Y
        for (g_addr = 0; g_addr < (NUM_GLB_PSUM+1)/2; g_addr = g_addr + 1) begin : ADDR_GLB
          assign psum_buffer_addr[(i_addr*BUFFER_WIDTH*((NUM_GLB_PSUM+1)/2))+(j_addr*CLUSTER_COLUMNS*BUFFER_WIDTH*((NUM_GLB_PSUM+1)/2))+(g_addr*BUFFER_WIDTH)+:BUFFER_WIDTH] = psum_buffer_addr_array[i_addr][j_addr][g_addr];
        end
      end
    end
  endgenerate

  always @(posedge clk_i or negedge rst_n) begin
    if (!rst_n) begin
      psum_transmitted            <= 0;
      fsm_psum_cycle              <= 0;
      fsm_psum_last_state         <= PSUM_IDLE;
      fsm_psum_current_state      <= PSUM_IDLE;
      for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
        for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
          for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
            psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= ~0;
          end
        end
      end
      psum_buffer_addr_storage    <= 0;
      psum_enable_i_reg           <= 0;
      psum_ready_i_reg            <= 0;
      storage_cycles              <= 0;
      psum_router_set_reg         <= 1;
      iact_channel_counter_reg    <= 0;
      results_ready               <= 0;
      psum_cnt                    <= 0;
      start_new_cycle             <= 0;
      enable_dma_o                <= 0;
      data_dma_o                  <= 0;
      fsm_x_cl_psum               <= 0;
      fsm_y_cl_psum               <= 0;
      fsm_psum_r                  <= 0;
      fsm_psum_r_q                <= 0;
      psum_buffer_en_r            <= 0;
      last_data_o                 <= 0;
      current_filter              <= 0;
      
      psum_select_cnt_0           <= 0;
      psum_select_cnt_1           <= 0;
      psum_select_cnt_2           <= 0;
      psum_select_cnt_3           <= 0;
      psum_cycle_loop_cnt_0       <= 0;
      psum_cycle_loop_cnt_1       <= 0;
      psum_cycle_loop_cnt_2       <= 0;
      psum_cycle_loop_cnt_3       <= 0;
      psum_cycle_loop_cnt_4       <= 0;
      sending_cluster_rows        <= 0;
      psum_cluster_select_0       <= 0;
      psum_cluster_select_1       <= 0;
      psum_cluster_select_2       <= 0;
      psum_cluster_select_3       <= 0;
      psum_cycle_addr_0           <= 0;
      psum_cycle_addr_1           <= 0;
      psum_cycle_addr_2           <= 0;
      psum_cycle_addr_3           <= 0;
      psum_cycle_addr_4           <= 0;
      psum_cluster_select         <= 0;
      psum_data_i_reg             <= 0;
      psum_cycle_count            <= 0;
      finished_cycles_psum        <= 0;
      psum_buffer_data_w          <= 0;
      data_dma_o_q1               <= 0;
      data_dma_o_q2               <= 0;
      data_dma_o_counter          <= 0;
      psum_buffer_data_temp_reg   <= 0;
      ready_dma_i_q1              <= 0;
      ready_dma_i_q2              <= 0;
      bias_regen                  <= 0;
      bias_writing                <= 0;
      compute_pending             <= 0;
      bias_group                  <= 0;
      bias_filter                 <= 0;
      bias_q                      <= 0;
      bias_rep                    <= 0;
      bias_block_len              <= 0;
      bias_row                    <= 0;
      bias_xrep                   <= 0;
      bias_addr                   <= 0;
    end else begin
      ready_dma_i_q1 <= ready_dma_i;
      ready_dma_i_q2 <= ready_dma_i_q1;
      case (fsm_psum_current_state)
        PSUM_IDLE: begin
          psum_buffer_en_w      <= 0;
          psum_enable_i_reg     <= 0;
          current_filter        <= 0;
          psum_select_cnt_0     <= 0;
          psum_select_cnt_1     <= 0;
          psum_select_cnt_2     <= 0;
          psum_select_cnt_3     <= 0;
          psum_cycle_loop_cnt_0 <= 0;
          psum_data_i_reg       <= 0;
          if (ready_dma_i == 1) begin
            enable_dma_o <= 0;
            last_data_o  <= 0;
          end
          if (GET_PARAMETERS == fsm_current_state) begin
            for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
              for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                  psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= ~0;
                end
              end
            end
            fsm_x_cl_psum <= 0;
          end
          if (GET_BIAS == fsm_current_state) begin
            if (enable_dma_i_reg) begin
              fsm_psum_cycle   <= fsm_psum_cycle + 1;
              psum_cycle_count <= psum_cycle_count + 1;
              if (fsm_psum_cycle == trans_cycles_psum - 1) begin
                fsm_psum_cycle <= 0;
                psum_cnt       <= psum_buffer_addr_array[0][0][0] + 1;
                if (bias_mode) begin
                  // The last bias word arrives now (written into bias_table this edge): start the rewrite with
                  // group 0, its last filter first, as the old stream did.
                  bias_regen       <= 1;
                  bias_writing     <= 0;
                  bias_group       <= 0;
                  bias_filter      <= {{(BIAS_FILTER_WIDTH-5){1'b0}}, bias_kernels} - 1'b1;
                  bias_q           <= bias_kernels - 1'b1;
                  bias_rep         <= 0;
                  bias_block_len   <= 8'(CONV_BIAS_CYCLES) / {3'd0, bias_kernels};
                  bias_row         <= 0;
                  bias_xrep        <= 0;
                  bias_addr        <= 0;
                  psum_cycle_count <= 0;
                end
              end
              // Dense/FC bias loading (DensePsumStreamMapper.get_psum_stream)
              // sends one bias word per DMA cycle, cycling through all
              // CLUSTER_COLUMNS x-clusters' values for the current filter
              // index before moving to the next filter - unlike Conv's
              // packed-wide-word scheme that needs
              // PSUM_CYCLES_ONE_WORD_ALL_CELLS cycles to gather one advance's
              // worth of data. Write the current cycle's word into just its
              // cc slot (broadcast across cr/g, which all share one bias
              // value per filter) and advance the shared address only after
              // CLUSTER_COLUMNS cycles, so trans_cycles_psum can equal the
              // actual DMA stream length the test harness sends (fixed
              // lockstep schedule, no flow control) instead of being inflated
              // by PSUM_CYCLES_ONE_WORD_ALL_CELLS and starving later
              // sections.
              // The FC branch must not also take the shared low-slot write
              // the conv branch uses: that put every bias word into cluster
              // column 0's slot, so column 1 never got a bias, and the second
              // word of each pair overwrote the first before the buffer write
              // landed. Only 8 of the 16 per-column addresses were filled and
              // CALCULATE_PSUM then fed X into the top of the psum chain.
              if (fully_connected_layer) begin
                for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                  for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                    psum_buffer_data_w[fsm_x_cl_psum*TRANS_BITWIDTH_PSUM*NUM_GLB_PSUM+cr_psum*CLUSTER_COLUMNS*TRANS_BITWIDTH_PSUM*NUM_GLB_PSUM+g_psum*TRANS_BITWIDTH_PSUM*PARALLEL_MACS+:TRANS_BITWIDTH_PSUM*PARALLEL_MACS] <= data_dma_i_reg[TRANS_BITWIDTH_PSUM*PARALLEL_MACS-1:0];
                  end
                end
                psum_buffer_en_w <= 0;
                fsm_x_cl_psum <= fsm_x_cl_psum + 1;
                if (fsm_x_cl_psum == CLUSTER_COLUMNS - 1) begin
                  fsm_x_cl_psum <= 0;
                  for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                    for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                      for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                        psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_array[cc_psum][cr_psum][g_psum] + 1;
                      end
                    end
                  end
                  psum_buffer_en_w <= ~0;
                end
              end else if (!bias_mode) begin
                psum_buffer_data_w <= (psum_buffer_data_w << CONV_DMA_PAYLOAD_WIDTH) |
                    data_dma_i_reg[0+:CONV_DMA_PAYLOAD_WIDTH];
                psum_buffer_en_w <= 0;
                if (psum_cycle_count == CONV_BIAS_CYCLES - 1) begin
                  psum_cycle_count <= 0;
                  for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                    for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                      for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                        psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_array[cc_psum][cr_psum][g_psum] + 1;
                      end
                    end
                  end
                  psum_buffer_en_w <= ~0;
                end
              end
            end
          end
          psum_transmitted    <= 0;
          fsm_psum_last_state <= PSUM_IDLE;
          storage_cycles      <= 0;
          // Bias per filter: rewrite of the psum buffer from bias_table (see bias_mode above).
          if (bias_regen) begin
            if (!bias_writing) begin
              // Shift the group word together exactly as GET_BIAS did with the DMA words.
              psum_buffer_data_w <= (psum_buffer_data_w << CONV_DMA_PAYLOAD_WIDTH) |
                  PSUM_BUS_WIDTH'({PSUM_OUTPUT_WORDS{bias_value}});
              bias_rep <= bias_rep + 1'b1;
              if (bias_rep == bias_block_len - 1'b1) begin
                bias_rep <= 0;
                if (bias_q == 0) begin
                  bias_writing <= 1;
                end else begin
                  bias_q      <= bias_q - 1'b1;
                  bias_filter <= bias_filter - 1'b1;
                end
              end
            end else begin
              // Write the word to the group's address of this x pass and row; the next one is groups further.
              psum_buffer_en_w <= ~0;
              for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                  for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                    psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= bias_addr;
                  end
                end
              end
              bias_addr <= bias_addr + {{(BUFFER_WIDTH-11){1'b0}}, bias_groups};
              bias_row  <= bias_row + 1'b1;
              if (bias_row == iact_size_y - 1'b1) begin
                bias_row  <= 0;
                bias_xrep <= bias_xrep + 1'b1;
                if (bias_xrep == iact_x_line_repetitions - 1'b1) begin
                  bias_xrep <= 0;
                  if (bias_group == bias_groups - 1'b1) begin
                    // Done; psum_cnt as the old GET_BIAS left it (the last address written).
                    bias_regen <= 0;
                    psum_cnt   <= bias_addr;
                  end else begin
                    // Next group: its first address is the group index, its last filter comes first.
                    bias_group   <= bias_group + 1'b1;
                    bias_addr    <= {{(BUFFER_WIDTH-11){1'b0}}, bias_group} + 1'b1;
                    bias_writing <= 0;
                    bias_q       <= bias_kernels - 1'b1;
                    bias_filter  <= bias_filter + {{(BIAS_FILTER_WIDTH-6){1'b0}}, bias_kernels, 1'b0} - 1'b1;
                  end
                end
              end
            end
          end
          if (compute_reg & bias_regen) begin
            compute_pending <= 1;
          end
          if ((compute_reg | compute_pending) & !bias_regen) begin
            compute_pending <= 0;
            for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
              for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                  psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= 0;
                end
              end
            end
            psum_buffer_data_w     <= 0;
            fsm_psum_last_state    <= PSUM_IDLE;
            fsm_psum_current_state <= WAIT_TO_SEND_READY_SIGNAL;
            fsm_psum_cycle         <= 0;
          end
        end

        WAIT_TO_SEND_READY_SIGNAL: begin
          results_ready <= 0;
          if ((wght_enable_i_reg == 0) & (iact_enable_i_oep_w == 0) & !overlap_layer) begin
            fsm_psum_cycle <= fsm_psum_cycle + 1;
          end
          psum_transmitted <= 1;
          psum_buffer_en_r <= {(((NUM_GLB_PSUM*CLUSTERS)+1)/2){1'd1}};
          if (overlap_layer ? pass_running : (fsm_psum_cycle == 16)) begin
            fsm_psum_cycle         <= 0;
            psum_ready_i_reg       <= {(NUM_GLB_PSUM*CLUSTER_ROWS*CLUSTER_COLUMNS){1'd1}};
            fsm_psum_last_state    <= WAIT_TO_SEND_READY_SIGNAL;
            fsm_psum_current_state <= CALCULATE_PSUM;
            psum_transmitted       <= 0;
          end
        end

        CALCULATE_PSUM: begin
          if (psum_ready_i_reg != 0) begin
            psum_ready_i_reg <= psum_ready_i_reg;
          end
          psum_buffer_en_r <= {(((NUM_GLB_PSUM*CLUSTERS)+1)/2){1'd1}};
          results_ready <= results_ready_calc;
          if (results_ready_calc & (psum_ready_i_reg != 0)) begin
            fsm_psum_cycle  <= fsm_psum_cycle + 1;
            psum_data_i_reg <= psum_buffer_data_r;
            for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
              for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                  if (router_mode_psum[cc_psum * NUM_GLB_PSUM * ROUTER_MODES_PSUM + cr_psum * CLUSTER_COLUMNS * NUM_GLB_PSUM * ROUTER_MODES_PSUM + g_psum * ROUTER_MODES_PSUM * 2 + 2] == 1 | (CLUSTER_ROWS == 1)) begin
                    psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_array[cc_psum][cr_psum][g_psum] + 1;
                  end
                  // g_psum indexes GLB pairs (loop bound (NUM_GLB_PSUM+1)/2), so
                  // the stride into the full NUM_GLB_PSUM-wide router field
                  // must be g_psum*ROUTER_MODES_PSUM*2, matching every other
                  // use of this bit-2 check in this state (lines above/below).
                  if ((fsm_psum_cycle != 0) & ((router_mode_psum[(cc_psum * NUM_GLB_PSUM * ROUTER_MODES_PSUM) + (cr_psum * CLUSTER_COLUMNS * NUM_GLB_PSUM * ROUTER_MODES_PSUM) + (g_psum * ROUTER_MODES_PSUM * 2) + 2] == 1) | (CLUSTER_ROWS == 1))) begin
                    psum_enable_i_reg[cc_psum*NUM_GLB_PSUM+cr_psum*CLUSTER_COLUMNS*NUM_GLB_PSUM+g_psum * 2] <= 1;
                    psum_enable_i_reg[cc_psum*NUM_GLB_PSUM+cr_psum*CLUSTER_COLUMNS*NUM_GLB_PSUM+g_psum * 2 + 1] <= 1;
                  end
                end
              end
            end
            if (fsm_psum_cycle > {{10{1'd0}},filters}) begin
              psum_enable_i_reg      <= 0;
              psum_buffer_en_r       <= 0;
              fsm_psum_last_state    <= CALCULATE_PSUM;
              fsm_psum_current_state <= PSUM_GET_RESULTS;
              results_ready          <= 1;
              fsm_psum_cycle         <= 0;
              for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                  for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                    if ((router_mode_psum[cc_psum * NUM_GLB_PSUM * ROUTER_MODES_PSUM + cr_psum * CLUSTER_COLUMNS * NUM_GLB_PSUM * ROUTER_MODES_PSUM + g_psum * ROUTER_MODES_PSUM * 2 + 2] == 1) | (CLUSTER_ROWS == 1)) begin
                      psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_storage;
                    end
                  end
                end
              end
            end
          end
        end

        PSUM_GET_RESULTS: begin
          // psum_enable_i must stay held high for the whole streaming burst
          // (PE.v SEND_PSUM only advances/streams while its psum_enable_i
          // is asserted, and returns to IDLE the instant it sees it low).
          // The two exit branches below explicitly clear psum_enable_i_reg
          // once the burst is actually done; do not clear it every cycle
          // here or the compute core streams exactly one result then stops.
          results_ready      <= 1;
          psum_ready_i_reg   <= psum_ready_i_reg;
          psum_buffer_data_w <= psum_data_o_w;
          for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
            for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
              for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                // Row-major, matching how psum_buffer_en_w is written below and
                // wired to the buffer RAMs in OpenEye_FPGA. The column-major
                // form checked bits 4-5 for cluster (col 1, row 0) whose enable
                // sits at bits 2-3, so that cluster's write address never
                // advanced: all of its filter results overwrote address 0 and
                // only the last one survived.
                if (psum_buffer_en_w[cc_psum*((NUM_GLB_PSUM+1)/2)+cr_psum*CLUSTER_COLUMNS*((NUM_GLB_PSUM+1)/2)+g_psum]) begin
                  psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_array[cc_psum][cr_psum][g_psum] + 1;
                end
                // Row-major, as OpenEye_Parallel drives psum_enable_o and as
                // chain_enable_terms (all_psum_enable) reads it. The column-major
                // form looked at bit 8 for cluster (col 1, row 0) whose enable
                // sits at bit 4, so that cluster never captured its result.
                if (psum_enable_o[cc_psum*NUM_GLB_PSUM+cr_psum*CLUSTER_COLUMNS*NUM_GLB_PSUM+g_psum * 2] != 0) begin
                  psum_buffer_en_w[cc_psum*((NUM_GLB_PSUM+1)/2)+cr_psum*CLUSTER_COLUMNS*((NUM_GLB_PSUM+1)/2)+g_psum] <= 1;
                end else begin
                  psum_buffer_en_w[cc_psum*((NUM_GLB_PSUM+1)/2)+cr_psum*CLUSTER_COLUMNS*((NUM_GLB_PSUM+1)/2)+g_psum] <= 0;
                end
              end
            end
          end
          // results_ready is 1 here; count only the cycles in which every chain start streams.
          if (results_ready & all_psum_enable) begin
            psum_router_set_reg <= 0;
            fsm_psum_cycle      <= fsm_psum_cycle + 1;
          end
          if (fsm_psum_cycle == filters) begin
            fsm_psum_cycle         <= 0;
            psum_transmitted       <= 1;
            if ((finished_cycles_psum == needed_cycles - 1)) begin
              for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                  for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                    psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= 0;
                  end
                end
              end
              fsm_psum_last_state    <= PSUM_GET_RESULTS;
              fsm_psum_current_state <= WAIT_FOR_SENDING_RESULTS;
              psum_ready_i_reg       <= 0;
              psum_buffer_en_w       <= 0;
              psum_buffer_en_r       <= ~0;
              psum_enable_i_reg      <= 0;
            end else begin
              finished_cycles_psum <= finished_cycles_psum + 1;
              if ((needed_y_cls_reg >= 2) & !psum_router_set_reg) begin
                psum_router_set_reg      <= 1;
                iact_channel_counter_reg <= iact_channel_counter_reg + 1;
                if ((iact_channel_counter_reg == iact_channel_max_cycles - 1)) begin
                  iact_channel_counter_reg <= 0;
                  if (storage_cycles == (needed_psum_storage_cycles_reg - 1)) begin
                    storage_cycles <= 0;
                  end
                end
              end
              fsm_psum_last_state    <= PSUM_GET_RESULTS;
              fsm_psum_current_state <= WAIT_TO_SEND_READY_SIGNAL;
              psum_buffer_en_w       <= 0;
              if (storage_cycles == needed_psum_storage_cycles_reg - 1) begin
                storage_cycles <= 0;
                psum_buffer_addr_storage <= psum_buffer_addr_storage + {{6{1'd0}}, filters};
                for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                  for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                    for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                      psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_storage + {{6{1'd0}}, filters};
                    end
                  end
                end
              end else begin
                storage_cycles <= storage_cycles + 1;
                for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                  for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                    for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                      psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_storage;
                    end
                  end
                end
              end
              // Keep psum_ready_i_reg high between rounds. The delay cluster
              // delays it by 22 cycles on its way to the PEs, so dropping it here
              // leaves a stale "ready" in the chain when the next round starts
              // 16 cycles later and results_ready fires before the PEs have run.
            end
          end
        end

        WAIT_FOR_SENDING_RESULTS: begin
          fsm_psum_cycle       <= fsm_psum_cycle + 1;
          fsm_psum_last_state  <= WAIT_FOR_SENDING_RESULTS;
          psum_select_cnt_0     <= 0;
          psum_select_cnt_1     <= 0;
          psum_select_cnt_2     <= 0;
          psum_select_cnt_3     <= 0;
          psum_cycle_loop_cnt_0 <= 0;
          if (send_data_out) begin
            if (fsm_psum_cycle == 2) begin
              fsm_psum_cycle            <= 0;
              psum_buffer_data_temp_reg <= psum_readout_src;
              fsm_psum_current_state    <= PSUM_SEND_RESULTS;
              psum_buffer_en_r          <= {(((NUM_GLB_PSUM*CLUSTERS)+1)/2){1'd1}};
              psum_cycle_loop_cnt_1       <= 1;
              for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                  for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                    psum_buffer_en_r[cc_psum*((NUM_GLB_PSUM+1)/2)+cr_psum*CLUSTER_COLUMNS*((NUM_GLB_PSUM+1)/2)+g_psum] <= 1;
                    psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_array[cc_psum][cr_psum][g_psum] + 1;
                  end
                end
              end
            end
          end else begin
            fsm_y_cl_psum          <= 0;
            if (fsm_psum_cycle >= 2) begin
              if (store_in_psum == 0) begin
                fsm_psum_current_state    <= SEND_PSUM_TO_IACT;
                if (CLUSTER_COLUMNS * NUM_GLB_PSUM < TRANS_WORDS) begin
                  sending_cluster_rows <= CLUSTER_COLUMNS;
                end else begin
                  sending_cluster_rows <= 1;
                end
                if (psum_size_x <= NUM_GLB_PSUM) begin
                  sending_cluster_rows <= 1;
                end
              end else begin
                fsm_psum_current_state <= PSUM_IDLE;
              end
              fsm_psum_cycle        <= 0;
              psum_select_cnt_0     <= 0;
              psum_select_cnt_1     <= 0;
              psum_select_cnt_2     <= 0;
              psum_select_cnt_3     <= 0;
              psum_cycle_loop_cnt_0 <= 0;
              psum_cycle_loop_cnt_1 <= 0;
              psum_cycle_loop_cnt_2 <= 0;
              psum_cycle_loop_cnt_3 <= 0;
              psum_cycle_loop_cnt_4 <= 0;
              psum_cluster_select   <= 0;
              psum_cluster_select_0 <= 0;
              psum_cluster_select_1 <= 0;
              psum_cluster_select_2 <= 0;
              psum_cluster_select_3 <= 0;
              psum_cycle_addr_0     <= 0;
              psum_cycle_addr_1     <= 0;
              psum_cycle_addr_2     <= 0;
              psum_cycle_addr_3     <= 0;
              psum_cycle_addr_4     <= 0;
            end
          end
          fsm_psum_r    <= 0;
          fsm_y_cl_psum <= 0;
          fsm_x_cl_psum <= 0;
        end

        PSUM_SEND_RESULTS: begin
          if (ready_dma_i == 1) begin
            psum_cycle_loop_cnt_1 <= psum_cycle_loop_cnt_1 + 1;
            psum_cycle_loop_cnt_2 <= psum_cycle_loop_cnt_2 + 1;
            if (((fsm_psum_cycle >= 1 + fully_connected_layer) & CLUSTER_COLUMNS == 1) |
                (fsm_psum_cycle >= 1 & CLUSTER_COLUMNS != 1)) begin
              psum_cycle_loop_cnt_0     <= psum_cycle_loop_cnt_0 + 1;
              enable_dma_o              <= 1;
              data_dma_o                <= psum_dma_word;
              psum_buffer_data_temp_reg <= psum_buffer_data_temp_reg >> (fully_connected_layer ? DMA_BITWIDTH : CONV_DMA_PAYLOAD_WIDTH);
            end
            if (psum_cycle_loop_cnt_1 == 0) begin
              psum_buffer_data_temp_reg <= psum_readout_src;
            end
            if (data_dma_o_counter != 0) begin
              data_dma_o_counter        <= data_dma_o_counter -1;
              data_dma_o                <= data_dma_o_q1;
              data_dma_o_q1             <= data_dma_o_q2;
              data_dma_o_q2             <= 0;
              fsm_psum_r_q              <= fsm_psum_r;
              psum_buffer_data_temp_reg <= psum_buffer_data_temp_reg;
            end
            psum_buffer_en_r   <= 0;
            fsm_psum_cycle     <= fsm_psum_cycle + 1;
            data_dma_o_q1      <= 0;
            data_dma_o_q2      <= data_dma_o_q1;
            data_dma_o_counter <= 0;
            fsm_psum_r         <= fsm_psum_r + PSUM_OUTPUT_WORDS;
            if ((fsm_psum_r == (NUM_GLB_PSUM - PSUM_OUTPUT_WORDS)) | fully_connected_layer) begin
              fsm_psum_r    <= 0;
              fsm_x_cl_psum <= fsm_x_cl_psum + 1;
              if (fsm_x_cl_psum == CLUSTER_COLUMNS - 1) begin
                fsm_x_cl_psum <= 0;
                // FC mode: CALCULATE_PSUM/PSUM_GET_RESULTS gate all bias-feed
                // and result-capture activity on router_mode_psum bit 2, which
                // dense_mapper.py's write_router_psum() sets to 1 only on
                // cluster row 0 (mode 5, "chain start") - row 0 is the port the
                // hardware actually drives psum_enable_o/psum_data_o_w on for
                // the whole chain, confirmed by simulation trace (psum_ready_o,
                // psum_enable_o and psum_buffer_en_w all read active only for
                // cr=0 throughout CALCULATE_PSUM/PSUM_GET_RESULTS). So results
                // live in row 0's bank, not CLUSTER_ROWS-1; keep fsm_y_cl_psum
                // at 0 here (matching the write side) instead of sweeping.
                fsm_y_cl_psum <= fully_connected_layer ? 0 : (fsm_y_cl_psum + 1);
                if ((fsm_y_cl_psum >= CLUSTER_ROWS - 1) | fully_connected_layer) begin
                  fsm_y_cl_psum         <= 0;
                  psum_cycle_loop_cnt_1 <= 0;
                  for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                    for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                      for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                        psum_buffer_en_r[cc_psum*((NUM_GLB_PSUM+1)/2)+cr_psum*CLUSTER_COLUMNS*((NUM_GLB_PSUM+1)/2)+g_psum] <= 1;
                        psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_array[cc_psum][cr_psum][g_psum] + 1;
                      end
                    end
                  end
                end
              end
            end
            if (psum_cycle_loop_cnt_0 == output_words - 1) begin
              psum_cycle_loop_cnt_0      <= 0;
              for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
                for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                  for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                    psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= 0;
                  end
                end
              end
              psum_buffer_en_r       <= 0;
              last_data_o            <= 1;
              finished_cycles_psum   <= 0;
              fsm_psum_last_state    <= PSUM_SEND_RESULTS;
              fsm_psum_current_state <= PSUM_IDLE;
              fsm_psum_r             <= 0;
              fsm_y_cl_psum          <= 0;
              fsm_x_cl_psum          <= 0;
            end
          end
          if (ready_dma_i == 0) begin
            fsm_psum_r          <= fsm_psum_r;
            fsm_x_cl_psum       <= fsm_x_cl_psum;
            fsm_y_cl_psum       <= fsm_y_cl_psum;
            for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
              for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
                for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
                  psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_buffer_addr_array[cc_psum][cr_psum][g_psum];
                end
              end
            end
            if (data_dma_o_counter != 2) begin
              data_dma_o_counter        <= data_dma_o_counter + 1;
              if (data_dma_o_counter == 0) begin
                data_dma_o_q1             <= psum_dma_word;
                psum_buffer_data_temp_reg <= psum_buffer_data_temp_reg >> (fully_connected_layer ? DMA_BITWIDTH : CONV_DMA_PAYLOAD_WIDTH);
              end
              if (data_dma_o_counter == 1) begin
                data_dma_o_q2 <= psum_dma_word;
              end
              psum_cycle_loop_cnt_1 <= psum_cycle_loop_cnt_1 + 1;
              if (psum_cycle_loop_cnt_1 == 0) begin
                psum_buffer_data_temp_reg <= psum_readout_src;
              end
            end
          end
        end
        SEND_PSUM_TO_IACT: begin
          if (fsm_psum_cycle >= 3) begin
            if (CLUSTERS != 1) begin 
              for (cc_psum = 0; cc_psum < TRANS_WORDS; cc_psum = cc_psum + 1) begin
                if (cc_psum < WRITEBACK_WORDS)
                  pre_quantized_value[cc_psum] <= psum_buffer_data_r[psum_cluster_select*TRANS_BITWIDTH_PSUM*NUM_GLB_PSUM+cc_psum*TRANS_BITWIDTH_PSUM+:TRANS_BITWIDTH_PSUM];
                else
                  pre_quantized_value[cc_psum] <= 0;
              end
              psum_cluster_select_0 <= psum_cluster_select_0_next;
              psum_cluster_select <= psum_cluster_select_0_next;
              psum_select_cnt_0 <= psum_select_cnt_0 + 1;
              if (psum_select_cnt_0 == psum_cluster_limit_0) begin
                psum_select_cnt_0   <= 0;
                psum_cluster_select_0 <= psum_cluster_select_1_next;
                psum_cluster_select_1 <= psum_cluster_select_1_next;
                psum_cluster_select   <= psum_cluster_select_1_next;
                psum_select_cnt_1 <= psum_select_cnt_1 + 1;
                if (psum_select_cnt_1 == psum_cluster_limit_1) begin
                  psum_select_cnt_1     <= 0;
                  psum_cluster_select_0 <= psum_cluster_select_2_next;
                  psum_cluster_select_1 <= psum_cluster_select_2_next;
                  psum_cluster_select_2 <= psum_cluster_select_2_next;
                  psum_cluster_select   <= psum_cluster_select_2_next;
                  psum_select_cnt_2 <= psum_select_cnt_2 + 1;
                  if (psum_select_cnt_2 == psum_cluster_limit_2) begin
                    psum_select_cnt_2     <= 0;
                    psum_cluster_select_0 <= psum_cluster_select_3_next;
                    psum_cluster_select_1 <= psum_cluster_select_3_next;
                    psum_cluster_select_2 <= psum_cluster_select_3_next;
                    psum_cluster_select_3 <= psum_cluster_select_3_next;
                    psum_cluster_select   <= psum_cluster_select_3_next;
                    psum_select_cnt_3     <= psum_select_cnt_3 + 1;
                    if (psum_select_cnt_3 == psum_cluster_limit_3) begin
                      psum_select_cnt_3     <= 0;
                      psum_cluster_select_0 <= 0;
                      psum_cluster_select_1 <= 0;
                      psum_cluster_select_2 <= 0;
                      psum_cluster_select_3 <= 0;
                      psum_cluster_select   <= 0;
                    end
                  end
                end
              end
            end else begin
              for (cc_psum = 0; cc_psum < TRANS_WORDS; cc_psum = cc_psum + 1) begin
                if (cc_psum < WRITEBACK_WORDS)
                  pre_quantized_value[cc_psum] <= psum_buffer_data_r[cc_psum*TRANS_BITWIDTH_PSUM+:TRANS_BITWIDTH_PSUM];
                else
                  pre_quantized_value[cc_psum] <= 0;
              end
            end
          end
          psum_cycle_addr_0     <= psum_cycle_addr_0_next;
          psum_cycle_loop_cnt_0 <= psum_cycle_loop_cnt_0 + 1;
          if ((psum_cycle_loop_cnt_0 == psum_cycle_loop_limit_0)) begin
            psum_cycle_loop_cnt_0 <= 0;
            psum_cycle_addr_0     <= psum_cycle_addr_1_next;
            psum_cycle_addr_1     <= psum_cycle_addr_1_next;
            psum_cycle_loop_cnt_1 <= psum_cycle_loop_cnt_1 + 1;
            if (psum_cycle_loop_cnt_1 == psum_cycle_loop_limit_1) begin
              psum_cycle_loop_cnt_1 <= 0;
              psum_cycle_addr_0     <= psum_cycle_addr_2_next;
              psum_cycle_addr_1     <= psum_cycle_addr_2_next;
              psum_cycle_addr_2     <= psum_cycle_addr_2_next;
              psum_cycle_loop_cnt_2 <= psum_cycle_loop_cnt_2 + 1;
              if (psum_cycle_loop_cnt_2 == psum_cycle_loop_limit_2) begin
                psum_cycle_loop_cnt_2 <= 0;
                psum_cycle_addr_0     <= psum_cycle_addr_3_next;
                psum_cycle_addr_1     <= psum_cycle_addr_3_next;
                psum_cycle_addr_2     <= psum_cycle_addr_3_next;
                psum_cycle_addr_3     <= psum_cycle_addr_3_next;
                psum_cycle_loop_cnt_3 <= psum_cycle_loop_cnt_3 + 1;
                if ((psum_cycle_loop_cnt_3 == psum_cycle_loop_limit_3) ) begin
                  psum_cycle_loop_cnt_3 <= 0;
                  psum_cycle_addr_0     <= psum_cycle_addr_4_next;
                  psum_cycle_addr_1     <= psum_cycle_addr_4_next;
                  psum_cycle_addr_2     <= psum_cycle_addr_4_next;
                  psum_cycle_addr_3     <= psum_cycle_addr_4_next;
                  psum_cycle_addr_4     <= psum_cycle_addr_4_next;
                  psum_cycle_loop_cnt_4 <= psum_cycle_loop_cnt_4 + 1;
                  if (psum_cycle_loop_cnt_4 == psum_cycle_loop_limit_4) begin
                    psum_cycle_loop_cnt_4 <= 0;
                  end
                end
              end
            end 
          end
          for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
            for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
              for (g_psum = 0; g_psum < ((NUM_GLB_PSUM+1)/2); g_psum = g_psum + 1) begin
                psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= psum_cycle_addr_0;
              end
            end
          end

          fsm_psum_cycle <= fsm_psum_cycle + 1;
          if (fsm_psum_cycle == fsm_psum_limit) begin
            fsm_psum_cycle              <= 0;
            fsm_psum_last_state         <= SEND_PSUM_TO_IACT;
            fsm_psum_current_state      <= PSUM_IDLE;
            fsm_psum_r                  <= 0;
            fsm_y_cl_psum               <= 0;
            fsm_x_cl_psum               <= 0;
            psum_cycle_loop_cnt_0       <= 0;
          end
        end

        default: begin
        end
      endcase
      if (status_reg_enable_reg) begin
        psum_transmitted            <= 0;
        bias_regen                  <= 0;            // a new layer configuration: no rewrite, no held compute start
        compute_pending             <= 0;
        for (cc_psum = 0; cc_psum < CLUSTER_COLUMNS; cc_psum = cc_psum + 1) begin
          for (cr_psum = 0; cr_psum < CLUSTER_ROWS; cr_psum = cr_psum + 1) begin
            for (g_psum = 0; g_psum < (NUM_GLB_PSUM+1)/2; g_psum = g_psum + 1) begin
              psum_buffer_addr_array[cc_psum][cr_psum][g_psum] <= ~0;
            end
          end
        end
        psum_enable_i_reg           <= 0;
        psum_ready_i_reg            <= 0;
        fsm_psum_last_state         <= PSUM_SEND_RESULTS;
        fsm_psum_current_state      <= PSUM_IDLE;
        fsm_psum_cycle              <= 0;
        psum_buffer_addr_storage    <= 0;
        storage_cycles              <= 0;
        psum_router_set_reg         <= 1;
        iact_channel_counter_reg    <= 0;
        results_ready               <= 0;
        psum_cnt                    <= 0;
        start_new_cycle             <= 0;
        enable_dma_o                <= 0;
        data_dma_o                  <= 0;
        data_dma_o_q1               <= 0;
        data_dma_o_q2               <= 0;
        data_dma_o_counter          <= 0;
        fsm_x_cl_psum               <= 0;
        fsm_y_cl_psum               <= 0;
        psum_buffer_en_r            <= 0;
        finished_cycles_psum        <= 0;
        fsm_psum_r                  <= 0;
        fsm_x_cl_psum               <= 0;
      end
    end
  end

// quant_clamp_low holds act_min + 128; subtracting 128 from an 8-bit value is
// flipping its top bit (bug fix "int8 saturation", see quantization_unit.v).
wire signed [7:0] quant_act_min = quant_clamp_low ^ 8'h80;

genvar gi;
generate
  for (gi = 0; gi < TRANS_WORDS; gi = gi + 1) begin : gen_quant_unit
    quantization_unit #(
        .PSUM_WIDTH   (TRANS_BITWIDTH_PSUM),
        .MANT_WIDTH   (25),
        .OFFSET_WIDTH (8),
        .SHIFT_WIDTH  (7),
        .OUT_WIDTH    (8)
    ) u_quant_unit (
        .clk_i          (clk_i),
        .rst_n          (rst_n),
        .quant_mant     (quant_mant[current_filter]),
        .psum_data      (pre_quantized_value[gi]),
        .quant_offset   (quant_offset[current_filter]),
        .current_shift  (current_shift),
        .act_min        (quant_act_min),
        .leaky_en       (act_mode == 2'd1),
        .neg_mant       (act_neg_mant),
        .neg_shift      (act_neg_shift),
        .round_en       (act_round),
        .quantized_value(quant_unit_out[gi])
    );
    // Table activation (mode 2) on the lanes the write-back takes; the other lanes and modes 0/1 pass
    // the quantizer's register straight through, as before.
    if (gi < WRITEBACK_WORDS) begin : gen_act_table
      wire [7:0] table_out;
      activation_table #(
          .TABLE_WORD_WIDTH(DMA_BITWIDTH)
      ) u_act_table (
          .clk_i  (clk_i),
          .we_i   (act_table_we),
          .waddr_i(act_table_addr),
          .wdata_i(data_dma_i_reg),
          .value_i(quant_unit_out[gi]),
          .value_o(table_out)
      );
      assign quant_result[gi] = (act_mode == 2'd2) ? table_out : quant_unit_out[gi];
    end else begin : gen_no_table
      assign quant_result[gi] = quant_unit_out[gi];
    end
  end
endgenerate
endmodule
