# Atlas gap report: rv_timer

Candidate gaps only. Nothing here is confirmed until you review it in step M.

- Rules checked: **46**   Gaps listed: **25** (on 24 rules)
- Rule with no testpoint: **23**
- Rule whose testpoints never touch it in code: **0**
- Rule whose RTL signal no scoreboard, covergroup or assertion observes: **2**
- Rules observed by a formal assertion: **0** (0 assertion hits in sva/ and fpv/)
- Rules not judged for observation (the AI gave them no RTL signal): **7**
- Evidence links step K could not decide (shared library tests / no register): **10**

## Rule with no testpoint (23)

### G01  R06: The timer counter is 64 bits wide.

- **Rule quote** (opentitan/hw/ip/rv_timer/data/rv_timer.hjson:120): "The timer has a 64-bit counter"
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: cfg0, timer_v_lower0, timer_v_upper0; RTL signals: rv_timer.hw2reg.timer_v_upper0.d, rv_timer.mtime, timer_core.mtime_d
- Scoreboard/coverage lines naming those registers: 16
  - `env/rv_timer_env_cov.sv:22`  cp_step: coverpoint step {
  - `env/rv_timer_env_cov.sv:24`  bins step[16] = {[1:max_step-1]};
  - `env/rv_timer_scoreboard.sv:82`  (!uvm_re_match("cfg*", csr_name)): begin

### G02  R07: The timer counter wraps around when it overflows.

- **Rule quote** (opentitan/hw/ip/rv_timer/data/rv_timer.hjson:120): "The timer has a 64-bit counter that wraps."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: cfg0, timer_v_lower0, timer_v_upper0; RTL signals: timer_core.mtime_d
- Scoreboard/coverage lines naming those registers: 16
  - `env/rv_timer_env_cov.sv:22`  cp_step: coverpoint step {
  - `env/rv_timer_env_cov.sv:24`  bins step[16] = {[1:max_step-1]};
  - `env/rv_timer_scoreboard.sv:82`  (!uvm_re_match("cfg*", csr_name)): begin

### G03  R08: The timer compare register is 64 bits wide.

- **Rule quote** (opentitan/hw/ip/rv_timer/data/rv_timer.hjson:125): "The timer has a 64-bit compare register"
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0; RTL signals: rv_timer.mtimecmp, timer_core.mtimecmp
- Scoreboard/coverage lines naming those registers: 2
  - `env/rv_timer_scoreboard.sv:102`  (!uvm_re_match("compare_lower*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:123`  (!uvm_re_match("compare_upper*", csr_name)): begin

### G04  R13: The implementation connects only one timer for one hart, even though the number of timers and harts is configurable.

- **Rule quote** (opentitan/hw/ip/rv_timer/README.md:26): "the implementation currently only connects up one timer for one hart."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0; RTL signals: rv_timer.intr_timer_expired_hart0_timer0_o, rv_timer.mtimecmp
- Scoreboard/coverage lines naming those registers: 2
  - `env/rv_timer_scoreboard.sv:102`  (!uvm_re_match("compare_lower*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:123`  (!uvm_re_match("compare_upper*", csr_name)): begin

### G05  R16: The timer does not support low-power modes and assumes its clock is never turned off or changed while it is running.

- **Rule quote** (opentitan/hw/ip/rv_timer/README.md:35): "the timer doesn't consider low-power modes and assumes the clock is neither turned off nor changed during runtime."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: none given
- Scoreboard/coverage lines naming those registers: 0

### G06  R22: With a 48MHz clock a prescaler value of 47, and with a 200MHz clock a prescaler value of 199, results in one tick every 1us.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/theory_of_operation.md:24): "a prescaler value of **47** for 48MHz and **199** for 200MHz will generate a 1us tick."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: none given
- Scoreboard/coverage lines naming those registers: 0

### G07  R23: This version of the timer operates from a single fixed clock.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/theory_of_operation.md:26): "In this version, the timer only supports a single fixed clock"
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: none given
- Scoreboard/coverage lines naming those registers: 0

### G08  R24: Each hart has its own tick generator and counter, so the number of prescalers, steps and mtime registers equals the number of harts.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/theory_of_operation.md:32): "Each hart has a set of tick generator and counter."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: cfg0, ctrl, timer_v_lower0, timer_v_upper0; RTL signals: rv_timer.mtime_d, rv_timer.prescaler, rv_timer.tick
- Scoreboard/coverage lines naming those registers: 26
  - `env/rv_timer_env_cov.sv:22`  cp_step: coverpoint step {
  - `env/rv_timer_env_cov.sv:24`  bins step[16] = {[1:max_step-1]};
  - `env/rv_timer_env_cov.sv:27`  cp_prescale: coverpoint prescale {

### G09  R25: Each hart may have multiple sets of mtimecmp registers, comparator logic and expire interrupt signals.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/theory_of_operation.md:35): "Each hart can have multiple sets of `mtimecmp`, comparator logic, and expire interrupt signals."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0, ctrl, timer_v_lower0, timer_v_upper0; RTL signals: rv_timer.mtimecmp, timer_core.intr
- Scoreboard/coverage lines naming those registers: 9
  - `env/rv_timer_scoreboard.sv:73`  (!uvm_re_match("ctrl*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:76`  en_timers[i][j] = get_reg_fld_mirror_value(ral, "ctrl", $sformatf("active_%0d", j));
  - `env/rv_timer_scoreboard.sv:88`  (!uvm_re_match("timer_v_lower*", csr_name)): begin

### G10  R26: This version of the timer IP is configured with exactly one hart and one timer per hart.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/theory_of_operation.md:36): "This version of the IP is fixed to have one Hart and one Timer per Hart."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: rv_timer.intr_timer_expired_hart0_timer0_o
- Scoreboard/coverage lines naming those registers: 0

### G11  R31: Software must configure the prescaler and step fields before activating the timer.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:5): "Software is expected to configure `prescaler` and `step` before activating the timer."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: none given
- Scoreboard/coverage lines naming those registers: 0

### G12  R32: To change the prescaler or step fields, software must first de-activate the timer.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:7): "If software wants to change these fields, it should de-activate the timer and then proceed."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: none given
- Scoreboard/coverage lines naming those registers: 0

### G13  R33: The timer value registers and the compare registers are each 64 bits wide.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:12): "The timer IP has 64-bit timer value registers and 64-bit compare registers."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0, timer_v_lower0, timer_v_upper0; RTL signals: rv_timer.mtime, rv_timer.mtimecmp
- Scoreboard/coverage lines naming those registers: 7
  - `env/rv_timer_scoreboard.sv:88`  (!uvm_re_match("timer_v_lower*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:91`  ral, $sformatf("timer_v_lower%0d", i), "v");
  - `env/rv_timer_scoreboard.sv:95`  (!uvm_re_match("timer_v_upper*", csr_name)): begin

### G14  R34: The timer register interface uses a 32-bit data width, so a 64-bit value cannot be accessed in a single request.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:13): "register interface, however, is set to 32-bit data width."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: cfg0, timer_v_lower0, timer_v_upper0; RTL signals: rv_timer.hw2reg.timer_v_lower0.d, rv_timer.hw2reg.timer_v_upper0.d
- Scoreboard/coverage lines naming those registers: 16
  - `env/rv_timer_env_cov.sv:22`  cp_step: coverpoint step {
  - `env/rv_timer_env_cov.sv:24`  bins step[16] = {[1:max_step-1]};
  - `env/rv_timer_scoreboard.sv:82`  (!uvm_re_match("cfg*", csr_name)): begin

### G15  R35: The timer provides no latching or blocking mechanism to keep the 64-bit timer value consistent across two separate 32-bit reads.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:17): "The IP doesn't have a latching or blocking mechanism to avoid this issue."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: none given
- Scoreboard/coverage lines naming those registers: 0

### G16  R36: After software modifies mtime, it must write mtimecmp afterwards to clear any pending interrupt condition.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:67): "If the value of `mtime` is modified in this manner then `mtimecmp` shall be written after `mtime` in order to clear any pending interrupt condition."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0; RTL signals: rv_timer.mtimecmp_update
- Scoreboard/coverage lines naming those registers: 2
  - `env/rv_timer_scoreboard.sv:102`  (!uvm_re_match("compare_lower*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:123`  (!uvm_re_match("compare_upper*", csr_name)): begin

### G17  R37: The comparison between mtime and mtimecmp is unsigned.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:73): "because an unsigned comparison is done between `mtime` and `mtimecmp`"
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0, ctrl, timer_v_lower0, timer_v_upper0; RTL signals: timer_core.intr, timer_core.mtime, timer_core.mtimecmp
- Scoreboard/coverage lines naming those registers: 9
  - `env/rv_timer_scoreboard.sv:73`  (!uvm_re_match("ctrl*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:76`  en_timers[i][j] = get_reg_fld_mirror_value(ral, "ctrl", $sformatf("active_%0d", j));
  - `env/rv_timer_scoreboard.sv:88`  (!uvm_re_match("timer_v_lower*", csr_name)): begin

### G18  R39: On reaching the end of the 64-bit range, mtime wraps to zero and continues to increment.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:80): "`mtime` value could wrap to zero (and continue to increment)"
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: cfg0, timer_v_lower0, timer_v_upper0; RTL signals: timer_core.mtime_d
- Scoreboard/coverage lines naming those registers: 16
  - `env/rv_timer_env_cov.sv:22`  cp_step: coverpoint step {
  - `env/rv_timer_env_cov.sv:24`  bins step[16] = {[1:max_step-1]};
  - `env/rv_timer_scoreboard.sv:82`  (!uvm_re_match("cfg*", csr_name)): begin

### G19  R40: With a step value above 1, a single tick can carry mtime from below mtimecmp past the end of the 64-bit range, skipping the comparison value so that no interrupt is raised.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:82): "one tick can also carry `mtime` from below `mtimecmp` past the end of the range, so `mtime` skips the comparison value and the interrupt is not raised."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: cfg0, compare_lower0_0, compare_upper0_0, ctrl, timer_v_lower0, timer_v_upper0; RTL signals: timer_core.intr, timer_core.mtime_d
- Scoreboard/coverage lines naming those registers: 20
  - `env/rv_timer_env_cov.sv:22`  cp_step: coverpoint step {
  - `env/rv_timer_env_cov.sv:24`  bins step[16] = {[1:max_step-1]};
  - `env/rv_timer_scoreboard.sv:73`  (!uvm_re_match("ctrl*", csr_name)): begin

### G20  R41: If mtimecmp is set to a value smaller than the current mtime, an interrupt is signaled immediately.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:88): "it would make `mtime` greater than `mtimecmp` and immediately signal an interrupt."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0, ctrl, timer_v_lower0, timer_v_upper0; RTL signals: timer_core.intr
- Scoreboard/coverage lines naming those registers: 9
  - `env/rv_timer_scoreboard.sv:73`  (!uvm_re_match("ctrl*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:76`  en_timers[i][j] = get_reg_fld_mirror_value(ral, "ctrl", $sformatf("active_%0d", j));
  - `env/rv_timer_scoreboard.sv:88`  (!uvm_re_match("timer_v_lower*", csr_name)): begin

### G21  R42: For any nonzero step, the last value of mtime before it wraps is always at least 0xFFFF_FFFF_FFFF_FFFF - step + 1, so a mtimecmp set to that value is always reached.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:96): "Setting `mtimecmp` to `0xFFFF_FFFF_FFFF_FFFF - step + 1` works for any nonzero `step`, since the last value of `mtime` before it wraps is always at least that large."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: none found; RTL signals: none given
- Scoreboard/coverage lines naming those registers: 0

### G22  R45: Updating the memory-mapped mtimecmp registers clears the timer interrupt.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:105): "requires the interrupt to be cleared by updating `mtimecmp` memory-mapped CSRs."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0, intr_state0; RTL signals: rv_timer.hw2reg.intr_state0.d, rv_timer.mtimecmp_update
- Scoreboard/coverage lines naming those registers: 5
  - `env/rv_timer_scoreboard.sv:50`  if (!uvm_re_match("intr_state*", csr_name)) begin
  - `env/rv_timer_scoreboard.sv:52`  if (csr_name == $sformatf("intr_state%0d", i)) begin
  - `env/rv_timer_scoreboard.sv:102`  (!uvm_re_match("compare_lower*", csr_name)): begin

### G23  R46: A write to either COMPARE_LOWER0_0 or COMPARE_UPPER0_0 can clear the timer interrupt source.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/programmers_guide.md:106): "In this case both [`COMPARE_LOWER0_0`](../../spi_device/data/spi_device.hjson#compare_lower0_0) and [`COMPARE_UPPER0_0`](../../spi_device/data/spi_device.hjson#compare_upper0_0) can clear the interrupt source."
- **What is missing:** no testpoint was linked to this rule (the AI found none whose text covers it)
- **Searched:** all testpoints in the testplans (step J, AI); none passed the quote check
- Registers behind the rule: compare_lower0_0, compare_upper0_0; RTL signals: rv_timer.mtimecmp_update, rv_timer.reg2hw.compare_lower0_0.qe, rv_timer.reg2hw.compare_upper0_0.qe
- Scoreboard/coverage lines naming those registers: 2
  - `env/rv_timer_scoreboard.sv:102`  (!uvm_re_match("compare_lower*", csr_name)): begin
  - `env/rv_timer_scoreboard.sv:123`  (!uvm_re_match("compare_upper*", csr_name)): begin

## Rule whose testpoints never touch it in code (0)

None found.

## Rule whose RTL signal no scoreboard, covergroup or assertion observes (2)

### G24  R09: The block implements an end-to-end bus integrity scheme as a security countermeasure.

- **Rule quote** (opentitan/hw/ip/rv_timer/data/rv_timer.hjson:132): "End-to-end bus integrity scheme."
- **What is missing:** no scoreboard line, covergroup line or assertion names this rule's registers or signals
- **Searched:** rv_timer_scoreboard.sv, rv_timer_env_cov.sv, rv_timer_bind.sv, rv_timer_bind_fpv.sv, rv_timer_core_assert_fpv.sv, rv_timer_interrupts_assert_fpv.sv for registers (none) and signals rv_timer.alert_tx_o, rv_timer.alerts, rv_timer.tl_i: 0 hits

### G25  R26: This version of the timer IP is configured with exactly one hart and one timer per hart.

- **Rule quote** (opentitan/hw/ip/rv_timer/doc/theory_of_operation.md:36): "This version of the IP is fixed to have one Hart and one Timer per Hart."
- **What is missing:** no scoreboard line, covergroup line or assertion names this rule's registers or signals
- **Searched:** rv_timer_scoreboard.sv, rv_timer_env_cov.sv, rv_timer_bind.sv, rv_timer_bind_fpv.sv, rv_timer_core_assert_fpv.sv, rv_timer_interrupts_assert_fpv.sv for registers (none) and signals rv_timer.intr_timer_expired_hart0_timer0_o: 0 hits
