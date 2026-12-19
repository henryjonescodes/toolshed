// Shared sidebar building blocks. Every list in the sidebar is made of Rows, every titled block
// inside a panel is a Section, so spacing, contrast and hover behave the same everywhere.
import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";

// The page's one right-click menu. MenuHost draws it; onMenu(items) returns a contextmenu handler.
// items: [{ label, run, checked, disabled, danger, hint }] with "-" for a separator.
const MenuContext = createContext(() => {});
export function MenuHost({ children }) {
  const [menu, setMenu] = useState(null);
  const box = useRef(null);
  useEffect(() => {
    if (!menu) return;
    const close = (e) => { if (!box.current?.contains(e.target)) setMenu(null); };
    const key = (e) => e.key === "Escape" && setMenu(null);
    window.addEventListener("pointerdown", close, true);
    window.addEventListener("keydown", key);
    window.addEventListener("blur", () => setMenu(null), { once: true });
    return () => { window.removeEventListener("pointerdown", close, true); window.removeEventListener("keydown", key); };
  }, [menu]);
  useLayoutEffect(() => {   // keep the menu on screen
    const el = box.current;
    if (!el || !menu) return;
    const r = el.getBoundingClientRect();
    el.style.left = `${Math.min(menu.x, window.innerWidth - r.width - 6)}px`;
    el.style.top = `${Math.min(menu.y, window.innerHeight - r.height - 6)}px`;
  }, [menu]);
  return (
    <MenuContext.Provider value={setMenu}>
      {children}
      {menu && (
        <div ref={box} className="ctxmenu" style={{ left: menu.x, top: menu.y }} onContextMenu={(e) => e.preventDefault()}>
          {menu.title && <div className="ctxmenu-title">{menu.title}</div>}
          {menu.items.filter(Boolean).map((it, i) => it === "-" ? <hr key={i} /> : (
            <button key={i} type="button" disabled={it.disabled} className={it.danger ? "danger" : ""}
              onClick={() => { setMenu(null); it.run(); }}>
              <span className="ctxmenu-check">{it.checked ? "✓" : ""}</span>{it.label}{it.hint && <kbd>{it.hint}</kbd>}
            </button>
          ))}
        </div>
      )}
    </MenuContext.Provider>
  );
}
export function useMenu() {
  const open = useContext(MenuContext);
  return (items, title) => (e) => {
    e.preventDefault();
    e.stopPropagation();
    open({ x: e.clientX, y: e.clientY, items: typeof items === "function" ? items() : items, title });
  };
}

export const fmt = (v) => (v >= 100 ? v.toFixed(0) : v >= 10 ? v.toFixed(1) : v.toFixed(2));

export const flip = (set, cur, key) => { const h = new Set(cur); h.has(key) ? h.delete(key) : h.add(key); set(h); };

export const TONE = { red: "#e0221a", amber: "#f7a10d", gold: "#e0b23a", orange: "#e67e22", deep: "#c0392b", value: "#8fa3b0", overhang: "#c8289e", ceiling: "#7333bf" };
export const swapTone = (n) => (n >= 3 ? TONE.deep : n === 2 ? TONE.orange : TONE.gold);

// Viewer state the panels share: colors, selection, framing.
export const ViewerContext = createContext(null);
export const useViewer = () => useContext(ViewerContext);

// Fetch a JSON url now and every ms after, keeping the old value when nothing changed.
export function usePolled(url, ms = 1000, initial = null) {
  const [value, setValue] = useState(initial);
  useEffect(() => {
    if (!url) return undefined;
    let alive = true;
    const tick = () => fetch(url).then((r) => r.json()).then((j) => {
      if (alive) setValue((o) => (JSON.stringify(o) === JSON.stringify(j) ? o : j));
    }).catch(() => {});
    tick();
    const id = setInterval(tick, ms);
    return () => { alive = false; clearInterval(id); };
  }, [url, ms]);
  return value;
}

// Fetch a JSON url whenever version changes (an mtime from /api/stat); 0 means the file is absent.
export function useFetched(url, version, initial = null) {
  const [value, setValue] = useState(initial);
  useEffect(() => {
    if (!url) return undefined;
    if (!version) { setValue(initial); return undefined; }
    let alive = true;
    fetch(url).then((r) => r.json()).then((j) => alive && setValue(j)).catch(() => {});
    return () => { alive = false; };
  }, [url, version]); // eslint-disable-line react-hooks/exhaustive-deps
  return value;
}

// Open or closed, remembered across reloads under key.
function useOpen(key) {
  const [open, setOpen] = useState(() => localStorage.getItem(`golem.open.${key}`) !== "0");
  return [open, () => { localStorage.setItem(`golem.open.${key}`, open ? "0" : "1"); setOpen(!open); }];
}

