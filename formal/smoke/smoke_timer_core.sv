// Step B smoke test: the simplest possible proof on timer_core.
// Wraps the unmodified OpenTitan timer_core and checks one rule:
//   the interrupt is only high when the timer is active AND mtime >= mtimecmp.
module smoke_timer_core (
  input         clk_i,
  input         rst_ni,
  input         active,
  input  [11:0] prescaler,
  input  [7:0]  step,
  input  [63:0] mtime,
  input  [63:0] mtimecmp0
);
  wire        tick;
  wire [63:0] mtime_d;
  wire [0:0]  intr;

  timer_core #(.N(1)) dut (
    .clk_i, .rst_ni, .active, .prescaler, .step,
    .tick, .mtime_d, .mtime,
    .mtimecmp ('{mtimecmp0}),
    .intr
  );

  // Assertion: intr high implies active and mtime >= mtimecmp.
  always @* assert (!intr[0] || (active && (mtime >= mtimecmp0)));

  // Cover (vacuity check): the interrupt can actually go high.
  always @* cover (intr[0]);
endmodule
