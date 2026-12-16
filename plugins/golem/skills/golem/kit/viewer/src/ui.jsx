// Shared sidebar building blocks. Every list in the sidebar is made of Rows, every titled block
// inside a panel is a Section, so spacing, contrast and hover behave the same everywhere.
import { createContext, useContext, useEffect, useState } from "react";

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

// A collapsible sidebar panel.
export function Panel({ id, title, extra, children }) {
  const [open, toggle] = useOpen(`panel.${id}`);
  return (
    <section className={`panel ${open ? "open" : ""}`}>
      <header onClick={toggle}>
        <Caret open={open} />
        <h3>{title}</h3>
        {extra != null && <span className="extra" onClick={(e) => e.stopPropagation()}>{extra}</span>}
      </header>
      {open && <div className="body">{children}</div>}
    </section>
  );
}

// A titled, collapsible block inside a panel. Open, its heading carries the tools; collapsed, the
// summary, so a closed section still says where things stand. Every section passes one.
export function Section({ title, info, summary, tools, children }) {
  const [open, toggle] = useOpen(`section.${title}`);
  const right = open ? tools : summary != null && <span className="muted">{summary}</span>;
  return (
    <div className={`section ${open ? "open" : ""}`}>
      <div className="section-head" onClick={toggle}>
        <Caret open={open} />
        <span className="sub" title={info}>{title}{info && <i className="info">i</i>}</span>
        {right && <span className="tools" onClick={(e) => open && e.stopPropagation()}>{right}</span>}
      </div>
      {open && children}
    </div>
  );
}

export const Caret = ({ open }) => <span className="caret">{open ? "▾" : "▸"}</span>;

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
export const Seg = ({ options, value, onChange, title }) => (
  <div className="seg" title={title}>
    {options.map(([v, label]) => (
      <button key={label} className={value === v ? "on" : ""} onClick={(e) => { e.stopPropagation(); onChange(v); }}>{label}</button>
    ))}
  </div>
);

// Toolbar button that shows on/off.
export const Toggle = ({ on, set, label, k }) => (
  <button className={`tool ${on ? "on" : ""}`} onClick={() => set(!on)} title={`${label} (${k})`}>{label}</button>
);

// Small totals: [{ text, tone }] where tone is red, amber or omitted.
export const Pills = ({ items }) => (
  <div className="pills">
    {items.filter(Boolean).map((p) => (
      <span key={p.text} className={`pill ${p.tone || ""}`}>{p.tone && <i className="dot" style={{ background: TONE[p.tone] }} />}{p.text}</span>
    ))}
  </div>
);

// A row of labelled figures: [[label, value]].
export const Stats = ({ items }) => (
  <div className="stats">{items.map(([k, v]) => <div key={k}><span>{k}</span><b>{v}</b></div>)}</div>
);

export const Loading = ({ text }) => <p className="loading"><span className="spin" />{text}</p>;

export const Note = ({ children }) => <p className="note">{children}</p>;

// Stacked horizontal bar: segments are [fraction 0..1, color].
export const Bar = ({ segments }) => (
  <span className="bar">{segments.map(([v, c], i) => <i key={i} style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%`, background: c }} />)}</span>
);

// The one list row. lead holds icons (eye, caret, radio); counts are [value, className] pairs.
export function Row({ lead, swatch, name, mono, tag, bar, counts = [], hot, dim, depth = 0, onClick, title }) {
  return (
    <div className={`row ${hot ? "hot" : ""} ${dim ? "dim" : ""} ${onClick ? "click" : ""}`} style={{ paddingLeft: 4 + depth * 22 }}
      onClick={onClick} title={title}>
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
