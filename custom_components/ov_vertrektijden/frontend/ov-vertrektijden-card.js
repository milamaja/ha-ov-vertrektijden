/* OV Vertrektijden card: the coming departures of one stop, served by the
 * ov_vertrektijden integration (https://github.com/milamaja/ha-ov-vertrektijden). */
const CARD_VERSION = "1.0.1";
const DOMAIN = "ov_vertrektijden";
const DEFAULT_COUNT = 6;

const TEXT = {
  en: {
    stop: "Stop",
    title: "Title (optional)",
    count: "Number of departures",
    line: "Line",
    destination: "Destination",
    platform: "Platform",
    track: "Track",
    stopColumn: "Stop",
    departure: "Departs",
    cancelled: "Cancelled",
    none: "No departures in the coming hour",
    unavailable: "Departure times are not available right now",
    noStop: "Choose a stop in the card settings. Add stops under OV Vertrektijden in Settings, Devices & services.",
    source: "Data source: NDOV Loket",
    sourceTrain: "Data source: NS",
    sourceBoth: "Data source: NDOV Loket, NS",
  },
  nl: {
    stop: "Halte",
    title: "Titel (optioneel)",
    count: "Aantal vertrektijden",
    line: "Lijn",
    destination: "Bestemming",
    platform: "Perron",
    track: "Spoor",
    stopColumn: "Halte",
    departure: "Vertrek",
    cancelled: "Vervallen",
    none: "Geen vertrekken in het komende uur",
    unavailable: "Vertrektijden zijn nu niet beschikbaar",
    noStop: "Kies een halte in de kaartinstellingen. Haltes voeg je toe bij OV Vertrektijden onder Instellingen, Apparaten & diensten.",
    source: "Bron: NDOV Loket",
    sourceTrain: "Bron: NS",
    sourceBoth: "Bron: NDOV Loket, NS",
  },
};

const langOf = (hass) => (/^nl/i.test(hass?.locale?.language || hass?.language || navigator.language || "") ? "nl" : "en");

const escapeHtml = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

/** The departure sensors of this integration. */
function stopSensors(hass) {
  return Object.keys(hass?.states || {}).filter(
    (id) => id.startsWith("sensor.") && hass.entities?.[id]?.platform === DOMAIN
  );
}

class OVVertrektijdenCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  static getConfigForm() {
    const hass = document.querySelector("home-assistant")?.hass;
    const t = TEXT[langOf(hass)];
    const labels = { entity: t.stop, name: t.title, count: t.count };
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { domain: "sensor", integration: DOMAIN } } },
        { name: "name", selector: { text: {} } },
        { name: "count", default: DEFAULT_COUNT, selector: { number: { min: 1, max: 20, mode: "box" } } },
      ],
      computeLabel: (schema) => labels[schema.name],
    };
  }

  static getStubConfig(hass) {
    const [entity] = stopSensors(hass);
    return entity ? { entity, count: DEFAULT_COUNT } : { count: DEFAULT_COUNT };
  }

  setConfig(config) {
    this._config = { count: DEFAULT_COUNT, ...(config || {}) };
    this._render();
  }

  set hass(hass) {
    const old = this._hass?.states?.[this._config?.entity];
    this._hass = hass;
    // Only redraw when the stop's sensor changed (or on the first call).
    if (!this._drawn || old !== hass.states?.[this._config?.entity]) this._render();
  }

  getCardSize() {
    return 2 + Math.min(Number(this._config?.count) || DEFAULT_COUNT, 20);
  }

  getGridOptions() {
    return { columns: 12, rows: "auto", min_columns: 6 };
  }

  connectedCallback() {
    // Drop departures that have left, also between sensor updates.
    this._timer = setInterval(() => this._render(), 15000);
    this._render();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  _time(iso) {
    const locale = this._hass.locale || {};
    const options = { hour: "2-digit", minute: "2-digit" };
    if (locale.time_format === "12") options.hour12 = true;
    else if (locale.time_format === "24") options.hour12 = false;
    if (locale.time_zone === "server" && this._hass.config?.time_zone) options.timeZone = this._hass.config.time_zone;
    return new Date(iso).toLocaleTimeString(locale.language || undefined, options);
  }

  _title(state) {
    if (this._config.name) return this._config.name;
    const a = state?.attributes || {};
    const name = a.stop_name || "";
    const town = a.town || "";
    if (!name) return a.friendly_name || "";
    return town && !name.toLowerCase().startsWith(town.toLowerCase()) ? `${town}, ${name}` : name;
  }

  _render() {
    if (!this._config || !this._hass) return;
    if (!this.shadowRoot.querySelector("ha-card")) {
      this.shadowRoot.innerHTML = `<style>
        ha-card { padding: 12px 16px 10px; cursor: pointer; container-type: inline-size; }
        /* Narrow tiles: the red expected time alone says enough; keep room for the destination. */
        @container (max-width: 340px) { .was { display: none; } .grid { column-gap: 8px; } }
        .title { font-size: 16px; font-weight: 500; line-height: 1.3; margin: 2px 0 8px;
          color: var(--primary-text-color); display: flex; align-items: center; gap: 8px; }
        .title ha-icon { --mdc-icon-size: 20px; color: var(--state-icon-color, var(--secondary-text-color)); flex: none; }
        .title span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .grid { display: grid; grid-template-columns: auto minmax(0, 1fr) auto auto; column-gap: 10px; row-gap: 6px; align-items: center; }
        .grid.noplatform { grid-template-columns: auto minmax(0, 1fr) auto; }
        .grid.area { grid-template-columns: auto minmax(0, 2fr) minmax(0, 1fr) auto; }
        .stopname { font-size: 13px; color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .head { font-size: 11px; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: 0.03em;
          overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
        .head.right, .time { text-align: right; }
        .line { min-width: 2.4em; box-sizing: border-box; padding: 2px 6px; border-radius: 6px; text-align: center;
          font-weight: 600; font-size: 13px; color: #fff; background: var(--ov-bus, var(--primary-color)); white-space: nowrap; }
        .line.tram { background: var(--ov-tram, #e67e22); }
        .line.metro { background: var(--ov-metro, #c0392b); }
        .line.ferry { background: var(--ov-ferry, #00838f); }
        .line.train { background: var(--ov-train, #ffc917); color: var(--ov-train-text, #003082); }
        .dest { display: flex; align-items: baseline; min-width: 0; font-size: 14px; color: var(--primary-text-color); }
        .dtext { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
        .platform { min-width: 2.2em; box-sizing: border-box; padding: 1px 5px; border-radius: 5px; text-align: center;
          font-size: 13px; font-weight: 500; border: 1px solid var(--divider-color, rgba(127,127,127,.4)); color: var(--primary-text-color); }
        .platform.changed { color: var(--error-color, #db4437); border-color: var(--error-color, #db4437); font-weight: 600; }
        .time { font-size: 14px; font-variant-numeric: tabular-nums; white-space: nowrap; color: var(--primary-text-color); }
        .was { margin-right: 4px; font-size: 12px; text-decoration: line-through; color: var(--secondary-text-color); }
        .clock.late { font-weight: 600; color: var(--error-color, #db4437); }
        .clock.early { font-weight: 600; }
        .cancelled .dtext, .cancelled .clock, .stopname.cancelled { text-decoration: line-through; text-decoration-thickness: 2px;
          text-decoration-color: var(--error-color, #db4437); color: var(--secondary-text-color); }
        .cancelled .line { opacity: 0.55; }
        .msg { color: var(--secondary-text-color); font-size: 14px; padding: 4px 0 6px; }
        .source { margin-top: 8px; text-align: right; font-size: 11px; color: var(--secondary-text-color); }
      </style><ha-card><div class="title"><ha-icon icon="mdi:bus-clock"></ha-icon><span></span></div><div class="body"></div><div class="source"></div></ha-card>`;
      this.shadowRoot.querySelector("ha-card").addEventListener("click", () => {
        if (this._config.entity) {
          this.dispatchEvent(new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId: this._config.entity } }));
        }
      });
    }
    this._drawn = true;
    const t = TEXT[langOf(this._hass)];
    const state = this._config.entity ? this._hass.states[this._config.entity] : undefined;
    this.shadowRoot.querySelector(".title span").textContent = this._title(state) || t.stop;
    const modes = state?.attributes?.modes || [];
    const trains = modes.includes("train");
    const onlyTrains = trains && modes.length === 1;
    this.shadowRoot.querySelector(".title ha-icon").setAttribute("icon", onlyTrains ? "mdi:train" : trains ? "mdi:train-bus" : "mdi:bus-clock");
    this.shadowRoot.querySelector(".source").textContent = onlyTrains ? t.sourceTrain : trains ? t.sourceBoth : t.source;
    const body = this.shadowRoot.querySelector(".body");

    if (!state) {
      body.innerHTML = `<div class="msg">${escapeHtml(t.noStop)}</div>`;
      return;
    }
    if (state.state === "unavailable" || !Array.isArray(state.attributes.departures)) {
      body.innerHTML = `<div class="msg">${escapeHtml(t.unavailable)}</div>`;
      return;
    }
    const now = Date.now();
    const count = Math.max(1, Math.min(20, Number(this._config.count) || DEFAULT_COUNT));
    const departures = state.attributes.departures
      .filter((d) => new Date(d.cancelled ? d.planned : d.expected).getTime() >= now - 60000)
      .slice(0, count);
    if (!departures.length) {
      body.innerHTML = `<div class="msg">${escapeHtml(t.none)}</div>`;
      return;
    }
    // An area shows the stop of each departure (with its platform, if any) instead of a platform column.
    const area = state.attributes.area === true;
    const withPlatform = !area && (state.attributes.platforms || []).length > 0;
    const head = [`<div class="head">${t.line}</div>`, `<div class="head">${t.destination}</div>`];
    if (withPlatform) head.push(`<div class="head">${state.attributes.train ? t.track : t.platform}</div>`);
    if (area) head.push(`<div class="head">${t.stopColumn}</div>`);
    head.push(`<div class="head right">${t.departure}</div>`);
    const rows = departures.map((d) => {
      const cls = d.cancelled ? "cancelled" : "";
      // Like the travel planners: the planned time struck through next to the
      // expected time when they differ, so the list stays in departure order.
      const planned = this._time(d.planned);
      const expected = this._time(d.expected);
      let time = `<span class="clock">${escapeHtml(planned)}</span>`;
      if (!d.cancelled && expected !== planned) {
        const late = new Date(d.expected) > new Date(d.planned);
        time = `<span class="was">${escapeHtml(planned)}</span><span class="clock ${late ? "late" : "early"}">${escapeHtml(expected)}</span>`;
      }
      const cells = [
        `<div class="${cls}"><div class="line ${escapeHtml(d.type)}">${escapeHtml(d.line)}</div></div>`,
        // A cancelled departure is struck through (the word itself only as a tooltip, so the
        // destination stays readable).
        `<div class="${cls}" style="min-width:0"${d.cancelled ? ` title="${escapeHtml(t.cancelled)}"` : ""}><div class="dest"><span class="dtext">${escapeHtml(d.destination)}</span></div></div>`,
      ];
      if (withPlatform) {
        // A changed track (trains) is shown in red.
        cells.push(`<div><div class="platform${d.platform_changed ? " changed" : ""}">${escapeHtml(d.platform || "–")}</div></div>`);
      }
      if (area) cells.push(`<div class="stopname ${cls}">${escapeHtml([d.stop, d.platform].filter(Boolean).join(" "))}</div>`);
      cells.push(`<div class="time ${cls}">${time}</div>`);
      return cells.join("");
    });
    const layout = area ? " area" : withPlatform ? "" : " noplatform";
    body.innerHTML = `<div class="grid${layout}">${head.join("")}${rows.join("")}</div>`;
  }
}

