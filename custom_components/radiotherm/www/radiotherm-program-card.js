import { LitElement, html, css } from "lit";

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

function pad2(n) {
  return String(n).padStart(2, "0");
}

function fmtTime(h, m) {
  return `${pad2(h)}:${pad2(m)}`;
}

function fmtPeriod(p) {
  return `${fmtTime(p.hour, p.minute)} ${p.temp}°`;
}

function summarize(periods) {
  if (!periods || periods.length === 0) return "no data";
  return periods.map(fmtPeriod).join("  |  ");
}

class RadiothermProgramCard extends LitElement {
  static get properties() {
    return {
      hass: { state: true },
      config: { state: true },
      _mode: { state: true },
      _edit: { state: true },
      _saving: { state: true },
      _open: { state: true },
    };
  }

  static getStubConfig() {
    return { entity: "climate.thermostat" };
  }

  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("You must define a climate entity");
    }
    this.config = config;
    this._mode = "heat";
    this._edit = {};
    this._saving = {};
    this._open = {};
  }

  get cardSize() {
    return 8;
  }

  get _deviceId() {
    return this.hass?.entities?.[this.config.entity]?.device_id;
  }

  _findSensor(mode) {
    const override = mode === "heat" ? this.config.heat_entity : this.config.cool_entity;
    if (override) return override;
    const dev = this._deviceId;
    if (!dev || !this.hass?.entities) return null;
    for (const [eid, ent] of Object.entries(this.hass.entities)) {
      if (
        ent.device_id === dev &&
        ent.unique_id &&
        ent.unique_id.endsWith(`_program_${mode}`)
      ) {
        return eid;
      }
    }
    return null;
  }

  _programData(mode) {
    const eid = this._findSensor(mode);
    if (!eid) return null;
    const st = this.hass?.states?.[eid];
    if (!st || st.state === "unavailable" || st.state === "unknown") return null;
    return st.attributes?.program || null;
  }

  _lastRead(mode) {
    const eid = this._findSensor(mode);
    return eid ? this.hass?.states?.[eid]?.state : null;
  }

  _refresh(mode) {
    this.hass.callService("radiotherm", "get_program", {
      entity_id: [this.config.entity],
      mode: mode,
    });
  }

  _toggleDay(day) {
    this._open = { ...this._open, [day]: !this._open[day] };
  }

  _startEdit(day, periods) {
    const src = periods && periods.length ? periods : [{ hour: 6, minute: 0, temp: 70 }];
    const copy = src.slice(0, MAX_PERIODS).map((p) => ({ ...p }));
    while (copy.length < 1) copy.push({ hour: 6, minute: 0, temp: 70 });
    this._edit = { ...this._edit, [day]: copy };
    this._open = { ...this._open, [day]: true };
  }

  _cancelEdit(day) {
    const edit = { ...this._edit };
    delete edit[day];
    this._edit = edit;
  }

  _saveDay(day) {
    const periods = (this._edit[day] || []).map((p) => ({
      hour: Number(p.hour),
      minute: Number(p.minute),
      temp: Number(p.temp),
    }));
    if (periods.length === 0) return;
    const mode = this._mode;
    this._saving = { ...this._saving, [day]: true };
    this.hass
      .callService("radiotherm", "set_program", {
        entity_id: [this.config.entity],
        mode: mode,
        day: day,
        periods: periods,
      })
      .then(() => {
        setTimeout(() => this._refresh(mode), 3000);
      })
      .finally(() => {
        const saving = { ...this._saving };
        delete saving[day];
        this._saving = saving;
        this._cancelEdit(day);
      });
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
  }

  _removePeriod(day, index) {
    const list = (this._edit[day] || []).filter((_, i) => i !== index);
    this._edit = { ...this._edit, [day]: list };
  }

  _isEdited(day, periods) {
    const e = this._edit[day];
    if (!e) return false;
    const a = periods || [];
    if (e.length !== a.length) return true;
    return e.some((p, i) => {
      const o = a[i] || {};
      return p.hour !== o.hour || p.minute !== o.minute || Number(p.temp) !== Number(o.temp);
    });
  }

  render() {
    if (!this.hass || !this.config) return html``;
    const mode = this._mode;
    const program = this._programData(mode);
    return html`
      <ha-card>
        <div class="header">
          <div class="title">${this.config.title || "Thermostat schedule"}</div>
          <div class="tabs">
            <button
              class="tab ${mode === "heat" ? "active heat" : ""}"
              @click=${() => (this._mode = "heat")}
            >
              Heat
            </button>
            <button
              class="tab ${mode === "cool" ? "active cool" : ""}"
              @click=${() => (this._mode = "cool")}
            >
              Cool
            </button>
          </div>
        </div>
        <div class="meta">
          <span class="meta-item"
            >Read: ${this._lastRead(mode) || "never"}</span
          >
          <button
            class="small"
            @click=${() => this._refresh(mode)}
            title="Re-read the schedule from the thermostat"
          >
            Refresh
          </button>
        </div>
        ${program === null
          ? html`<div class="empty">
              No schedule data${this._findSensor(mode)
                ? " — press Refresh to read it from the thermostat"
                : " — no program sensor found for this device"}.
            </div>`
          : html`
              <div class="days">
                ${DAYS.map(
                  (day) => this._renderDay(day, program[day])
                )}
              </div>
            `}
      </ha-card>
    `;
  }

  _renderDay(day, periods) {
    const editing = this._edit[day] !== undefined;
    const open = this._open[day] || editing;
    const saving = !!this._saving[day];
    const changed = this._isEdited(day, periods);
    return html`
      <div class="day ${open ? "open" : ""}">
        <div class="day-head" @click=${() => this._toggleDay(day)}>
          <span class="day-name">${DAY_LABELS[day]}</span>
          ${editing
            ? html`<span class="badge edit">editing</span>`
            : changed
              ? html`<span class="badge edit">unsaved</span>`
              : html`<span class="day-summary">${summarize(periods)}</span>`}
          <ha-icon icon="mdi:${open ? "chevron-up" : "chevron-down"}"></ha-icon>
        </div>
        ${open
          ? html`
              <div class="day-body">
                ${(editing ? this._edit[day] : periods || []).map(
                  (p, i) =>
                    editing
                      ? html`
                          <div class="period edit-row">
                            <input
                              type="time"
                              .value=${fmtTime(p.hour, p.minute)}
                              @change=${(e) => {
                                const [h, m] = e.target.value.split(":").map(Number);
                                this._updatePeriod(day, i, "hour", h);
                                this._updatePeriod(day, i, "minute", m);
                              }}
                            />
                            <input
                              type="number"
                              step="0.5"
                              min="1"
                              max="99"
                              .value=${p.temp}
                              @change=${(e) =>
                                this._updatePeriod(day, i, "temp", e.target.value)}
                            />
                            <span class="unit">°F</span>
                            <button
                              class="small danger"
                              @click=${() => this._removePeriod(day, i)}
                              title="Remove period"
                            >
                              <ha-icon icon="mdi:delete"></ha-icon>
                            </button>
                          </div>
                        `
                      : html`<div class="period">${fmtPeriod(p)}</div>`
                )}
                ${editing
                  ? html`
                      <div class="row-actions">
                        <button
                          class="small"
                          @click=${() => this._addPeriod(day)}
                          ?disabled=${(this._edit[day] || []).length >= MAX_PERIODS}
                        >
                          Add period
                        </button>
                        <span class="spacer"></span>
                        <button class="small" @click=${() => this._cancelEdit(day)}>
                          Cancel
                        </button>
                        <button
                          class="small primary"
                          @click=${() => this._saveDay(day)}
                          ?disabled=${saving || (this._edit[day] || []).length === 0}
                        >
                          ${saving ? "Saving…" : "Save"}
                        </button>
                      </div>
                    `
                  : html`
                      <div class="row-actions">
                        <span class="spacer"></span>
                        <button
                          class="small primary"
                          @click=${() => this._startEdit(day, periods)}
                        >
                          Edit
                        </button>
                      </div>
                    `}
              </div>
            `
          : ""}
      </div>
    `;
  }

  static get styles() {
    return css`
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
  }
}

customElements.define("radiotherm-program-card", RadiothermProgramCard);

window.customCards = window.customCards || [];
window.customCards.push({
  type: "radiotherm-program-card",
  name: "RadioThermostat Program Card",
  description: "View and edit the weekly heat/cool schedule of a Radio Thermostat",
});
