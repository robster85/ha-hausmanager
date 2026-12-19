/*
 * Einkaufskarte für Home Assistant: eine To-do-Liste fürs Einkaufen im Laden.
 *
 * Gedacht fürs Handy. Die Einträge stehen nach Abteilung sortiert, in der
 * Reihenfolge, die man in der Kartenoption `order` angibt. Antippen hakt ab
 * (mit Rückgängig), Abgehaktes wandert in „Im Wagen“. Oben trägt man Neues ein.
 *
 * Bei einer Mealie-Einkaufsliste liest die Karte Lebensmittel, Menge, Einheit
 * und Label (= Abteilung) über `mealie.get_shopping_list_items` und trägt Neues
 * über `mealie.parse_ingredient` + `mealie.add_ingredient` ein, damit das Label
 * des Lebensmittels greift (dafür braucht sie `mealie_config_entry`). Jede
 * andere To-do-Liste geht auch, dann ohne Abteilungen.
 *
 * Funkloch: Die Karte merkt sich die letzte Liste auf dem Gerät. Was ohne
 * Verbindung abgehakt oder eingetragen wird, steht in einer Warteschlange und
 * wird nachgeholt, sobald Home Assistant wieder erreichbar ist.
 *
 * Optionen:
 *   entity: todo.…                  (Pflicht)
 *   title: Einkauf
 *   order: [Obst & Gemüse, …]       Abteilungen in Laufreihenfolge
 *   mealie_config_entry: <entry_id>  für das Eintragen mit Label
 *   other_label: Sonstiges           Überschrift für Einträge ohne Label
 *   actions:                         Knöpfe oben, z. B. ein Skript
 *     - name: Bestellen
 *       icon: mdi:cart-arrow-right
 *       entity: script.…              (ein Skript wird abgewartet, seine Antwort
 *       confirm: Wirklich übertragen?   `message` erscheint als Meldung)
 *
 * Wird von der Hausmanager-Integration ausgeliefert, braucht keine weiteren Dateien.
 */

const EINKAUF_VERSION = "0.13.0";
const STORE_PREFIX = "hausmanager-einkauf:";
const UNDO_MS = 5000;

const EK_GLYPHS = {
  check: "M5 12.5l4.5 4.5L19 7.5",
  plus: "M12 5v14M5 12h14",
  cloudOff: "M3 3l18 18M8.5 7.6A6 6 0 0 1 17.7 11 4 4 0 0 1 20 17.4M16 19H7a5 5 0 0 1-1.6-9.7",
  sync: "M20 11a8 8 0 0 0-14.6-4.5M4 4v4h4M4 13a8 8 0 0 0 14.6 4.5M20 20v-4h-4",
  chevron: "M9 6l6 6-6 6",
  trash: "M5 7h14M10 11v6M14 11v6M6.5 7l1 12.5h9L17.5 7M9.5 7V4.5h5V7",
};

function ekGlyph(name, cls = "") {
  return `<svg class="g ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${EK_GLYPHS[name]}"/></svg>`;
}

function ekEsc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function ekNumber(q) {
  if (!q) return "";
  const r = Math.round(q * 100) / 100;
  return r.toLocaleString("de-DE", { maximumFractionDigits: 2 });
}

/** Mealie-Eintrag oder To-do-Eintrag in die Form der Karte bringen. */
function ekNormalizeMealie(raw) {
  const food = raw.food || null;
  const unit = raw.unit || null;
  const qty = Number(raw.quantity) || 0;
  let name;
  let detail = "";
  if (food && food.name) {
    name = qty > 1 && food.plural_name && !unit ? food.plural_name : food.name;
    const unitText = unit ? (unit.abbreviation || unit.name || "") : "";
    detail = [ekNumber(qty), unitText].filter(Boolean).join(" ");
  } else {
    name = raw.note || raw.display || "";
  }
  const note = food && raw.note ? raw.note : "";
  const label = (raw.label && raw.label.name) || (food && food.label && food.label.name) || "";
  return { uid: raw.item_id, name, detail, note, label, done: !!raw.checked };
}

