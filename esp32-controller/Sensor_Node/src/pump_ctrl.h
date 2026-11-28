/*
 * Refill pump controller: Tank 2 (reserve) -> Tank 1 (main).
 * Pure logic, no Arduino calls, so it can be unit-tested on a PC.
 *
 * AUTO mode
 *   start : Tank 1 LOW for lowConfirmMs, Tank 2 not LOW, not locked,
 *           at least minOffMs since the last stop
 *   stop  : Tank 1 HIGH ("full")  |  Tank 2 LOW ("source_empty")
 *   LOCK  : ran maxRunMs without Tank 1 reaching HIGH ("timeout")
 *           or more than maxRunsPerHour starts in the last hour ("too_many_runs")
 *           -> stays off until cmdReset(), survives reboot if the caller saves it
 * Manual  : cmdOn(seconds) runs at most min(seconds, maxRunMs), same full / source_empty stops
 * OFF mode: never starts automatically (cmdAuto() to return)
 */
#pragma once
#include <stdint.h>
#include <string.h>

struct PumpConfig {
  uint32_t maxRunMs      = 120000;   // 2 min safety limit
  uint32_t minOffMs      = 60000;    // pause between runs (float bobbing)
  uint32_t lowConfirmMs  = 5000;     // Tank 1 must stay LOW this long (waves/ripples)
  uint8_t  maxRunsPerHour = 6;       // more = leak or stuck float -> lock
};

class PumpController {
 public:
  enum Mode : uint8_t { AUTO = 0, OFF = 1 };

  explicit PumpController(const PumpConfig &c = PumpConfig()) : cfg(c) {
    if (cfg.maxRunsPerHour > MAX_HISTORY) cfg.maxRunsPerHour = MAX_HISTORY;
  }

  // Restore persisted state after boot (pump is always OFF after boot).
  void restore(bool locked_, Mode mode_, const char *why) {
    locked = locked_;
    mode = mode_;
    setReason(locked_ ? why : "boot");
  }

  // Call every loop with debounced float states.
  void update(uint32_t now, bool tank1Low, bool tank2Low) {
    // track how long Tank 1 has been LOW
    if (tank1Low) {
      if (!lowSinceValid) { lowSince = now; lowSinceValid = true; }
    } else {
      lowSinceValid = false;
    }

    if (on) {
      if (!tank1Low)                      { stop(now, "full"); return; }
      if (tank2Low)                       { stop(now, "source_empty"); return; }
      if (now - startedAt >= runLimitMs)  {
        if (manual && runLimitMs < cfg.maxRunMs) { stop(now, "manual_done"); return; }
        stop(now, "timeout");
        lock("timeout");
        return;
      }
      return;
    }

    if (mode != AUTO || locked || !tank1Low || tank2Low) return;
    if (now - lowSince < cfg.lowConfirmMs) return;
    if (hasStopped && now - stoppedAt < cfg.minOffMs) return;
    if (runsLastHour(now) >= cfg.maxRunsPerHour) { lock("too_many_runs"); return; }
    start(now, false, cfg.maxRunMs);
  }

  // Manual run. Returns false + err when refused.
  bool cmdOn(uint32_t now, uint32_t seconds, bool tank1Low, bool tank2Low, const char **err) {
    const char *e = nullptr;
    if (locked)        e = "locked - send 'pump reset' first";
    else if (tank2Low) e = "Tank 2 is LOW (would run dry)";
    else if (!tank1Low) e = "Tank 1 is already full";
    if (e) { if (err) *err = e; return false; }
    uint32_t ms = seconds ? seconds * 1000UL : cfg.maxRunMs;
    if (ms > cfg.maxRunMs) ms = cfg.maxRunMs;
    if (on) stop(now, "restart");
    start(now, true, ms);
    if (err) *err = nullptr;
    return true;
  }

  void cmdOff(uint32_t now) {            // stop now and disable auto
    if (on) stop(now, "manual_off");
    if (mode != OFF) { mode = OFF; changed = true; }
  }

  void cmdAuto() {
    if (mode != AUTO) { mode = AUTO; changed = true; }
  }

  void cmdReset() {                      // clear lock and the runs counter
    if (locked) { locked = false; setReason("reset"); changed = true; }
    histCount = 0;
  }

  // ---- state for the caller ----
  bool isOn() const { return on; }
  bool isManual() const { return on && manual; }
  bool isLocked() const { return locked; }
  Mode getMode() const { return mode; }
  const char *getReason() const { return reason; }
  uint32_t runSeconds(uint32_t now) const { return on ? (now - startedAt) / 1000UL : 0; }
  uint32_t lastRunSeconds() const { return lastRunMs / 1000UL; }

  uint8_t runsLastHour(uint32_t now) const {
    uint8_t n = 0;
    for (uint8_t i = 0; i < histCount; i++)
      if (now - history[i] < 3600000UL) n++;
    return n;
  }

  // true once after any change of on/off, mode or lock (then cleared)
  bool takeChanged() { bool c = changed; changed = false; return c; }

 private:
  static const uint8_t MAX_HISTORY = 16;
  PumpConfig cfg;
  bool on = false, manual = false, locked = false, changed = false;
  bool lowSinceValid = false, hasStopped = false;
  Mode mode = AUTO;
  uint32_t startedAt = 0, stoppedAt = 0, lowSince = 0, runLimitMs = 0, lastRunMs = 0;
  uint32_t history[MAX_HISTORY] = {0};
  uint8_t histCount = 0;
  char reason[16] = "boot";

  void setReason(const char *r) {
    strncpy(reason, r ? r : "", sizeof(reason) - 1);
    reason[sizeof(reason) - 1] = 0;
  }

  void start(uint32_t now, bool isManual_, uint32_t limitMs) {
    on = true; manual = isManual_; startedAt = now; runLimitMs = limitMs;
    setReason(isManual_ ? "manual" : "auto_low");
    // remember start time (drop oldest when full)
    if (histCount == MAX_HISTORY) {
      memmove(history, history + 1, (MAX_HISTORY - 1) * sizeof(uint32_t));
      histCount--;
    }
    history[histCount++] = now;
    changed = true;
  }

  void stop(uint32_t now, const char *why) {
    on = false; manual = false; stoppedAt = now; hasStopped = true;
    lastRunMs = now - startedAt;
    setReason(why);
    changed = true;
  }

  void lock(const char *why) {
    locked = true; setReason(why); changed = true;
  }
};