// Home Assistant installs a scoped custom element registry polyfill (needed in
// Firefox) while the page loads. A definition made before that is invisible to
// the polyfilled registry, so register again on whatever registry is current
// until Home Assistant can see the card. Each attempt uses a fresh subclass,
// because a registry refuses a constructor it has seen before.
const TAG = "ov-vertrektijden-card";
function register() {
  const registry = window.customElements;
  if (registry.get(TAG)) return;
  try {
    registry.define(TAG, class extends OVVertrektijdenCard {});
  } catch (err) {
    console.warn(`${TAG}: define failed`, err);
  }
}
register();
window.addEventListener("load", register);
for (const ms of [250, 1000, 2500, 5000, 10000, 30000]) setTimeout(register, ms);

if (!window.__ovVertrektijdenCardAnnounced) {
  window.__ovVertrektijdenCardAnnounced = true;
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: TAG,
    name: "OV Vertrektijden",
    description: "The coming departures of a stop, of all stops around a location, or of a train station, with platform, delays and cancellations.",
    preview: true,
    documentationURL: "https://github.com/milamaja/ha-ov-vertrektijden",
  });
  console.info(`%c OV-VERTREKTIJDEN-CARD %c ${CARD_VERSION} `, "color:#fff;background:#1976d2", "");
}
