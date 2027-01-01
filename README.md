# Baby Feed Timer for Home Assistant (HACS)

A native Home Assistant custom integration for [Baby Feed Timer](https://play.google.com/store/apps/details?id=com.fehnerssoftware.babyfeedtimer) (Fehners Software) that lets you **log baby activities directly from Home Assistant** (smart buttons, NFC tags, dashboards, voice) and **monitor daily totals & last-event sensors**—syncing automatically with your iPhone and Android Baby Feed Timer apps.

## Features

- **Direct Cloud Sync (No spare phone or UI automation):** Writes directly to `syncserver1.fehnerssoftware.com` using the app's lock/upload sync protocol, with automatic lock release on errors and backoff retry if a phone is mid-sync.
- **Lock-Free Polling:** Reads sensor data from `my.babyfeedtimer.app` using `ETag` / `304 Not Modified` caching so polling never contends with your phones' sync lock.
- **Native HA Actions:**
  - `baby_feed_timer.log_diaper` (`wet`, `dirty`, `wet_and_dirty`)
  - `baby_feed_timer.log_bottle` (`amount_ml` or `amount_oz`, `formula` or `breast_milk`)
  - `baby_feed_timer.update_last_bottle_amount` (`amount_ml`, `amount_oz`, or relative `add_ml` — atomically updates the most recent bottle feed while preserving its original timestamp, milk type, and notes)
  - `baby_feed_timer.log_breast_feed` (`left`, `right`, or `both` with durations)
  - `baby_feed_timer.log_express` (pumping volume + side + duration)
  - `baby_feed_timer.log_sleep` (duration or start/end timestamps)
  - `baby_feed_timer.log_solid` (food + reaction)
  - `baby_feed_timer.log_growth` (weight kg / length cm)
  - `baby_feed_timer.start_timer` / `stop_timer` / `cancel_timer` (persistent across HA restarts for `feed_left`, `feed_right`, and `sleep`)
  - `baby_feed_timer.delete_log` (deletes by `sync_id`, or omits `sync_id` to undo the last HA-created log!)
  - `baby_feed_timer.refresh`
- **Native HA Controls (per child device — ready for Dashboards & Voice Assistant Expose):**
  - `Log Wet Diaper`, `Log Dirty Diaper`, `Log Wet and Dirty Diaper` (`button`)
  - `Bottle Feed Amount` (`number`, mL, persisted across restarts) + `Bottle Milk Type` (`select`, `formula` / `breast_milk`) + `Log Bottle Feed` (`button`)
  - `Undo Last Log` (`button`)
- **Native HA Sensors (per child device):**
  - `Last Feed`, `Last Feed Summary` (voice-friendly relative-time summary in mL of the last feed, plus previous feed if within 2 hours, and today's total), `Last Diaper`, `Last Sleep` (timestamp + rich attributes)
  - `Bottle Volume Today` (`mL`, with `amount_oz` & count attributes)
  - `Feeds Today`, `Diapers Today` (with wet/dirty/mixed breakdown), `Sleep Today`
  - `Active Timer` (`idle`, `feed_left`, `feed_right`, `sleep`)
  - `Last Log Sync ID` (diagnostic sensor for 1-tap Undo buttons)

---

## Step 1 (Optional): Smoke-Test Locally Before Deploying

You can verify live sync against your phone from your PC first (no extra `pip` packages needed):

1. Copy `.env.example` to `.env` (gitignored) and enter your Baby Feed Timer email & password (`More → My Account` in the mobile app).
2. Run a read-only check:
   ```bash
   python scripts/test_sync.py check
   ```
3. Run a safe create + verify + delete round-trip:
   ```bash
   python scripts/test_sync.py test-roundtrip
   ```
   Open Baby Feed Timer on your phone to confirm the tagged test wet diaper appears, then press `Enter` to delete it cleanly.

---

## Step 2: Deploy to Home Assistant OS (Raspberry Pi) via HACS

1. **Add as a Custom Repository in HACS:**
   - In Home Assistant, open **HACS → Integrations** (or **HACS → ⋮ Custom repositories**).
   - Paste `https://github.com/alluneediswill/ha-baby-feed-timer`, choose category **Integration**, and click **Add**.
   - Search for **Baby Feed Timer** in HACS and click **Download**.
2. **Restart Home Assistant:**
   - Go to **Developer Tools → Restart** (or **Settings → System → Restart**).
3. **Configure via the UI:**
   - Go to **Settings → Devices & Services → + Add Integration → Baby Feed Timer**.
   - Enter your Baby Feed Timer email & password.
   - If you have multiple children, pick the child from the dropdown (single-child accounts auto-configure immediately).
4. **Adjust Polling Interval (Optional):**
   - Click **Configure** on the Baby Feed Timer integration card to change the lock-free polling interval (default `3600s` / 1 hour, minimum `60s`).

---

## Example Home Assistant Automations

### 1. Changing Table Smart Button (Single = Wet, Double = Dirty, Hold = Wet & Dirty)

```yaml
alias: Nursery Changing Table Button -> Baby Feed Timer
mode: single
trigger:
  - platform: state
    entity_id: sensor.changing_table_button_action
    to:
      - single
      - double
      - hold
action:
  - choose:
      - conditions: "{{ trigger.to_state.state == 'single' }}"
        sequence:
          - action: baby_feed_timer.log_diaper
            data:
              condition: wet
      - conditions: "{{ trigger.to_state.state == 'double' }}"
        sequence:
          - action: baby_feed_timer.log_diaper
            data:
              condition: dirty
      - conditions: "{{ trigger.to_state.state == 'hold' }}"
        sequence:
          - action: baby_feed_timer.log_diaper
            data:
              condition: wet_and_dirty
  - action: notify.mobile_app_your_phone
    data:
      title: Baby Feed Timer
      message: "Logged {{ trigger.to_state.state }} diaper change."
```

### 2. Quick Bottle Log Button (4 oz Formula)

```yaml
action: baby_feed_timer.log_bottle
data:
  amount_oz: 4
  milk_type: formula
```

### 3. Update Last Bottle Feed Amount (Exact or Top-Up)

```yaml
# Set exact amount:
action: baby_feed_timer.update_last_bottle_amount
data:
  amount_ml: 150

# Or add a top-up (+30 mL) to the existing last bottle:
action: baby_feed_timer.update_last_bottle_amount
data:
  add_ml: 30
```

### 4. Undo Last Home Assistant Log

```yaml
action: baby_feed_timer.delete_log
data: {}
```

---

## Running Unit Tests

```bash
python -m unittest discover -s tests -v
```
