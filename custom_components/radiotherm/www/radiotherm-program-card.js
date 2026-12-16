const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const DAY_LABELS = {
  mon: "Monday",
  tue: "Tuesday",
  wed: "Wednesday",
  thu: "Thursday",
  fri: "Friday",
  sat: "Saturday",
  sun: "Sunday",
};
const MAX_PERIODS = 4;
const WRITE_PACE_MS = 1500;
const AUTO_REFRESH_MIN_MS = 60000;
const AUTO_REFRESH_MAX_MS = 600000;
const PRESET_LABELS = {
  home: "Home",
  alternate: "Alternate",
  away: "Away",
  holiday: "Holiday",
  default: "Default",
};
const PRESET_CHANGE_REFRESH_MS = 5000;
const PRESET_RETRY_MS = 5000;
const PRESET_REFRESH_ATTEMPTS = 4;

const CSS_TEXT = `
  ha-card {
    padding: 12px 16px 16px;
  }
  .header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .title {
    font-size: 1.1em;
    font-weight: 500;
  }
  .tabs {
    display: flex;
    gap: 4px;
  }
  .tab {
    border: 1px solid var(--divider-color, #ddd);
    background: transparent;
    color: var(--primary-text-color);
    border-radius: 16px;
    padding: 4px 14px;
    cursor: pointer;
    font: inherit;
  }
  .tab.active.heat {
    background: var(--accent-color, #ff9800);
    border-color: transparent;
    color: var(--text-primary-color, #fff);
  }
  .tab.active.cool {
    background: var(--state-climate-cool-color, #2196f3);
    border-color: transparent;
    color: var(--text-primary-color, #fff);
  }
  .meta {
    display: flex;
    align-items: center;
    gap: 10px;
    margin: 6px 0 4px;
    color: var(--secondary-text-color);
    font-size: 0.85em;
  }
  .batch {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 6px 0;
    padding: 6px 10px;
    border-radius: 8px;
    background: var(--secondary-background-color, #f5f5f5);
    font-size: 0.9em;
  }
  .poll.slow {
    color: var(--warning-color, #ff9800);
    font-weight: 500;
  }
  .empty {
    padding: 14px 4px;
    color: var(--secondary-text-color);
  }
  .days {
    display: flex;
    flex-direction: column;
  }
  .day {
    border-top: 1px solid var(--divider-color, #eee);
  }
  .day-head {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 9px 2px;
    cursor: pointer;
    user-select: none;
  }
  .day-name {
    width: 90px;
    font-weight: 500;
    flex-shrink: 0;
  }
  .day-summary {
    flex: 1;
    color: var(--secondary-text-color);
    font-size: 0.9em;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .badge {
    flex: 1;
    font-size: 0.8em;
    padding: 1px 8px;
    border-radius: 10px;
    background: var(--warning-color, #ffa726);
    color: var(--text-primary-color, #fff);
    width: fit-content;
  }
  .chevron {
    color: var(--secondary-text-color);
  }
  .day-body {
    padding: 2px 2px 10px 98px;
  }
  .period {
    padding: 3px 0;
  }
  .edit-row {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 3px 0;
  }
  .edit-row input[type="time"] {
    width: 100px;
  }
  .edit-row input[type="number"] {
    width: 70px;
  }
  .edit-row input {
    padding: 4px 6px;
    border: 1px solid var(--divider-color, #ccc);
    border-radius: 4px;
    background: var(--card-background-color);
    color: var(--primary-text-color);
    font: inherit;
  }
  .unit {
    color: var(--secondary-text-color);
  }
  .row-actions {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 8px;
  }
  .spacer {
    flex: 1;
  }
  button.small {
    border: 1px solid var(--divider-color, #ccc);
    background: transparent;
    color: var(--primary-text-color);
    border-radius: 14px;
    padding: 4px 12px;
    cursor: pointer;
    font: inherit;
    font-size: 0.85em;
    display: inline-flex;
    align-items: center;
    gap: 2px;
  }
  button.small:disabled {
    opacity: 0.5;
    cursor: default;
  }
  button.primary {
    background: var(--primary-color);
    border-color: transparent;
    color: var(--text-primary-color, #fff);
  }
  button.danger {
    color: var(--error-color, #db4437);
  }
`;

function pad2(n) {
  return String(n).padStart(2, "0");
}

function timeInputValue(h, m) {
  return `${pad2(h)}:${pad2(m)}`;
}