// One area of the sidebar: a title line with its tools, then its sections.
export function Panel({ title, extra, children, className = "" }) {
  return (
    <section className={`panel ${className}`}>
      <header>
        <h3>{title}</h3>
        {extra != null && <span className="extra">{extra}</span>}
      </header>
      <div className="body">{children}</div>
    </section>
  );
}

const ICONS = {
  part: "M8 1.5l5.5 3v7L8 14.5l-5.5-3v-7zM2.5 4.5L8 7.5l5.5-3M8 7.5v7",
  colors: "M8 1.8C5 5.4 3.6 7.6 3.6 9.6a4.4 4.4 0 008.8 0c0-2-1.4-4.2-4.4-7.8z",
  print: "M4 6V1.8h8V6M3 12H1.8V6.5h12.4V12H13M4 9.5h8v4.7H4z",
  notes: "M2 2.5h12v8.5H7l-3.2 2.8V11H2z",
  moon: "M13 9.6A5.5 5.5 0 016.4 3a5.5 5.5 0 106.6 6.6z",
  sun: "M8 4.8a3.2 3.2 0 110 6.4 3.2 3.2 0 010-6.4zM8 1v1.6M8 13.4V15M1 8h1.6M13.4 8H15M3 3l1.1 1.1M11.9 11.9L13 13M3 13l1.1-1.1M11.9 4.1L13 3",
};
export const Icon = ({ name, size = 15 }) => (
  <svg viewBox="0 0 16 16" width={size} height={size} className="glyph"><path d={ICONS[name]} /></svg>
);

// The properties area: a vertical strip of tabs, one context shown at a time (as in Blender's
// properties editor). tabs: [{ id, icon, label, badge, body }]; the open tab is remembered.
export function Properties({ tabs }) {
  const live = tabs.filter(Boolean);
  const [id, setId] = useState(() => localStorage.getItem("golem.tab") || live[0]?.id);
  const tab = live.find((t) => t.id === id) || live[0];
  const pick = (t) => { localStorage.setItem("golem.tab", t); setId(t); };
  return (
    <div className="properties">
      <nav className="tabs">
        {live.map((t) => (
          <button key={t.id} className={t.id === tab?.id ? "on" : ""} title={t.label} onClick={() => pick(t.id)}>
            <Icon name={t.icon} />
            {t.badge ? <i className={`tab-badge ${t.badgeTone || ""}`}>{t.badge}</i> : null}
          </button>
        ))}
      </nav>
      <div className="tab-body">{tab?.body}</div>
    </div>
  );
}

// A toolbar button that opens a small panel under itself. Only one is open at a time: menu is the
// open one's id, shared by every popover in the toolbar.
export function Popover({ id, label, on, menu, setMenu, title, children }) {
  const open = menu === id;
  return (
    <span className="popover-anchor">
      <button className={`tool ${on ? "on" : ""} ${open ? "open" : ""}`} title={title} onClick={() => setMenu(open ? null : id)}>{label} <i className="chev">▾</i></button>
      {open && <div className="popover" onPointerDown={(e) => e.stopPropagation()}>{children}</div>}
    </span>
  );
}

// A titled, collapsible block inside a panel. Open, its heading carries the tools; collapsed, the
// summary, so a closed section still says where things stand. Every section passes one.
export function Section({ title, info, summary, tools, onContextMenu, children }) {
  const [open, toggle] = useOpen(`section.${title}`);
  const right = open ? tools : summary != null && <span className="muted">{summary}</span>;
  return (
    <div className={`section ${open ? "open" : ""}`} onContextMenu={onContextMenu}>
      <div className="section-head" onClick={toggle}>
        <Caret open={open} />
        <span className="sub" title={info}>{title}{info && <i className="info">i</i>}</span>
        {right && <span className="tools" onClick={(e) => open && e.stopPropagation()}>{right}</span>}
      </div>
      {open && children}
    </div>
  );
}

export const Caret = ({ open, hidden }) => <span className="caret">{hidden ? "" : open ? "▾" : "▸"}</span>;

export const Swatch = ({ color, small }) => <i className={`swatch ${small ? "sm" : ""}`} style={{ background: color }} title={color} />;

export const Radio = ({ on }) => <span className={`radio ${on ? "on" : ""}`} />;

export const Eye = ({ on, onClick }) => (
  <button className={`icon eye ${on ? "" : "off"}`} onClick={(e) => { e.stopPropagation(); onClick(); }} title={on ? "hide" : "show"}>
    <svg viewBox="0 0 16 16" width="13" height="13">
      {on ? (<><path d="M1 8s2.6-4.5 7-4.5S15 8 15 8s-2.6 4.5-7 4.5S1 8 1 8z" fill="none" stroke="currentColor" strokeWidth="1.3" />
        <circle cx="8" cy="8" r="2" fill="currentColor" /></>)
        : <path d="M2 2l12 12M1 8s2.6-4.5 7-4.5c1.3 0 2.4.4 3.4.9M15 8s-2.6 4.5-7 4.5c-1.3 0-2.4-.4-3.4-.9" fill="none" stroke="currentColor" strokeWidth="1.3" />}
    </svg>
  </button>
);