function ekNormalizeTodo(raw) {
  return { uid: raw.uid, name: raw.summary || "", detail: "", note: raw.description || "", label: "", done: raw.status === "completed" };
}

class HausmanagerEinkaufCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._items = null;
    this._queue = [];
    this._cartOpen = false;
    this._busy = false;
    this._offline = false;
    this._savedAt = null;
    this._onReady = () => this._resync();
    this._onOnline = () => this._resync();
    this._onVisible = () => {
      if (document.visibilityState === "visible") this._resync();
    };
    this.shadowRoot.innerHTML = `<style>${this._css()}</style><ha-card><div class="root"></div></ha-card><div class="toast" hidden></div>`;
    this._root = this.shadowRoot.querySelector(".root");
    this._toastEl = this.shadowRoot.querySelector(".toast");
    this._root.addEventListener("click", (e) => this._onClick(e));
    this._root.addEventListener("submit", (e) => this._onSubmit(e));
    this._toastEl.addEventListener("click", (e) => this._onToastClick(e));
  }

  static getStubConfig(hass) {
    const todo = Object.keys((hass && hass.states) || {}).find((id) => id.startsWith("todo."));
    return { entity: todo || "todo.einkaufsliste" };
  }

  setConfig(config) {
    if (!config || !config.entity || !String(config.entity).startsWith("todo.")) {
      throw new Error("Bitte eine To-do-Liste als entity angeben, z. B. todo.einkaufsliste");
    }
    const entityChanged = this._config && this._config.entity !== config.entity;
    this._config = { title: "Einkauf", other_label: "Sonstiges", order: [], actions: [], ...config };
    if (entityChanged || !this._items) {
      this._loadStore();
      if (entityChanged) this._resubscribe();
    }
    this._render();
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: "full", rows: "auto" };
  }

  set hass(hass) {
    const prev = this._hass;
    this._hass = hass;
    if (!prev) this._render();
    const conn = hass && hass.connection;
    if (conn && conn !== this._conn) {
      if (this._conn) this._conn.removeEventListener("ready", this._onReady);
      this._conn = conn;
      if (typeof conn.addEventListener === "function") conn.addEventListener("ready", this._onReady);
    }
    if (this.isConnected && !this._unsub && !this._subscribing) this._subscribe();
    const offline = !this._connected();
    if (offline !== this._offline) {
      this._offline = offline;
      if (!offline) this._resync();
      else this._render();
    }
  }

  connectedCallback() {
    window.addEventListener("online", this._onOnline);
    document.addEventListener("visibilitychange", this._onVisible);
    if (this._hass && !this._unsub) this._subscribe();
  }

  disconnectedCallback() {
    window.removeEventListener("online", this._onOnline);
    document.removeEventListener("visibilitychange", this._onVisible);
    if (this._conn) this._conn.removeEventListener("ready", this._onReady);
    this._conn = null;
    this._unsubscribe();
    clearTimeout(this._fetchTimer);
    clearTimeout(this._toastTimer);
    clearTimeout(this._retryTimer);
  }

  // ------------------------------------------------------------- Zustand

  get _isMealie() {
    const ent = this._hass && this._hass.entities && this._hass.entities[this._config.entity];
    if (ent && ent.platform) return ent.platform === "mealie";
    return !!this._config.mealie_config_entry;
  }

  _connected() {
    const conn = this._hass && this._hass.connection;
    if (typeof navigator !== "undefined" && navigator.onLine === false) return false;
    return !!(conn && this._hass.connected !== false && conn.connected !== false);
  }

  _storeKey() {
    return STORE_PREFIX + this._config.entity;
  }

  _loadStore() {
    try {
      const data = JSON.parse(localStorage.getItem(this._storeKey()) || "null");
      this._items = data && Array.isArray(data.items) ? data.items : null;
      this._queue = data && Array.isArray(data.queue) ? data.queue : [];
      this._savedAt = data ? data.saved_at || null : null;
    } catch (err) {
      this._items = null;
      this._queue = [];
    }
  }

  _saveStore() {
    try {
      localStorage.setItem(this._storeKey(), JSON.stringify({ items: this._items, queue: this._queue, saved_at: this._savedAt }));
    } catch (err) {
      /* Speicher voll oder gesperrt: dann eben ohne Funkloch-Schutz */
    }
  }

  // ------------------------------------------------------------- Daten

  async _subscribe() {
    if (!this._hass || !this._hass.connection || this._subscribing || !this._connected()) return;
    this._subscribing = true;
    try {
      const unsub = await this._hass.connection.subscribeMessage(() => this._scheduleFetch(), {
        type: "todo/item/subscribe",
        entity_id: this._config.entity,
      });
      if (this.isConnected) this._unsub = unsub;
      else Promise.resolve(unsub()).catch(() => {});
      this._error = null;
    } catch (err) {
      this._error = `Die Liste ${this._config.entity} ist nicht erreichbar.`;
      clearTimeout(this._retryTimer);
      this._retryTimer = setTimeout(() => this._subscribe(), 15000);
      this._render();
    } finally {
      this._subscribing = false;
    }
    this._scheduleFetch(0);
  }

  _unsubscribe() {
    if (this._unsub) Promise.resolve(this._unsub()).catch(() => {});
    this._unsub = null;
  }

  _resubscribe() {
    this._unsubscribe();
    if (this._hass) this._subscribe();
  }

  /** Nach Verbindung, Sichtbarkeit oder „online“: Warteschlange abarbeiten, neu laden. */
  async _resync() {
    this._offline = !this._connected();
    if (this._offline) return this._render();
    if (!this._unsub) {
      this._unsubscribe();
      await this._subscribe();
    }
    await this._flush();
    this._scheduleFetch(0);
  }

  _scheduleFetch(delay = 250) {
    clearTimeout(this._fetchTimer);
    this._fetchTimer = setTimeout(() => this._fetch(), delay);
  }

  async _fetch() {
    if (!this._hass || !this._connected() || this._queue.length) {
      if (this._queue.length && this._connected()) this._flush();
      return;
    }
    const entity = this._config.entity;
    try {
      let items;
      if (this._isMealie) {
        const res = await this._hass.connection.sendMessagePromise({
          type: "call_service",
          domain: "mealie",
          service: "get_shopping_list_items",
          target: { entity_id: entity },
          return_response: true,
        });
        const data = (res && res.response && res.response[entity]) || {};
        items = (data.items || []).map(ekNormalizeMealie);
      } else {
        const res = await this._hass.callWS({ type: "todo/item/list", entity_id: entity });
        items = ((res && res.items) || []).map(ekNormalizeTodo);
      }
      // Was gerade lokal abgehakt wurde, nicht zurückspringen lassen
      const pending = new Map(this._queue.filter((op) => op.type === "status").map((op) => [op.uid, op.done]));
      for (const it of items) if (pending.has(it.uid)) it.done = pending.get(it.uid);
      this._items = items;
      this._savedAt = new Date().toISOString();
      this._error = null;
      this._saveStore();
    } catch (err) {
      if (this._connected()) this._error = "Liste konnte nicht geladen werden.";
    }
    this._render();
  }

  // ------------------------------------------------------------- Aktionen

  async _call(domain, service, data, target, returnResponse = false) {
    return this._hass.connection.sendMessagePromise({
      type: "call_service",
      domain,
      service,
      service_data: data || {},
      ...(target ? { target } : {}),
      ...(returnResponse ? { return_response: true } : {}),
    });
  }

  async _run(op) {
    const target = { entity_id: this._config.entity };
    if (op.type === "status") {
      await this._call("todo", "update_item", { item: op.uid, status: op.done ? "completed" : "needs_action" }, target);
    } else if (op.type === "add") {
      await this._add(op.text);
    }
  }

  async _add(text) {
    const target = { entity_id: this._config.entity };
    const entry = this._config.mealie_config_entry;
    if (this._isMealie && entry) {
      try {
        const res = await this._call("mealie", "parse_ingredient", { config_entry_id: entry, ingredient: text }, null, true);
        const ing = res && res.response && res.response.ingredient;
        const food = ing && ing.food;
        if (food && food.food_id) {
          const data = { food_id: food.food_id };
          if (ing.unit && ing.unit.unit_id) data.unit_id = ing.unit.unit_id;
          if (ing.quantity) data.quantity = ing.quantity;
          if (ing.note) data.note = ing.note;
          await this._call("mealie", "add_ingredient", data, target);
          return;
        }
      } catch (err) {
        if (!this._connected()) throw err;
        /* Erkennen ging schief: dann als einfacher Eintrag */
      }
    }
    await this._call("todo", "add_item", { item: text }, target);
  }

  /** Sofort ausführen, sonst in die Warteschlange. */
  async _do(op) {
    if (this._connected() && !this._queue.length) {
      try {
        await this._run(op);
        this._scheduleFetch();
        return;
      } catch (err) {
        if (this._connected() && !this._isNetworkError(err)) {
          this._toast("Hat nicht geklappt. Bitte noch einmal versuchen.");
          this._scheduleFetch(0);
          return;
        }
      }
    }
    this._enqueue(op);
  }

  _isNetworkError(err) {
    // home-assistant-js-websocket meldet Verbindungsabbruch als Code 3 (ERR_CONNECTION_LOST)
    return err === 3 || !!(err && (err.code === 3 || (err.error && err.error.code === 3)));
  }

  _enqueue(op) {
    if (op.type === "status") this._queue = this._queue.filter((q) => !(q.type === "status" && q.uid === op.uid));
    this._queue.push(op);
    this._offline = !this._connected();
    this._saveStore();
    this._render();
    if (this._connected()) this._flush();
  }

  async _flush() {
    if (this._flushing || !this._queue.length || !this._connected()) return;
    this._flushing = true;
    try {
      while (this._queue.length && this._connected()) {
        const op = this._queue[0];
        try {
          await this._run(op);
        } catch (err) {
          if (!this._connected() || this._isNetworkError(err)) break;
          // Eintrag gibt es nicht mehr o. Ä.: verwerfen, sonst hängt die Schlange
        }
        this._queue.shift();
        this._saveStore();
      }
    } finally {
      this._flushing = false;
    }
    this._render();
    if (!this._queue.length) this._scheduleFetch(0);
  }

  _toggle(uid) {
    const it = (this._items || []).find((x) => x.uid === uid);
    if (!it || it.local) return;
    it.done = !it.done;
    this._saveStore();
    this._render();
    const op = { type: "status", uid, done: it.done };
    this._do(op);
    if (it.done) {
      this._toast(`„${it.name}“ im Wagen`, () => this._toggle(uid));
      if (navigator.vibrate) navigator.vibrate(15);
    }
  }

  _onSubmit(e) {
    e.preventDefault();
    const input = this._root.querySelector("input[name=neu]");
    const text = (input.value || "").trim();
    if (!text) return;
    input.value = "";
    // Sofort sichtbar, bis die Liste neu geladen ist
    this._items = [...(this._items || []), { uid: `neu-${Date.now()}`, name: text, detail: "", note: "", label: "", done: false, local: true }];
    this._saveStore();
    this._render();
    this._root.querySelector("input[name=neu]").focus();
    this._do({ type: "add", text });
  }

  async _onClick(e) {
    const row = e.target.closest("[data-uid]");
    if (row) return this._toggle(row.dataset.uid);
    if (e.target.closest("[data-cart]")) {
      this._cartOpen = !this._cartOpen;
      return this._render();
    }
    if (e.target.closest("[data-clear]")) {
      if (!this._connected()) return this._toast("Geht erst wieder mit Verbindung.");
      if (!confirm("Alles aus „Im Wagen“ von der Liste löschen?")) return;
      try {
        await this._call("todo", "remove_completed_items", {}, { entity_id: this._config.entity });
        this._items = (this._items || []).filter((x) => !x.done);
        this._saveStore();
        this._render();
      } catch (err) {
        this._toast("Löschen hat nicht geklappt.");
      }
      return;
    }
    const act = e.target.closest("[data-action]");
    if (act) {
      const a = this._config.actions[Number(act.dataset.action)];
      if (!a || !a.entity) return;
      if (!this._connected()) return this._toast("Geht erst wieder mit Verbindung.");
      if (a.confirm && !confirm(a.confirm === true ? `${a.name || a.entity} ausführen?` : a.confirm)) return;
      const [domain, objectId] = a.entity.split(".");
      if (act.disabled) return;
      act.disabled = true;
      try {
        if (domain === "script") {
          // Skript direkt aufrufen und warten: seine Antwort (message) kommt als Meldung
          this._toast(`${a.name || "Skript"} läuft …`);
          const res = await this._call("script", objectId, {}, null, true);
          const msg = res && res.response && res.response.message;
          this._toast(msg || a.done_text || `${a.name || "Skript"} fertig`);
          this._scheduleFetch(0);
        } else {
          const service = domain === "button" || domain === "input_button" ? "press" : "turn_on";
          await this._call(domain, service, {}, { entity_id: a.entity });
          this._toast(a.done_text || `${a.name || "Aktion"} gestartet`);
        }
      } catch (err) {
        this._toast("Hat nicht geklappt.");
      } finally {
        act.disabled = false;
      }
    }
  }

  // ------------------------------------------------------------- Toast

  _toast(text, undo) {
    clearTimeout(this._toastTimer);
    this._toastUndo = undo || null;
    this._toastEl.innerHTML = `<span>${ekEsc(text)}</span>${undo ? `<button class="undo" type="button">Rückgängig</button>` : ""}`;
    this._toastEl.hidden = false;
    this._toastTimer = setTimeout(() => {
      this._toastEl.hidden = true;
      this._toastUndo = null;
    }, UNDO_MS);
  }

  _onToastClick(e) {
    if (!e.target.closest(".undo") || !this._toastUndo) return;
    const undo = this._toastUndo;
    this._toastUndo = null;
    this._toastEl.hidden = true;
    undo();
  }

  // ------------------------------------------------------------- Anzeige

  _groups(open) {
    const order = (this._config.order || []).map((s) => String(s).toLowerCase());
    const other = this._config.other_label;
    const byLabel = new Map();
    for (const it of open) {
      const key = it.label || other;
      if (!byLabel.has(key)) byLabel.set(key, []);
      byLabel.get(key).push(it);
    }
    const rank = (label) => {
      if (label === other) return [2, 0];
      const i = order.indexOf(label.toLowerCase());
      return i >= 0 ? [0, i] : [1, 0];
    };
    return [...byLabel.entries()]
      .map(([label, items]) => ({ label, items: items.sort((a, b) => a.name.localeCompare(b.name, "de")) }))
      .sort((a, b) => {
        const [ga, ia] = rank(a.label);
        const [gb, ib] = rank(b.label);
        return ga - gb || ia - ib || a.label.localeCompare(b.label, "de");
      });
  }

  _row(it) {
    const sub = [it.detail, it.note].filter(Boolean).join(" · ");
    return `<button class="item ${it.done ? "done" : ""}" type="button" data-uid="${ekEsc(it.uid)}">
      <span class="box">${ekGlyph("check")}</span>
      <span class="txt"><span class="name">${ekEsc(it.name)}</span>${sub ? `<span class="sub">${ekEsc(sub)}</span>` : ""}</span>
    </button>`;
  }

  _render() {
    if (!this._config) return;
    const items = this._items || [];
    const open = items.filter((x) => !x.done);
    const done = items.filter((x) => x.done);
    const groups = this._groups(open);
    const showLabels = groups.length > 1 || (groups[0] && groups[0].label !== this._config.other_label);
    const actions = (this._config.actions || [])
      .map((a, i) => `<button class="act" type="button" data-action="${i}">${a.icon ? `<ha-icon icon="${ekEsc(a.icon)}"></ha-icon>` : ""}<span>${ekEsc(a.name || a.entity)}</span></button>`)
      .join("");

    let status = "";
    if (this._offline || this._queue.length) {
      const when = this._savedAt ? new Date(this._savedAt).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : null;
      const parts = [];
      if (this._offline) parts.push(when ? `Ohne Verbindung · Stand ${when}` : "Ohne Verbindung");
      if (this._queue.length) parts.push(`${this._queue.length} Änderung${this._queue.length === 1 ? "" : "en"} warte${this._queue.length === 1 ? "t" : "n"}`);
      status = `<div class="status ${this._offline ? "off" : ""}">${ekGlyph(this._offline ? "cloudOff" : "sync")}<span>${ekEsc(parts.join(" · "))}</span></div>`;
    }

    let body;
    if (this._items === null) {
      body = this._error ? `<div class="empty">${ekEsc(this._error)}</div>` : `<div class="empty">Lädt …</div>`;
    } else if (!open.length) {
      body = `<div class="empty">${done.length ? "Alles im Wagen." : "Die Liste ist leer."}</div>`;
    } else {
      body = groups
        .map((g) => `<section>${showLabels ? `<h3>${ekEsc(g.label)}<span>${g.items.length}</span></h3>` : ""}${g.items.map((it) => this._row(it)).join("")}</section>`)
        .join("");
    }

    const cart = done.length
      ? `<section class="cart">
          <div class="cart-head">
            <button class="cart-toggle" type="button" data-cart>${ekGlyph("chevron", this._cartOpen ? "open" : "")}<span>Im Wagen</span><span class="count">${done.length}</span></button>
            ${this._cartOpen ? `<button class="clear" type="button" data-clear>${ekGlyph("trash")}<span>Leeren</span></button>` : ""}
          </div>
          ${this._cartOpen ? done.sort((a, b) => a.name.localeCompare(b.name, "de")).map((it) => this._row(it)).join("") : ""}
        </section>`
      : "";

    const focused = this.shadowRoot.activeElement && this.shadowRoot.activeElement.name === "neu";
    const typed = focused ? this.shadowRoot.activeElement.value : "";
    this._root.innerHTML = `
      <header>
        <div class="title"><span>${ekEsc(this._config.title)}</span>${open.length ? `<span class="badge">${open.length}</span>` : ""}</div>
        ${actions ? `<div class="acts">${actions}</div>` : ""}
      </header>
      ${status}
      ${this._error && this._items !== null ? `<div class="status off"><span>${ekEsc(this._error)}</span></div>` : ""}
      <form class="add" autocomplete="off">
        <input name="neu" type="text" enterkeyhint="done" placeholder="Was fehlt? z. B. 2 Liter Milch" aria-label="Neuer Eintrag" />
        <button type="submit" aria-label="Eintragen">${ekGlyph("plus")}</button>
      </form>
      <div class="list">${body}</div>
      ${cart}`;
    if (focused) {
      const input = this._root.querySelector("input[name=neu]");
      input.value = typed;
      input.focus();
    }
  }

  _css() {
    return `
      :host { display: block; }
      ha-card { overflow: hidden; padding-bottom: 8px; }
      .g { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; flex: none; }
      header { display: flex; align-items: center; gap: 8px; padding: 14px 16px 6px; flex-wrap: wrap; }
      .title { display: flex; align-items: center; gap: 8px; font-size: 1.35rem; font-weight: 600; flex: 1 1 auto; color: var(--primary-text-color); }
      .badge { font-size: .85rem; font-weight: 600; background: var(--primary-color); color: var(--text-primary-color, #fff); border-radius: 999px; padding: 1px 9px; }
      .acts { display: flex; gap: 6px; flex-wrap: wrap; }
      .act:disabled { opacity: .5; }
      .act { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); border-radius: 999px; padding: 7px 12px; font: inherit; font-size: .9rem; cursor: pointer; }
      .act ha-icon { --mdc-icon-size: 18px; color: var(--primary-color); }
      .status { display: flex; align-items: center; gap: 8px; margin: 4px 16px; padding: 8px 12px; border-radius: 10px; font-size: .9rem; background: var(--secondary-background-color); color: var(--secondary-text-color); }
      .status.off { color: var(--warning-color, #e65100); }
      .add { display: flex; gap: 8px; padding: 8px 16px 4px; position: sticky; top: 0; z-index: 2; background: var(--ha-card-background, var(--card-background-color)); }
      .add input { flex: 1; min-width: 0; font: inherit; font-size: 1.05rem; padding: 12px 14px; border-radius: 12px; border: 1px solid var(--divider-color); background: var(--secondary-background-color); color: var(--primary-text-color); outline: none; }
      .add input:focus { border-color: var(--primary-color); }
      .add button { width: 48px; border: none; border-radius: 12px; background: var(--primary-color); color: var(--text-primary-color, #fff); display: grid; place-items: center; cursor: pointer; }
      .add button .g { width: 24px; height: 24px; }
      section { padding: 0 8px; }
      h3 { display: flex; align-items: baseline; justify-content: space-between; margin: 14px 8px 2px; font-size: .8rem; letter-spacing: .06em; text-transform: uppercase; font-weight: 600; color: var(--secondary-text-color); }
      h3 span { font-weight: 500; letter-spacing: 0; }
      .item { display: flex; align-items: center; gap: 14px; width: 100%; min-height: 56px; padding: 8px; border: none; border-bottom: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); font: inherit; text-align: left; cursor: pointer; -webkit-tap-highlight-color: transparent; }
      .item:last-child { border-bottom: none; }
      .item:active { background: var(--secondary-background-color); }
      .box { width: 28px; height: 28px; border-radius: 50%; border: 2px solid var(--secondary-text-color); display: grid; place-items: center; flex: none; color: transparent; transition: background .15s, border-color .15s; }
      .box .g { width: 18px; height: 18px; stroke-width: 3; }
      .txt { display: flex; flex-direction: column; min-width: 0; }
      .name { font-size: 1.08rem; line-height: 1.3; overflow-wrap: anywhere; }
      .sub { font-size: .88rem; color: var(--secondary-text-color); margin-top: 1px; }
      .item.done .box { background: var(--success-color, #43a047); border-color: var(--success-color, #43a047); color: #fff; }
      .item.done .name { text-decoration: line-through; color: var(--secondary-text-color); }
      .empty { padding: 28px 16px; text-align: center; color: var(--secondary-text-color); }
      .cart { margin-top: 10px; border-top: 1px solid var(--divider-color); padding-top: 4px; }
      .cart-head { display: flex; align-items: center; justify-content: space-between; }
      .cart-toggle, .clear { display: inline-flex; align-items: center; gap: 8px; border: none; background: none; color: var(--secondary-text-color); font: inherit; font-size: .95rem; padding: 10px 8px; cursor: pointer; }
      .cart-toggle .g { transition: transform .15s; }
      .cart-toggle .g.open { transform: rotate(90deg); }
      .count { background: var(--secondary-background-color); border-radius: 999px; padding: 0 8px; font-size: .85rem; }
      .clear { color: var(--error-color, #c62828); }
      .toast { position: fixed; left: 50%; bottom: calc(16px + env(safe-area-inset-bottom, 0px)); transform: translateX(-50%); z-index: 10; display: flex; align-items: center; gap: 14px; max-width: calc(100vw - 32px); padding: 12px 16px; border-radius: 12px; background: #323232; color: #fff; font-size: .95rem; box-shadow: 0 4px 16px rgba(0,0,0,.3); }
      .toast[hidden] { display: none; }
      .toast .undo { border: none; background: none; color: var(--primary-color, #90caf9); font: inherit; font-weight: 600; padding: 4px; cursor: pointer; white-space: nowrap; }
    `;
  }
}

if (!customElements.get("hausmanager-einkauf-card")) {
  customElements.define("hausmanager-einkauf-card", HausmanagerEinkaufCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "hausmanager-einkauf-card",
    name: "Hausmanager Einkauf",
    description: "Einkaufsliste fürs Handy: nach Abteilung sortiert, abhaken mit Rückgängig, funktioniert auch im Funkloch.",
    preview: false,
  });
  console.info(`%c HAUSMANAGER-EINKAUF %c ${EINKAUF_VERSION} `, "background:#2e7d32;color:#fff;font-weight:700", "");
}
