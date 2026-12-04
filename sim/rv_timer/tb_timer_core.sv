// Directed simulation of OpenTitan's timer_core.sv, for the tricky cases in Atlas's "unsure" gaps.
//
// This COMPLEMENTS the formal proofs; it is NOT the OpenTitan UVM testbench (that needs a commercial simulator).
// timer_core takes mtime as an INPUT; in the real rv_timer, a register holds it and loads mtime_d on every tick.
// This testbench models exactly that one feedback (mtime <= mtime_d on tick) and nothing else. The DUT is the
// unmodified timer_core.sv. Every case checks itself; a line "CHECK <case> <name> PASS|FAIL" is printed per check.
// The cycle-by-cycle waveform goes to the VCD; `case_id` in the VCD says which case each cycle belongs to.
`timescale 1ns/1ps
module tb_timer_core;
  logic        clk_i = 1'b0;
  logic        rst_ni = 1'b0;
  logic        active = 1'b0;
  logic [11:0] prescaler = 12'd0;
  logic [7:0]  step = 8'd1;
  logic        tick;
  logic [63:0] mtime_d;
  logic [63:0] mtime = 64'd0;
  logic [63:0] mtimecmp0 = 64'd0;
  logic [0:0]  intr;
  logic        load_en = 1'b0;
  logic [63:0] load_val = 64'd0;
  logic [3:0]  case_id = 4'd0;

  logic [63:0] mtimecmp [1];
  assign mtimecmp[0] = mtimecmp0;

  timer_core #(.N(1)) dut (.clk_i(clk_i), .rst_ni(rst_ni), .active(active), .prescaler(prescaler), .step(step),
                           .tick(tick), .mtime_d(mtime_d), .mtime(mtime), .mtimecmp(mtimecmp), .intr(intr));

  always #5 clk_i = ~clk_i;

  // The one piece of rv_timer modeled here: the mtime register loads mtime_d on a tick (software can also load it).
  always @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) mtime <= 64'd0;
    else if (load_en) mtime <= load_val;
    else if (tick) mtime <= mtime_d;
  end

  int fails = 0, checks = 0;
  task automatic check(input string name, input bit ok);
    checks++;
    if (!ok) fails++;
    $display("CHECK case%0d %s %s", case_id, name, ok ? "PASS" : "FAIL");
  endtask

  // Put mtime and mtimecmp0 at chosen values (as software would), without leaving a tick in flight.
  task automatic setup(input [63:0] t, input [63:0] c, input [7:0] s, input bit a);
    @(negedge clk_i);
    active = 1'b0; step = s; mtimecmp0 = c; load_en = 1'b1; load_val = t;
    @(negedge clk_i);
    load_en = 1'b0; active = a;
    #1;
  endtask

  // Start a new case on a clock edge so every waveform row is labelled with the case it belongs to.
  task automatic begin_case(input [3:0] n);
    @(negedge clk_i);
    case_id = n;
  endtask

  logic [64:0] wide;
  int i, any_intr;

  initial begin
    $dumpfile("tb_timer_core.vcd");
    $dumpvars(0, tb_timer_core);
    repeat (2) @(negedge clk_i);
    rst_ni = 1'b1;

    // ---- case 1 (G02, G18): the counter wraps at the 64-bit top -------------------------------------------
    begin_case(1);
    setup(64'hFFFF_FFFF_FFFF_FFFF, 64'd7, 8'd1, 1'b1);
    wide = {1'b0, mtime} + 65'(step);
    check("add_carries_out_of_64_bits", wide[64] == 1'b1);
    check("mtime_d_wraps_to_zero", mtime_d == 64'd0);
    check("mtime_d_below_old_mtime", mtime_d < mtime);
    @(negedge clk_i); #1;
    check("mtime_register_is_zero_after_tick", mtime == 64'd0);
    @(negedge clk_i); #1;
    check("counting_continues_after_wrap", mtime == 64'd1);
    setup(64'hFFFF_FFFF_FFFF_FFFE, 64'd7, 8'hFF, 1'b1);
    check("big_step_wraps_mod_2_64", mtime_d == 64'hFD);
    check("big_step_matches_independent_sum", mtime_d == (mtime + 64'd255));

    // ---- case 2 (G19): a big step skips past the compare value across the wrap ----------------------------
    begin_case(2);
    setup(64'hFFFF_FFFF_FFFF_FFFE, 64'hFFFF_FFFF_FFFF_FFFF, 8'd3, 1'b1);
    any_intr = 0;
    check("before_tick_mtime_below_cmp", mtime < mtimecmp0);
    check("before_tick_no_interrupt", intr == 1'b0);
    for (i = 0; i < 3; i++) begin
      if (intr[0]) any_intr++;
      @(negedge clk_i); #1;
    end
    check("after_wrap_mtime_is_small", mtime < 64'd100);
    check("target_was_skipped_no_interrupt_in_any_cycle", any_intr == 0 && intr == 1'b0);

    // ---- case 3 (G20): compare value already below mtime -> interrupt at once ------------------------------
    begin_case(3);
    setup(64'd1000, 64'd5000, 8'd0, 1'b1);
    check("cmp_above_mtime_no_interrupt", intr == 1'b0);
    @(negedge clk_i);                 // one clean cycle with the old compare value, so the waveform shows before and after
    mtimecmp0 = 64'd500; #1;          // software writes a compare value below mtime; intr is checked in the SAME cycle
    check("cmp_written_below_mtime_fires_same_cycle", intr == 1'b1);
    setup(64'h8000_0000_0000_0010, 64'h10, 8'd0, 1'b1);
    check("top_bit_set_vs_small_cmp_fires_unsigned", intr == 1'b1);
    @(negedge clk_i);
    active = 1'b0; #1;
    check("inactive_timer_does_not_fire", intr == 1'b0);

    // ---- case 4 (X01): equal values fire ------------------------------------------------------------------
    begin_case(4);
    setup(64'h1234, 64'h1234, 8'd0, 1'b1);
    check("equal_values_fire", intr == 1'b1);
    setup(64'h1233, 64'h1234, 8'd1, 1'b1);
    check("one_below_target_does_not_fire", intr == 1'b0);
    @(negedge clk_i); #1;
    check("fires_exactly_when_mtime_reaches_cmp", mtime == 64'h1234 && intr == 1'b1);
    @(negedge clk_i); #1;
    check("stays_high_above_cmp", mtime == 64'h1235 && intr == 1'b1);

    begin_case(0);
    repeat (2) @(negedge clk_i);
    $display("SUMMARY checks=%0d failures=%0d", checks, fails);
    $finish;
  end
endmodule