// A segmented control: options are [value, label] pairs.
export const Seg = ({ options, value, onChange, title, disabled }) => (
  <div className={`seg ${disabled ? "disabled" : ""}`} title={title}>
    {options.map(([v, label]) => (
      <button type="button" key={label} disabled={disabled} className={value === v ? "on" : ""}
        onClick={(e) => { e.stopPropagation(); onChange(v); }}>{label}</button>
    ))}
  </div>
);

// An on/off option: a checkbox with its label beside it.
export const Check = ({ on, label, onChange, disabled, title }) => (
  <button type="button" role="switch" aria-checked={on} title={title} disabled={disabled}
    className={`check ${on ? "on" : ""}`} onClick={() => onChange(!on)}>
    <i className="check-box">{on && <svg viewBox="0 0 10 10"><path d="M2 5.2l2 2L8 3" /></svg>}</i>{label}
  </button>
);

// One value from a list: a segmented control for up to three options, a menu past that, so a
// choice always fits the value column.
export function Choice({ options, value, onChange, disabled }) {
  if (options.length <= 3) {
    return <Seg value={value} onChange={onChange} options={options.map((o) => [o, o])} disabled={disabled} />;
  }
  return (
    <select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => <option key={o} value={o}>{o}</option>)}
    </select>
  );
}

// One row of a property sheet: the label in a fixed column, the control in the value column, so
// every control in a group starts on the same line. A full field spans both columns. The dot
// before a label marks a value changed from its default; clicking it resets the value.
export function Field({ label, hint, changed, onReset, full, children }) {
  return (
    <div className={`field ${full ? "full" : ""}`} title={hint}>
      {!full && (
        <span className="field-label">
          {changed && <button type="button" className="reset" title="changed from the default: click to reset" onClick={onReset} />}
          {label}
        </span>
      )}
      {children}
    </div>
  );
}

// Fields in sections by group, in the order groups first appear: [{ key, group, ... }]. A closed
// section shows summary(list); an open one shows tools(list). Fields with no group go first.
export function FieldGroups({ fields, render, summary, tools, menu }) {
  const groups = [];
  for (const f of fields) {
    const g = groups.find(([name]) => name === (f.group || ""));
    g ? g[1].push(f) : groups.push([f.group || "", [f]]);
  }
  return groups.map(([name, list]) => (name
    ? <Section key={name} title={name} summary={summary?.(list)} tools={tools?.(list)} onContextMenu={menu?.(list, name)}><div className="sheet">{list.map(render)}</div></Section>
    : <div key="" className="sheet" onContextMenu={menu?.(list, "")}>{list.map(render)}</div>));
}

// A whole number on a ruler: drag the fill or click a tick, snapping to the named stops nearby.
// Moves live under the pointer and calls onChange once, on release.
export function Track({ value, onChange, min = 0, max = 10, unit = "", stops = [], mm }) {
  const [drag, setDrag] = useState(null);
  const shown = drag ?? value;
  const pct = (v) => ((v - min) / (max - min)) * 100;
  const at = (e, el) => {
    const r = el.getBoundingClientRect();
    const raw = min + ((e.clientX - r.left) / r.width) * (max - min);
    const near = stops.find((s) => (Math.abs(s.at - raw) * r.width) / (max - min) <= 8);   // stops grab within 8 px
    const v = near ? near.at : Math.round(raw);
    return Math.min(max, Math.max(min, v));
  };
  const down = (e) => {
    const el = e.currentTarget;
    el.setPointerCapture(e.pointerId);
    let v = at(e, el);
    setDrag(v);
    const move = (m) => { v = at(m, el); setDrag(v); };
    const up = () => {
      el.removeEventListener("pointermove", move);
      setDrag(null);
      if (v !== value) onChange(v);
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up, { once: true });
  };
  return (
    <div className="track">
      <div className="track-bar" onPointerDown={down}>
        <div className="track-fill" style={{ width: `${pct(shown)}%` }} />
        {Array.from({ length: max - min + 1 }, (_, i) => (
          <span key={i} className="track-tick" style={{ left: `${pct(min + i)}%` }} />
        ))}
        {stops.map((s) => <span key={s.at} className={`track-stop ${s.at === shown ? "on" : ""}`} style={{ left: `${pct(s.at)}%` }} />)}
      </div>
      <div className="track-labels">
        {stops.map((s) => (
          <button key={s.at} type="button" className={s.at === shown ? "on" : ""} style={{ left: `${pct(s.at)}%` }}
            title={`${s.at}${unit}`} onClick={() => s.at !== value && onChange(s.at)}>{s.label}</button>
        ))}
      </div>
      <span className="track-value">{shown}{unit}{mm && <small>{(shown * mm[0] + mm[1]).toFixed(0)} mm</small>}</span>
    </div>
  );
}