function fmtTime(h, m) {
  const suffix = h < 12 ? "AM" : "PM";
  let hour = h % 12;
  if (hour === 0) hour = 12;
  return `${hour}:${pad2(m)} ${suffix}`;
}

function fmtReadTime(value) {
  if (!value) return "never";
  const date = new Date(value);
  if (isNaN(date)) return value;
  return date.toLocaleString([], {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function fmtPeriod(p) {
  return `${fmtTime(p.hour, p.minute)} ${p.temp}°`;
}

function summarize(periods) {
  if (!periods || periods.length === 0) return "no data";
  return periods.map(fmtPeriod).join("  |  ");
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on") && typeof value === "function")
      node.addEventListener(key.slice(2), value);
    else if (key.startsWith("on")) continue;
    else if (key === "disabled") {
      if (value) node.disabled = true;
    } else node.setAttribute(key, String(value));
  }
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(child);
  }
  return node;
}

class RadiothermProgramCard extends HTMLElement {
  static getStubConfig() {
    return { entity: "climate.thermostat" };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this.config = null;
    this._mode = "heat";
    this._edit = {};
    this._open = {};
    this._staged = { heat: {}, cool: {} };
    this._writing = false;
    this._writingProgress = null;
    this._batchError = null;
    this._signature = null;
    this._refreshing = null;
    this._refreshError = null;
    this._autoTimer = null;
    this._autoAt = null;
    this._autoAttempt = 0;
    this._lastPreset = null;
    this._presetTimer = null;
    this._presetAttempts = 0;
  }

  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("You must define a climate entity");
    }
    this.config = config;
    this._mode = "heat";
    this._edit = {};
    this._staged = { heat: {}, cool: {} };
    this._open = {};
    this._writing = false;
    this._writingProgress = null;
    this._batchError = null;
    this._signature = null;
    this._refreshing = null;
    this._refreshError = null;
    this._autoTimer = null;
    this._autoAt = null;
    this._autoAttempt = 0;
    this._lastPreset = null;
    this._presetTimer = null;
    this._presetAttempts = 0;
    this._render();
  }

  disconnectedCallback() {
    if (this._autoTimer) {
      clearTimeout(this._autoTimer);
      this._autoTimer = null;
      this._autoAt = null;
    }
    if (this._presetTimer) {
      clearTimeout(this._presetTimer);
      this._presetTimer = null;
    }
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  get hass() {
    return this._hass;
  }

  getCardSize() {
    return 8;
  }

  get _deviceId() {
    return this._hass?.entities?.[this.config.entity]?.device_id;
  }

  _programIdMatches(eid, uniqueId, mode) {
    const a = `_program_${mode}`;
    const b = `_${mode}_program`;
    return (
      eid.endsWith(a) ||
      eid.endsWith(b) ||
      (!!uniqueId && (uniqueId.endsWith(a) || uniqueId.endsWith(b)))
    );
  }

  _findSensor(mode) {
    const override =
      mode === "heat" ? this.config.heat_entity : this.config.cool_entity;
    if (override) return override;
    const entities = this._hass?.entities || {};
    const dev = this._deviceId;
    if (dev) {
      for (const [eid, ent] of Object.entries(entities)) {
        if (
          ent.device_id === dev &&
          this._programIdMatches(eid, ent.unique_id, mode)
        ) {
          return eid;
        }
      }
    }
    for (const [eid, ent] of Object.entries(entities)) {
      if (this._programIdMatches(eid, ent?.unique_id, mode)) return eid;
    }
    for (const eid of Object.keys(this._hass?.states || {})) {
      if (this._programIdMatches(eid, null, mode)) return eid;
    }
    return null;
  }

  _programHints() {
    const ids = Object.keys(this._hass?.states || {});
    const withProgram = ids.filter((eid) => eid.includes("program"));
    if (withProgram.length === 0) {
      return `none among ${ids.length} entities`;
    }
    return withProgram.slice(0, 6).join(", ");
  }

  _programData(mode) {
    const eid = this._findSensor(mode);
    if (!eid) return null;
    const st = this._hass?.states?.[eid];
    if (!st || st.state === "unavailable" || st.state === "unknown") return null;
    return st.attributes?.program || null;
  }

  _lastRead(mode) {
    const eid = this._findSensor(mode);
    return eid ? this._hass?.states?.[eid]?.state : null;
  }

  _pollStatus() {
    const poll = this._pollInfo();
    if (!poll.interval) return null;
    const backedOff = poll.count > 0;
    return el("span", {
      class: backedOff ? "poll slow" : "poll",
      title: backedOff
        ? `The thermostat missed ${poll.count} update(s); polling slowed down to recover`
        : "How often the integration polls the thermostat",
      text: `Poll: ${poll.interval}s${backedOff ? ` (x${poll.count})` : ""}`,
    });
  }

  _refresh(mode) {
    if (this._refreshing) return;
    if (!this._hass) {
      this._refreshError = "Home Assistant connection not ready yet";
      this._render();
      return;
    }
    this._refreshing = mode;
    this._refreshError = null;
    this._render();
    const done = (err) => {
      this._refreshing = null;
      if (err) {
        this._refreshError = String((err && err.message) || err);
      }
      this._update();
      this._render();
    };
    let call;
    try {
      if (typeof this._hass.callService === "function") {
        call = Promise.resolve(
          this._hass.callService("radiotherm", "get_program", {
            entity_id: [this.config.entity],
            mode: mode,
          })
        );
      } else if (
        this._hass.connection &&
        typeof this._hass.connection.sendMessagePromise === "function"
      ) {
        call = this._hass.connection.sendMessagePromise({
          type: "call_service",
          domain: "radiotherm",
          service: "get_program",
          target: { entity_id: [this.config.entity] },
          return_response: false,
        });
      } else {
        call = Promise.reject(
          new Error("No service-call method available in this frontend")
        );
      }
    } catch (err) {
      call = Promise.reject(err);
    }
    call.then(() => done()).catch((err) => done(err));
    return call.then(
      () => undefined,
      () => undefined
    );
  }

  _missingModes() {
    const missing = [];
    for (const mode of ["heat", "cool"]) {
      const program = this._programData(mode);
      if (!program) {
        missing.push(mode);
      } else if (
        DAYS.some((day) => !(program[day] || []).length)
      ) {
        missing.push(mode);
      }
    }
    return missing;
  }

  _scheduleAutoRefresh() {
    const missing = this._missingModes();
    if (!missing.length) {
      if (this._autoTimer) {
        clearTimeout(this._autoTimer);
        this._autoTimer = null;
      }
      this._autoAt = null;
      this._autoAttempt = 0;
      return;
    }
    if (this._autoTimer) return;
    const delay = Math.min(
      AUTO_REFRESH_MIN_MS * 2 ** this._autoAttempt,
      AUTO_REFRESH_MAX_MS
    );
    this._autoAt = Date.now() + delay;
    this._autoTimer = setTimeout(() => {
      this._autoTimer = null;
      this._autoAt = null;
      this._runAutoRefresh(missing);
    }, delay);
  }

  _runAutoRefresh(missing) {
    if (!this.isConnected) return;
    if (this._refreshing || this._writing) {
      this._scheduleAutoRefresh();
      return;
    }
    this._autoAttempt += 1;
    const mode = missing.includes(this._mode) ? this._mode : missing[0];
    this._refresh(mode);
  }

  _autoStatus() {
    if (!this._autoAt) return null;
    const secs = Math.max(0, Math.round((this._autoAt - Date.now()) / 1000));
    return el("span", {
      class: "poll slow",
      title:
        "Some schedule data is missing; the card re-reads it from the " +
        "thermostat automatically and backs off if the device stays busy",
      text: `Auto: ${secs}s`,
    });
  }

  _pollInfo() {
    const attrs = this._hass?.states?.[this.config.entity]?.attributes;
    if (!attrs) return { interval: null, count: 0 };
    return {
      interval: attrs.polling_interval ?? null,
      count: attrs.polling_backoff ?? 0,
    };
  }

  get _cardTitle() {
    if (this.config.title) return this.config.title;
    const device = this._deviceId
      ? this._hass?.devices?.[this._deviceId]
      : null;
    const name =
      device?.name_by_user ||
      device?.name ||
      this._hass?.states?.[this.config.entity]?.attributes?.friendly_name;
    if (!name) return "Thermostat schedule";
    const preset = this._presetLabel(this._activePreset());
    return preset ? `${name} Schedule - ${preset}` : `${name} Schedule`;
  }

  _presetLabel(preset) {
    if (!preset) return null;
    if (preset === "hold") return "Hold";
    return PRESET_LABELS[preset] || preset;
  }

  _activePreset() {
    return (
      this._hass?.states?.[this.config.entity]?.attributes?.preset_mode || null
    );
  }

  _presetChip() {
    const preset = this._activePreset();
    if (!preset) return null;
    if (preset === "hold") {
      return el("span", {
        class: "poll slow",
        title:
          "The thermostat is holding its setpoint; the schedule below is " +
          "stored but not being followed until hold is released",
        text: "Hold",
      });
    }
    const label = this._presetLabel(preset);
    return el("span", {
      class: "poll",
      title:
        "The card reads and edits the schedule of the active program slot " +
        "(the selected preset)",
      text: label,
    });
  }

  _schedulePresetTick(delay) {
    if (this._presetTimer) clearTimeout(this._presetTimer);
    this._presetTimer = setTimeout(() => {
      this._presetTimer = null;
      this._presetRefreshTick();
    }, delay);
  }

  _presetRefreshTick() {
    if (!this.isConnected) return;
    if (this._refreshing || this._writing) {
      this._schedulePresetTick(PRESET_RETRY_MS);
      return;
    }
    const attempt = this._presetAttempts || 0;
    const before = JSON.stringify([
      this._programData("heat"),
      this._programData("cool"),
    ]);
    this._refresh("heat")
      .then(() => this._refresh("cool"))
      .then(() => {
        if (!this.isConnected) return;
        const after = JSON.stringify([
          this._programData("heat"),
          this._programData("cool"),
        ]);
        if (after === before && attempt + 1 < PRESET_REFRESH_ATTEMPTS) {
          this._presetAttempts = attempt + 1;
          this._schedulePresetTick(PRESET_RETRY_MS);
        } else {
          this._presetAttempts = 0;
        }
      })
      .catch(() => {
        if (attempt + 1 < PRESET_REFRESH_ATTEMPTS) {
          this._presetAttempts = attempt + 1;
          this._schedulePresetTick(PRESET_RETRY_MS);
        } else {
          this._presetAttempts = 0;
        }
      });
  }

  _update() {
    if (!this._hass || !this.config) return;
    this._scheduleAutoRefresh();
    const preset = this._activePreset();
    if (preset !== this._lastPreset) {
      const first = this._signature === null;
      this._lastPreset = preset;
      if (!first && preset && preset !== "hold") {
        this._presetAttempts = 0;
        this._schedulePresetTick(PRESET_CHANGE_REFRESH_MS);
      }
    }
    const heat = this._programData("heat");
    const cool = this._programData("cool");
    const poll = this._pollInfo();
    const signature = JSON.stringify([
      heat,
      cool,
      this._lastRead("heat"),
      this._lastRead("cool"),
      poll.interval,
      poll.count,
      this._cardTitle,
      preset,
    ]);
    if (signature !== this._signature) {
      this._signature = signature;
      this._render();
    }
  }

  _setMode(mode) {
    if (this._writing) return;
    this._mode = mode;
    this._render();
  }

  _toggleDay(day) {
    this._open = { ...this._open, [day]: !this._open[day] };
    this._render();
  }

  _startEdit(day, periods) {
    const staged = (this._staged[this._mode] || {})[day];
    const src = staged && staged.length
      ? staged
      : periods && periods.length
        ? periods
        : [{ hour: 6, minute: 0, temp: 70 }];
    const copy = src.slice(0, MAX_PERIODS).map((p) => ({ ...p }));
    while (copy.length < 1) copy.push({ hour: 6, minute: 0, temp: 70 });
    this._edit = { ...this._edit, [day]: copy };
    this._open = { ...this._open, [day]: true };
    this._render();
  }

  _cancelEdit(day) {
    const edit = { ...this._edit };
    delete edit[day];
    this._edit = edit;
    this._render();
  }

  _applyDay(day) {
    const periods = (this._edit[day] || []).map((p) => ({
      hour: Number(p.hour),
      minute: Number(p.minute),
      temp: Number(p.temp),
    }));
    if (periods.length === 0) return;
    const mode = this._mode;
    this._staged = {
      ...this._staged,
      [mode]: { ...(this._staged[mode] || {}), [day]: periods },
    };
    const edit = { ...this._edit };
    delete edit[day];
    this._edit = edit;
    this._render();
  }

  _discardStaged() {
    if (this._writing) return;
    this._staged = { ...this._staged, [this._mode]: {} };
    this._batchError = null;
    this._render();
  }

  async _writeStaged() {
    const mode = this._mode;
    const staged = this._staged[mode] || {};
    const days = Object.keys(staged);
    if (!days.length || this._writing) return;
    this._writing = true;
    this._batchError = null;
    this._render();
    for (let i = 0; i < days.length; i++) {
      const day = days[i];
      this._writingProgress = { done: i, total: days.length, day };
      this._render();
      try {
        await this._hass.callService("radiotherm", "set_program", {
          entity_id: [this.config.entity],
          mode: mode,
          day: day,
          periods: staged[day],
        });
      } catch (err) {
        this._writing = false;
        this._writingProgress = null;
        this._batchError = `Failed to write ${DAY_LABELS[day]}: ${
          String((err && err.message) || err)
        }`;
        this._render();
        return;
      }
      if (i < days.length - 1) {
        await new Promise((resolve) => setTimeout(resolve, WRITE_PACE_MS));
      }
    }
    this._writing = false;
    this._writingProgress = null;
    this._staged = { ...this._staged, [mode]: {} };
    this._render();
    setTimeout(() => this._refresh(mode), 3000);
  }

  _batchBar(stagedDays) {
    if (this._writing) {
      const progress = this._writingProgress;
      return el(
        "div",
        { class: "batch" },
        el("span", {
          text: progress
            ? `Writing ${DAY_LABELS[progress.day]} (${progress.done + 1}/${progress.total})\u2026`
            : "Writing\u2026",
        })
      );
    }
    return el(
      "div",
      { class: "batch" },
      el("span", {
        text: `${stagedDays.length} day${stagedDays.length > 1 ? "s" : ""} changed \u2014 not written yet`,
      }),
      el("span", { class: "spacer" }),
      el("button", {
        class: "small",
        text: "Discard",
        onclick: () => this._discardStaged(),
      }),
      el("button", {
        class: "small primary",
        text: "Done",
        onclick: () => this._writeStaged(),
      })
    );
  }

  _updatePeriod(day, index, field, value) {
    const list = (this._edit[day] || []).map((p, i) =>
      i === index ? { ...p, [field]: value } : p
    );
    this._edit = { ...this._edit, [day]: list };
  }

  _addPeriod(day) {
    const list = this._edit[day] || [];
    if (list.length >= MAX_PERIODS) return;
    const last = list[list.length - 1] || { hour: 6, minute: 0, temp: 70 };
    this._edit = { ...this._edit, [day]: [...list, { ...last }] };
    this._render();
  }

  _removePeriod(day, index) {
    const list = (this._edit[day] || []).filter((_, i) => i !== index);
    this._edit = { ...this._edit, [day]: list };
    this._render();
  }

  _isEdited(day, periods) {
    const e = (this._staged[this._mode] || {})[day];
    if (!e) return false;
    const a = periods || [];
    if (e.length !== a.length) return true;
    return e.some((p, i) => {
      const o = a[i] || {};
      return (
        p.hour !== o.hour ||
        p.minute !== o.minute ||
        Number(p.temp) !== Number(o.temp)
      );
    });
  }

  _render() {
    const root = this.shadowRoot;
    if (!this._hass || !this.config) return;
    root.textContent = "";
    const mode = this._mode;
    const program = this._programData(mode);

    const style = document.createElement("style");
    style.textContent = CSS_TEXT;
    root.append(style);

    const card = document.createElement("ha-card");
    card.append(
      el(
        "div",
        { class: "header" },
        el("div", {
          class: "title",
          text: this._cardTitle,
        }),
        el(
          "div",
          { class: "tabs" },
          el("button", {
            class: `tab${mode === "heat" ? " active heat" : ""}`,
            text: "Heat",
            onclick: () => this._setMode("heat"),
          }),
          el("button", {
            class: `tab${mode === "cool" ? " active cool" : ""}`,
            text: "Cool",
            onclick: () => this._setMode("cool"),
          })
        )
      ),
      el(
        "div",
        { class: "meta" },
        el("span", { text: `Read: ${fmtReadTime(this._lastRead(mode))}` }),
        this._presetChip(),
        this._pollStatus(),
        this._autoStatus(),
        el("button", {
          class: "small",
          text: this._refreshing === mode ? "Reading\u2026" : "Refresh",
          title: "Re-read the schedule from the thermostat",
          onclick: () => this._refresh(mode),
          disabled: this._refreshing === mode,
        })
      )
    );

    if (this._refreshError) {
      card.append(
        el("div", {
          class: "empty",
          text: `Refresh failed: ${this._refreshError}`,
        })
      );
    }

    const stagedDays = Object.keys(this._staged[mode] || {});
    if (stagedDays.length || this._writing) {
      card.append(this._batchBar(stagedDays));
    }
    if (this._batchError) {
      card.append(el("div", { class: "empty", text: this._batchError }));
    }

    if (program === null) {
      const reason = this._findSensor(mode)
        ? " — press Refresh to read it from the thermostat"
        : ` — no program sensor found for this device. Entities containing "program": ${this._programHints()}`;
      card.append(
        el("div", { class: "empty", text: `No schedule data${reason}.` })
      );
    } else {
      const hasPeriods = DAYS.some((day) => (program[day] || []).length > 0);
      if (!hasPeriods) {
        card.append(
          el("div", {
            class: "empty",
            text:
              "The thermostat returned an all-empty schedule \u2014 check the " +
              "Home Assistant log for the raw-format warning from this " +
              "integration.",
          })
        );
      }
      const days = el("div", { class: "days" });
      for (const day of DAYS) {
        days.append(this._renderDay(day, program[day]));
      }
      card.append(days);
    }
    root.append(card);
  }

  _renderDay(day, periods) {
    const editing = this._edit[day] !== undefined;
    const open = this._open[day] || editing;
    const staged = (this._staged[this._mode] || {})[day];
    const changed = this._isEdited(day, periods);

    let headExtra;
    if (editing) headExtra = el("span", { class: "badge", text: "editing" });
    else if (changed) headExtra = el("span", { class: "badge", text: "unsaved" });
    else
      headExtra = el("span", {
        class: "day-summary",
        text: summarize(periods),
        onclick: (e) => e.stopPropagation(),
      });

    const head = el(
      "div",
      {
        class: "day-head",
        onclick: () => this._toggleDay(day),
      },
      el("span", { class: "day-name", text: DAY_LABELS[day] }),
      headExtra,
      el("span", { class: "chevron", text: open ? "▴" : "▾" })
    );

    const dayEl = el("div", { class: `day${open ? " open" : ""}` }, head);
    if (!open) return dayEl;

    const body = el("div", { class: "day-body" });
    const shown = editing ? this._edit[day] : staged || periods || [];
    shown.forEach((p, i) => {
      if (editing) {
        body.append(
          el(
            "div",
            { class: "period edit-row" },
            el("input", {
              type: "time",
              value: timeInputValue(p.hour, p.minute),
              onchange: (e) => {
                const [h, m] = e.target.value.split(":").map(Number);
                this._updatePeriod(day, i, "hour", h);
                this._updatePeriod(day, i, "minute", m);
              },
            }),
            el("input", {
              type: "number",
              step: "0.5",
              min: "1",
              max: "99",
              value: p.temp,
              onchange: (e) =>
                this._updatePeriod(day, i, "temp", e.target.value),
            }),
            el("span", { class: "unit", text: "°F" }),
            el("button", {
              class: "small danger",
              title: "Remove period",
              text: "✕",
              onclick: () => this._removePeriod(day, i),
            })
          )
        );
      } else {
        body.append(el("div", { class: "period", text: fmtPeriod(p) }));
      }
    });

    const actions = el("div", { class: "row-actions" });
    if (editing) {
      actions.append(
        el("button", {
          class: "small",
          text: "Add period",
          disabled: (this._edit[day] || []).length >= MAX_PERIODS,
          onclick: () => this._addPeriod(day),
        }),
        el("span", { class: "spacer" }),
        el("button", {
          class: "small",
          text: "Cancel",
          onclick: () => this._cancelEdit(day),
        }),
        el("button", {
          class: "small primary",
          text: "OK",
          disabled: (this._edit[day] || []).length === 0,
          onclick: () => this._applyDay(day),
        })
      );
    } else {
      actions.append(
        el("span", { class: "spacer" }),
        el("button", {
          class: "small primary",
          text: "Edit",
          onclick: () => this._startEdit(day, periods),
        })
      );
    }
    body.append(actions);
    dayEl.append(body);
    return dayEl;
  }
}

customElements.define("radiotherm-program-card", RadiothermProgramCard);

window.customCards = window.customCards || [];
window.customCards.push({
  type: "radiotherm-program-card",
  name: "RadioThermostat Program Card",
  description:
    "View and edit the weekly heat/cool schedule of a Radio Thermostat",
});
