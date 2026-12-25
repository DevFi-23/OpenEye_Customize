// This file is part of the OpenEye project.
// © Fachhochschule Dortmund – University of Applied Sciences and Arts (until 2025), Universität Duisburg-Essen (since 2025).
// SPDX-License-Identifier: SHL-2.1
// For more details, see the LICENSE file in the root directory of this project.

`timescale 1ns / 1ps

/// Module: pe_ctrl
///
/// Pass control of the block-structured PE pe_b (step S2.4 of the sparsity split,
/// doc/experiments/2026-11-30_pe_b_interface.md section 3, doc/experiments/2026-12-01_s2_4_pe_b.md). It replaces the
/// state machine around the computation in the two FSMs of PE.v: the configuration stream, the "data loaded" flags,
/// the compute trigger (compute_pending, bug #31), the empty pass (EMPTY_PASS, bug #31), the ready signals to the
/// routers and the psum read-out hand-off. The computation itself is in pe_iact_unit / pe_wght_unit / pe_mac_unit.
///
/// The signals seen outside the PE keep PE.v's timing (measured in doc/experiments/2026-12-01_s2_0_bubbles.md):
///   s = first cycle of a pass (PE.v: LOADING_1); iact / weight ready and psum_select fall in s;
///   CSC weights: the first beat comes in s + 5 (run_o from s + 4); the pass ends (WAIT, ready high) in the cycle
///     after the last beat;
///   dense weights and dense activations: first beat in s + 2 (run_o from s + 1); WAIT (ready high) in s + beats, i.e.
///     while the last two beats are still going, as PE.v (its dense FSM drains in WAIT_TO_SEND_PSUM);
///   dense weights and sparse activations (step S3, no PE.v counterpart): the beats depend on the nonzero activations,
///     so the pass ends as with CSC weights, in the cycle after the last beat (run_o from s + 1; the first beat comes
///     in s + 4, see pe_wght_unit);
///   psum_select rises 2 cycles after the last beat in all modes (PE.v: WAIT + 1 sparse, WAIT + 3 dense);
///   CSC: the iact ready also rises in the cycle after the last stored weight word is read (PE.v: wght_data_vec >=
///     second_spad_words_wght - 1 in CALCULATING), which can be a cycle before WAIT;
///   an empty pass keeps the ready signals low for EMPTY_PASS_HOLD (16) cycles or until the read-out starts.
/// Formats chosen per layer (SPARSITY_RUNTIME_EN = 1, doc/experiments/2026-12-05_runtime_sparsity.md): the
/// configuration stream carries two bits that switch a layer to dense activations (stream_data[17]) or dense weights
/// (stream_data[8]) on hardware built for the sparse format; csc_o / iact_sparse_o give the format of the layer to the
/// blocks, and the timing above follows it. With SPARSITY_RUNTIME_EN = 0 both bits are ignored and the formats are the
/// build parameters, as before.
/// Overlapped passes (PASS_OVERLAP != 0, stage PA1 of P2, doc/experiments/2026-12-23_p2_design.md section 4): stream_data[7]
/// marks a layer whose next activations arrive while the PE computes (two banks in pe_iact_unit). The iact ready then
/// stays high, and an empty pass does not hold the weight ready low: OpenEye_FPGA learns of a new pass from
/// pass_sequencer, not from the fall of the ready signals (bug #31). Everything else keeps the timing above.
/// PASS_OVERLAP >= 2 (stage PA2): pe_wght_unit has two banks too, so in such a layer the weight ready stays high as well.
/// free_next_o: the PE is idle in the next cycle unless a pass starts now (no pass computing, waiting for its read-out or
/// being read out); PE_cluster collects it for pass_sequencer, which starts the next pass from it.
/// State codes on state_o are PE.v's (0 IDLE, 1-5 LOADING, 6 CALCULATING, 7 WAIT, 8 SEND, 9 EMPTY) so that the
/// testbench monitors keep working.
module pe_ctrl #(
    parameter integer CSC_TIMING      = 1,    // 1: PE.v's sparse FSM timing (CSC weights), 0: its dense FSM timing
    parameter integer IACT_SPARSE     = CSC_TIMING,  // sparse activations: the pass ends after its last beat
    parameter integer SPARSITY_RUNTIME_EN = 0,      // 1: the layer's configuration can turn either format dense
    parameter integer PASS_OVERLAP    = 0,    // != 0: stream_data[7] lets a layer load a pass during the previous one
    parameter integer PARALLEL_MACS   = 2,
    parameter integer FILTERS_M0_BITS = 8,
    parameter integer IACT_ADDR_DATA  = 4,
    parameter integer IACT_WORDS_W    = 5,
    parameter integer WGHT_WORDS_W    = 8
) (
    input                             clk_i,
    input                             rst_ni,
    // configuration stream and triggers
    input                             enable_stream_i,
    input      [                11:0] data_stream_i,
    input                             compute_i,
    input                             iact_arrives_i,    // iact data reaches the PE (after the iact mux)
    input                             wght_enable_i,
    // configuration
    output     [ FILTERS_M0_BITS-1:0] cfg_m0_o,
    output     [                 3:0] cfg_c0_o,
    output     [  IACT_ADDR_DATA-1:0] cfg_iact_addr_max_o,
    output     [                 3:0] cfg_x_line_rep_o,
    output                            cfg_raw_wght_o,
    output                            csc_o,             // CSC weights in this layer (else dense weights)
    output                            iact_sparse_o,     // sparse activations in this layer (else dense)
    // blocks
    input      [    IACT_WORDS_W-1:0] iact_words_i,
    input      [    WGHT_WORDS_W-1:0] wght_words_i,
    output                            load_clear_o,      // PE.v: compute_pe | enable_stream_i
    output reg                        pass_start_o,
    output                            run_o,
    input                             last_beat_i,
    input                             read_last_word_i,  // CSC: the weight block reads the last stored word now
    input                             wght_done_i,
    output                            clear_used_o,
    output                            rd_en_o,
    // outside
    output reg                        iact_ready_o,      // to the iact mux (PE.v: mux_iact_ready)
    output reg                        wght_ready_o,
    output reg                        psum_select_o,
    input                             psum_enable_i,
    output                            free_next_o,       // idle in the next cycle, a pass starting now left aside
    output     [                 3:0] state_o
);

  localparam [2:0] S_IDLE = 3'd0, S_RUN = 3'd1, S_WAIT = 3'd2, S_SEND = 3'd3, S_EMPTY = 3'd4;
  localparam [4:0] EMPTY_PASS_HOLD = 5'd16;
  localparam [0:0] RUNTIME = (SPARSITY_RUNTIME_EN != 0);
  // format of the layer: the build's, or dense where the configuration asks for it (SPARSITY_RUNTIME_EN)
  wire             csc;
  wire             iact_sparse;
  // the number of beats is known at the start (N * cfg_wpc) only with dense activations and dense weights
  wire             count_end = ~csc & ~iact_sparse;

  // ---------------------------------------------------------------------------------------------------------
  // Configuration stream (PE.v: stream_data, three 9-bit words)
  // ---------------------------------------------------------------------------------------------------------
  reg [26:0] stream_data;
  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      stream_data <= 27'd0;
    end else if (enable_stream_i) begin
      stream_data[8:0]   <= data_stream_i[8:0];
      stream_data[17:9]  <= stream_data[8:0];
      stream_data[26:18] <= stream_data[17:9];
    end
  end
  generate
    if (FILTERS_M0_BITS > 6) begin : gen_m0_zext
      assign cfg_m0_o = {{(FILTERS_M0_BITS-6){1'b0}}, stream_data[5:0]};
    end else begin : gen_m0_fit
      assign cfg_m0_o = stream_data[FILTERS_M0_BITS-1:0];
    end
  endgenerate
  assign cfg_c0_o            = stream_data[12:9];
  assign cfg_iact_addr_max_o = stream_data[18 +: IACT_ADDR_DATA];
  assign cfg_x_line_rep_o    = stream_data[25:22];
  assign cfg_raw_wght_o      = stream_data[26];
  assign csc                 = (CSC_TIMING != 0) & ~(RUNTIME & stream_data[8]);
  assign iact_sparse         = (IACT_SPARSE != 0) & ~(RUNTIME & stream_data[17]);
  // the layer's passes overlap: the next activations go to the other bank, so the PE can always take them
  wire   overlap             = (PASS_OVERLAP != 0) & stream_data[7];
  wire   overlap_wght        = (PASS_OVERLAP >= 2) & stream_data[7];   // ... and the next weights
  assign csc_o               = csc;
  assign iact_sparse_o       = iact_sparse;
  /* verilator lint_off UNUSEDSIGNAL */
  wire unused_stream = |{stream_data[8:6], stream_data[17:13], data_stream_i[11:9]};
  /* verilator lint_on UNUSEDSIGNAL */

  // ---------------------------------------------------------------------------------------------------------
  // Data loaded flags, compute trigger
  // ---------------------------------------------------------------------------------------------------------
  reg [2:0] state;
  reg       iact_set, wght_set, compute_pending;
  wire      idle       = (state == S_IDLE);
  wire      compute_pe = idle & (compute_i | compute_pending);
  wire      data_set   = iact_set & wght_set;
  wire      start      = data_set & compute_pe & (iact_words_i != {IACT_WORDS_W{1'b0}}) &
                         (wght_words_i != {WGHT_WORDS_W{1'b0}});
  wire      empty_pass = data_set & compute_pe & ~start;

  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      iact_set <= 1'b0; wght_set <= 1'b0; compute_pending <= 1'b0;
    end else begin
      if (enable_stream_i) begin
        iact_set <= 1'b0;
        wght_set <= 1'b0;
      end else begin
        if (iact_arrives_i) iact_set <= 1'b1;
        if (wght_enable_i)  wght_set <= 1'b1;
      end
      if (idle)           compute_pending <= 1'b0;
      else if (compute_i) compute_pending <= 1'b1;
    end
  end

  assign load_clear_o = compute_pe | enable_stream_i;

  // ---------------------------------------------------------------------------------------------------------
  // Pass FSM
  // ---------------------------------------------------------------------------------------------------------
  // cycles since the pass started; count_end: the pass ends after N * cfg_wpc beats (N = C0 * iact addr max)
  localparam integer CW = 12;
  reg  [CW-1:0] cnt;
  reg  [CW-1:0] dense_beats;
  reg  [   1:0] sel_wait;        // WAIT cycles left before psum_select rises
  reg  [   4:0] hold;
  wire [CW-1:0] n_pass = CW'(cfg_c0_o) * CW'(cfg_iact_addr_max_o);
  wire [CW-1:0] wpc    = (CW'(cfg_m0_o) + CW'(PARALLEL_MACS - 1)) / CW'(PARALLEL_MACS);
  wire          run_end = count_end ? ((cnt == dense_beats - 1'b1) | (dense_beats == {CW{1'b0}}))
                                    : (last_beat_i | (wght_done_i & ~pass_start_o));

  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      state <= S_IDLE; cnt <= '0; dense_beats <= '0; sel_wait <= 2'd0; hold <= 5'd0;
      pass_start_o <= 1'b0; iact_ready_o <= 1'b1; wght_ready_o <= 1'b1; psum_select_o <= 1'b1;
    end else begin
      pass_start_o <= 1'b0;
      case (state)
        S_IDLE: begin
          iact_ready_o  <= 1'b1;
          wght_ready_o  <= 1'b1;
          psum_select_o <= 1'b1;
          if (psum_enable_i) state <= S_SEND;
          if (start) begin
            state         <= S_RUN;
            pass_start_o  <= 1'b1;
            cnt           <= '0;
            dense_beats   <= n_pass * wpc;
            iact_ready_o  <= overlap;
            wght_ready_o  <= overlap_wght;
            psum_select_o <= 1'b0;
          end else if (empty_pass) begin
            state         <= S_EMPTY;
            hold          <= EMPTY_PASS_HOLD;
            iact_ready_o  <= overlap;
            wght_ready_o  <= overlap;
            psum_select_o <= 1'b1;
          end
        end
        S_RUN: begin
          cnt <= cnt + 1'b1;
          // PE.v's sparse FSM: mux_iact_ready <= 1 once wght_data_vec reaches the last stored weight word (only when
          // the block has no FILLER after the pass's last column): the iact ready rises a cycle before WAIT
          if (csc && read_last_word_i) iact_ready_o <= 1'b1;
          if (run_end) begin
            state        <= S_WAIT;
            iact_ready_o <= 1'b1;
            wght_ready_o <= 1'b1;
            sel_wait     <= count_end ? 2'd2 : 2'd0;
          end
        end
        S_WAIT: begin
          if (sel_wait != 2'd0) sel_wait <= sel_wait - 1'b1;
          else                  psum_select_o <= 1'b1;
          if (psum_enable_i) state <= S_SEND;
        end
        S_SEND: begin
          psum_select_o <= 1'b1;
          if (!psum_enable_i) state <= S_IDLE;
        end
        S_EMPTY: begin
          if (hold != 5'd0) begin
            hold <= hold - 1'b1;
          end else begin
            iact_ready_o <= 1'b1;
            wght_ready_o <= 1'b1;
          end
          if (psum_enable_i) begin
            state        <= S_SEND;
            iact_ready_o <= 1'b1;
            wght_ready_o <= 1'b1;
          end
        end
        default: state <= S_IDLE;
      endcase
    end
  end

  // run: holds back only the start of a pass, CSC until s + 4 (first beat s + 5), dense until s + 1 (first beat
  // s + 2); high otherwise (the dense pass enters WAIT while its last two words are still being read)
  assign run_o        = ~((state == S_RUN) & (csc ? (cnt < CW'(4)) : (cnt < CW'(1))));
  assign clear_used_o = idle;
  assign rd_en_o      = psum_enable_i & (state != S_RUN);
  assign free_next_o  = ~psum_enable_i & ((state == S_IDLE) | (state == S_SEND));

  // PE.v state codes for observation
  assign state_o = (state == S_IDLE)  ? 4'd0 :
                   (state == S_WAIT)  ? 4'd7 :
                   (state == S_SEND)  ? 4'd8 :
                   (state == S_EMPTY) ? 4'd9 :
                   (cnt == '0)        ? 4'd1 :
                   (csc && cnt < CW'(5)) ? 4'(cnt + 1'b1) : 4'd6;

`ifndef SYNTHESIS
  always @(posedge clk_i) begin
    if (psum_enable_i && state == S_RUN) begin
      $error("pe_ctrl: psum_enable_i while the PE computes");
    end
    // the banks swap when the pass starts, so with overlapped passes the start must not wait for the PE
    if (overlap && compute_i && !idle) begin
      $error("pe_ctrl: start of an overlapped pass while the PE is busy (state %0d)", state);
    end
  end
`endif

endmodule