// Toolbar button that shows on/off.
export const Toggle = ({ on, set, label, k }) => (
  <button className={`tool ${on ? "on" : ""}`} onClick={() => set(!on)} title={`${label} (${k})`}>{label}</button>
);

// A row of figures as a property sheet: [[label, value]], labels in the editor's label column.
export const Stats = ({ items }) => (
  <div className="sheet stats">
    {items.filter(Boolean).map(([k, v]) => <div key={k} className="field"><span className="field-label">{k}</span><b>{v}</b></div>)}
  </div>
);

// Stacked bars on one scale, like a storage gauge: bars [{ label, segments: [{ label, value, tone }],
// tools }]. Every bar shares the largest bar's total, so they compare at a glance. The legend lists
// only the kinds present; total adds a line saying how much of that whole they cover. A segment
// marked note is not a problem: it is listed in the legend but not drawn or counted.
export function StackBars({ bars, unit = "", total, of }) {
  const sum = (b) => b.segments.reduce((n, x) => n + (x.note ? 0 : x.value), 0);
  const scale = Math.max(...bars.map(sum), 1e-9);
  const present = bars.flatMap((b) => b.segments).filter((x) => x.value > 0);
  const used = bars.reduce((n, b) => n + sum(b), 0);
  return (
    <div className="stackbars">
      {bars.map((b) => (
        <div key={b.label} className="field">
          <span className="field-label">{b.label}</span>
          <span className="stackbar-line">
            <span className="stackbar">
              {b.segments.map((x) => x.value > 0 && !x.note && (
                <i key={x.label} style={{ width: `${Math.max((100 * x.value) / scale, 1.5)}%`, background: TONE[x.tone] || x.tone }}
                  title={`${x.label}: ${fmt(x.value)} ${unit}`} />
              ))}
              {sum(b) === 0 && <em>none</em>}
            </span>
            {b.tools}
          </span>
        </div>
      ))}
      {present.length > 0 && (
        <div className="legend">
          {present.map((x) => (
            <span key={x.label} className={x.note ? "note-item" : ""}><i style={{ background: x.note ? "transparent" : TONE[x.tone] || x.tone }} />{x.label}<b>{fmt(x.value)}</b></span>
          ))}
        </div>
      )}
      {total ? <div className="stackbars-of">{used > 0 ? `${fmt((100 * used) / total)}% of ${fmt(total)} ${unit} ${of}` : `nothing flagged on ${fmt(total)} ${unit} ${of}`}</div> : null}
    </div>
  );
}

export const Loading = ({ text }) => <p className="loading"><span className="spin" />{text}</p>;

export const Note = ({ children }) => <p className="note">{children}</p>;

// Stacked horizontal bar: segments are [fraction 0..1, color].
export const Bar = ({ segments }) => (
  <span className="bar">{segments.map(([v, c], i) => <i key={i} style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%`, background: c }} />)}</span>
);

// The one list row. lead holds icons (eye, caret, radio); counts are [value, className] pairs.
export function Row({ lead, swatch, name, mono, tag, bar, counts = [], hot, dim, depth = 0, onClick, onContextMenu, title }) {
  return (
    <div className={`row ${hot ? "hot" : ""} ${dim ? "dim" : ""} ${onClick ? "click" : ""}`} style={{ paddingLeft: 4 + depth * 22 }}
      onClick={onClick} onContextMenu={onContextMenu} title={title}>
      {lead}
      {swatch && <Swatch color={swatch} small={depth > 0 || mono} />}
      <span className={`name ${mono ? "mono" : ""} ${bar ? "fixed" : ""}`}>{name}</span>
      {tag && (typeof tag === "string" ? <span className="tag">{tag}</span> : tag)}
      {bar && <Bar segments={bar} />}
      {counts.map(([v, cls], i) => <span key={i} className={`count ${cls || ""}`}>{v}</span>)}
    </div>
  );
}

// A detail-level tag that cycles through levels on click; alt-click goes back to inheriting.
export const Level = ({ value, own, levels, onChange }) => {
  const i = levels.indexOf(value);
  return (
    <button className={`level ${own ? "own" : ""}`} title={`detail: ${value || "full"}${own ? "" : " (inherited)"}. Click to change, alt-click to inherit.`}
      onClick={(e) => { e.stopPropagation(); onChange(e.altKey ? undefined : levels[(i + 1) % levels.length]); }}>
      {(value || "full").split("-")[0]}
    </button>
  );
};

export const Rows = ({ children }) => <div className="rows">{children}</div>;
