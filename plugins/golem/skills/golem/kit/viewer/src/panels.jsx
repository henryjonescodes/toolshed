// The sidebar panels. Each reads shared state from ViewerContext and draws with the ui blocks.
import { useState } from "react";
import { Caret, Eye, Level, Loading, Note, Panel, Row, Rows, Section, Seg, StackBars, Stats, TONE, fmt, flip, swapTone, useMenu, useViewer } from "./ui.jsx";

export function ColorsPanel() {
  const { slots, groups, palettes, palette, setPalette, colorOf, hidden, setHidden } = useViewer();
  const schemes = Object.keys(palettes);
  const count = (slot) => groups.reduce((k, [, parts]) => k + parts.filter((p) => p.slot === slot).length, 0);
  return (
    <Panel title="Colors" extra={schemes.length > 0
      ? <Seg title="color scheme (p)" value={palette} onChange={setPalette} options={[["", "materials"], ...schemes.map((k) => [k, k])]} />
      : <span className="muted">{slots.length}</span>}>
      <Rows>
        {slots.map(([slot]) => (
          <Row key={slot} lead={<Eye on={!hidden.has(slot)} onClick={() => flip(setHidden, hidden, slot)} />}
            swatch={colorOf(slot)} name={slot} tag={palettes[palette]?.[slot]?.name} counts={[[count(slot)]]} dim={hidden.has(slot)} />
        ))}
      </Rows>
    </Panel>
  );
}

// Group visibility, shared by the outliner and any shortcut onto it (the Gridfinity section).
// A group is off when its own key is hidden or every one of its parts is.
const groupOff = (hiddenGroups, g, parts) => hiddenGroups.has(g) || parts.every((p) => hiddenGroups.has(p.name));
function toggleGroup(hiddenGroups, setHiddenGroups, g, parts) {
  const next = new Set(hiddenGroups);
  if (groupOff(hiddenGroups, g, parts)) { next.delete(g); parts.forEach((p) => next.delete(p.name)); } else next.add(g);
  setHiddenGroups(next);
}

// A gridfinity group's size: grid cells and height units, and how far up it is stacked.
function gfTag(gf, g) {
  if (!gf) return null;
  const b = gf.bins.find((x) => x.name === g);
  if (b) {
    const [L, W, H] = b.size.split("x");
    return <span className="tag" title={`${b.compartments} compartments, ${b.height_mm} mm tall`}>{`${L}x${W} · ${H}u${b.z_u ? ` +${b.z_u}u` : ""}`}</span>;
  }
  const plate = Object.entries(gf.roles).find(([p, r]) => r === "baseplate" && p.startsWith(g + "/"));
  return plate && <span className="tag">{`${plate[0].split("_").pop()} plate`}</span>;
}

const ROLES = [["baseplate", "Baseplates"], ["bin", "Bins"], ["label", "Labels"]];

// Roles a scene names in its extras (a gridfinity preview: baseplates, bins, labels), as filter
// chips onto the outliner's visibility.
function RoleFilters({ roles, explode, setExplode, stacked }) {
  const { hiddenGroups, setHiddenGroups } = useViewer();
  const partsOf = (role) => Object.entries(roles).filter(([, r]) => r === role).map(([p]) => p);
  const shown = (role) => partsOf(role).some((p) => !hiddenGroups.has(p) && !hiddenGroups.has(p.split("/")[0]));
  const toggle = (role) => {
    const on = shown(role), next = new Set(hiddenGroups);
    partsOf(role).forEach((p) => {
      if (on) next.add(p);
      else { next.delete(p); next.delete(p.split("/")[0]); }
    });
    setHiddenGroups(next);
  };
  return (
    <div className="filters">
      {ROLES.filter(([r]) => partsOf(r).length).map(([r, label]) => (
        <button key={r} className={`filter ${shown(r) ? "on" : ""}`} onClick={() => toggle(r)}>{label}</button>
      ))}
      {stacked && <Seg title="lift stacked bins apart" value={explode} onChange={setExplode} options={[[false, "stacked"], [true, "exploded"]]} />}
    </div>
  );
}

export function OutlinerPanel({ file, lods, base, pickVersion, tris, explode, setExplode }) {
  const { groups, hidden, hiddenGroups, setHiddenGroups, hover, colorOf, levels, mix, setMix, gridfinity, frame } = useViewer();
  const onMenu = useMenu();
  const only = (keep) => setHiddenGroups(new Set(groups.map(([g]) => g).filter((g) => g !== keep)));
  const groupMenu = (g, parts) => onMenu(() => [
    { label: groupOff(hiddenGroups, g, parts) ? "Show" : "Hide", run: () => toggleGroup(hiddenGroups, setHiddenGroups, g, parts), hint: "click eye" },
    { label: "Show only this", run: () => only(g), disabled: groups.length < 2 },
    { label: "Show all", run: () => setHiddenGroups(new Set()), disabled: hiddenGroups.size === 0 },
    "-",
    { label: "Frame in view", run: () => frame(parts[0].name) },
  ], g);
  const level = (key) => mix[key] ?? mix[key.split("/")[0]] ?? base;
  const tag = (key) => levels.length > 1 && <Level value={level(key)} own={key in mix} levels={levels} onChange={(v) => setMix(key, v)} />;
  const [open, setOpen] = useState(new Set());
  const versions = [{ label: "", tris }, ...lods.filter((l) => l.label !== "mix")];
  const k = (n) => (n ? `${Math.round(n / 1000)}k` : "");
  return (
    <Panel title="Outliner" className="outliner" extra={versions.length > 1 ? (
      <select value={base} onChange={(e) => pickVersion(e.target.value)}
        title={`The detail version for every part; a part's level tag overrides it. Cut another: golem lod ${file} --tol 0.05`}>
        {versions.map((l) => <option key={l.label} value={l.label}>{l.label || "full"} · {k(l.tris)}</option>)}
      </select>
    ) : null}>
      {gridfinity && <RoleFilters roles={gridfinity.roles} explode={explode} setExplode={setExplode} stacked={gridfinity.bins.some((x) => x.z_u > 0)} />}
      <Rows>
        {groups.map(([g, parts]) => {
          const off = groupOff(hiddenGroups, g, parts);
          const single = parts.length === 1;
          return (
            <div key={g} className="group">
              <Row lead={<><Caret open={open.has(g)} hidden={single} /><Eye on={!off} onClick={() => toggleGroup(hiddenGroups, setHiddenGroups, g, parts)} /></>}
                swatch={single ? colorOf(parts[0].slot) : null}
                name={single && groups.length === 1 && g === "part" ? file.replace(/\.glb$/, "") : g} tag={<>{gfTag(gridfinity, g)}{tag(g)}</>} counts={single ? [] : [[parts.length]]} dim={off}
                hot={hover?.split("/")[0] === g} onClick={single ? undefined : () => flip(setOpen, open, g)} onContextMenu={groupMenu(g, parts)} />
              {open.has(g) && !single && parts.map((p) => (
                <Row key={p.name} depth={1} lead={<Eye on={!hiddenGroups.has(p.name)} onClick={() => flip(setHiddenGroups, hiddenGroups, p.name)} />}
                  swatch={colorOf(p.slot)} name={p.name.slice(g.length + 1)} tag={tag(p.name)}
                  dim={off || hiddenGroups.has(p.name) || hidden.has(p.slot)} hot={hover === p.name} />
              ))}
            </div>
          );
        })}
      </Rows>
    </Panel>
  );
}

// Parts ranked by a measure, each row frames its part when clicked.
function PartBars({ rows, bar, counts, title }) {
  const { picked, frame, colorOf } = useViewer();
  return (
    <Rows>
      {rows.map((p) => (
        <Row key={p.part} swatch={p.slot && colorOf(p.slot)} name={p.part} mono bar={bar(p)} counts={counts(p)}
          hot={picked === p.part} onClick={() => frame(p.part)} title={title ? title(p) : "click to frame"} />
      ))}
    </Rows>
  );
}

// Per-part bars only when there is more than one part to rank.
const ranked = (parts, n) => (parts.length > 1 ? parts.slice(0, n) : []);

// Walls the nozzle can't print and faces that need support, as two bars on one scale.
function PrintCheck({ checks, check, setNozzle, overlay, setOverlay, sup, supOn, setSupOn }) {
  const walls = check ? check.red_mm2 + check.amber_mm2 : 0;
  const lift = sup ? sup.overhang_mm2 + sup.ceiling_mm2 : 0;
  const worst = (parts, f) => Math.max(...parts.map(f), 1);
  return (
    <Section title="Print check"
      info={`Walls: faces thinner than the nozzle (won't print) or one line wide, from golem.printcheck. Supports: faces steeper than ${sup?.angle ?? 45}° with air below (overhang), flat ceilings wider than a ${sup?.bridge_mm ?? 10} mm bridge, and the bridges that print without help, from golem.overhang.`}
      summary={walls + lift < 0.1 ? "all clear" : [walls >= 0.1 && `${fmt(walls)} mm² walls`, lift >= 0.1 && `${fmt(lift)} mm² need support`].filter(Boolean).join(" · ")}>
      {check && (
        <div className="sheet">
          <div className="field">
            <span className="field-label">Nozzle</span>
            <select value={check.nozzle} onChange={(e) => setNozzle(Number(e.target.value))} title="nozzle and layer height">
              {checks.map((c) => <option key={c.nozzle} value={c.nozzle}>{c.nozzle} mm, {c.layer ? `${c.layer} mm layers` : "default layers"}</option>)}
            </select>
          </div>
        </div>
      )}
      <StackBars unit="mm²" total={check?.area_mm2 || sup?.area_mm2} of="surface" bars={[
        check && { label: "Walls", tools: check.file && <Eye on={overlay} onClick={() => setOverlay(!overlay)} />, segments: [
          { label: "Won't print", value: check.red_mm2, tone: "red" },
          { label: "One line wide", value: check.amber_mm2, tone: "amber" },
        ] },
        sup && { label: "Supports", tools: sup.file && <Eye on={supOn} onClick={() => setSupOn(!supOn)} />, segments: [
          { label: "Overhang", value: sup.overhang_mm2, tone: "overhang" },
          { label: "Wide ceiling", value: sup.ceiling_mm2, tone: "ceiling" },
          { label: "Bridges, print unaided", value: sup.bridge_mm2, tone: "value", note: true },
        ] },
      ].filter(Boolean)} />
      {check && (
        <PartBars rows={ranked(check.parts.filter((p) => p.red_mm2 + p.amber_mm2 >= 1), 14)}
          bar={(p) => [[p.red_mm2 / worst(check.parts, (q) => q.red_mm2 + q.amber_mm2), TONE.red], [p.amber_mm2 / worst(check.parts, (q) => q.red_mm2 + q.amber_mm2), TONE.amber]]}
          counts={(p) => [[p.red_mm2 >= 1 ? fmt(p.red_mm2) : "", "red"], [fmt(p.amber_mm2), "amber"]]} />
      )}
      {sup && lift >= 1 && (
        <PartBars rows={ranked(sup.parts.filter((p) => p.overhang_mm2 + p.ceiling_mm2 >= 1), 14)}
          bar={(p) => [[p.overhang_mm2 / worst(sup.parts, (q) => q.overhang_mm2 + q.ceiling_mm2), TONE.overhang], [p.ceiling_mm2 / worst(sup.parts, (q) => q.overhang_mm2 + q.ceiling_mm2), TONE.ceiling]]}
          counts={(p) => [[p.overhang_mm2 >= 1 ? fmt(p.overhang_mm2) : "", "overhang"], [p.ceiling_mm2 >= 1 ? fmt(p.ceiling_mm2) : "", "ceiling"]]} />
      )}
    </Section>
  );
}

function SwapStrip({ counts, onHover }) {
  const max = Math.max(...counts, 1), W = 270, H = 34, bw = W / counts.length;
  return (
    <svg className="strip" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" onMouseLeave={() => onHover(null)}>
      {counts.map((c, i) => c ? <rect key={i} x={i * bw} y={H - (H * c) / max} width={Math.max(bw, 0.8)} height={(H * c) / max} fill={swapTone(c)} /> : null)}
      {counts.map((_, i) => <rect key={`h${i}`} x={i * bw} y={0} width={bw} height={H} fill="transparent" onMouseEnter={() => onHover(i)} />)}
    </svg>
  );
}

function Swaps({ swaps, one, setOne, bands, setBands, counts }) {
  const [at, setAt] = useState(null);
  const top = swaps.parts[0]?.layers || 1;
  return (
    <Section title="Color swaps" info="Filament changes by layer, from golem.swaps. Slots on the same spool count as one filament."
      summary={swaps.total_one + swaps.total === 0 ? "none" : one ? `${swaps.total_one} swaps` : `${swaps.total} swaps + ${swaps.total_switches} switches`}
      tools={<>
        {swaps.extruders > 1 && swaps.total_one > 0 && <Seg value={one} onChange={setOne} options={[[true, "1 nozzle"], [false, `${swaps.extruders} nozzles`]]} />}
        <Eye on={bands} onClick={() => setBands(!bands)} />
      </>}>
      {swaps.total_one + swaps.total + swaps.total_switches === 0 ? <Note>One filament, no swaps.</Note> : <>
      <Stats items={[
        ["Swaps", one ? swaps.total_one : swaps.total],
        !one && ["Nozzle switches", swaps.total_switches],
        ["Layers", swaps.z_mm.length],
      ]} />
      <SwapStrip counts={counts} onHover={setAt} />
      <div className="axis">
        {at == null ? <><span>bottom</span><span>layer height</span><span>top</span></>
          : <span>{fmt(swaps.z_mm[at] - swaps.z0_mm)} mm · {counts[at]} swaps · {swaps.sets[at].join(", ")}</span>}
      </div>
      <PartBars rows={swaps.parts.slice(0, 8)} bar={(p) => [[p.layers / top, TONE.amber]]} counts={(p) => [[p.layers]]}
        title={(p) => `the only ${p.filament} piece on ${p.layers} layers that also print another filament`} />
      </>}
    </Section>
  );
}

export function PrintPanel({ printer, lod, checking, checks, check, setNozzle, overlay, setOverlay, supports, supOverlay, setSupOverlay, swaps, oneNozzle, setOneNozzle, bands, setBands, swapCounts }) {
  const { meta, size } = useViewer();
  const k = meta.mmPerUnit;
  return (
    <Panel title="Print" extra={printer.printer && <span className="muted">{printer.printer}</span>}>
      {k && size ? (
        <Stats items={[
          ["Size", `${size.map((d) => fmt(d * k)).join(" × ")} mm`],
          ["Scale", meta.unit === "m" ? `1:${Math.round(1000 / k)}` : meta.unit === "mm" && k === 1 ? "full size" : `${fmt(k)} mm/${meta.unit}`],
        ]} />
      ) : <Note>No physical scale. Pass mm_per_unit to finish() to size a print.</Note>}
      {checking === true && <Loading text={`Checking ${lod || "full"}…`} />}
      {typeof checking === "string" && <Note>{checking}</Note>}
      {(check || supports?.parts) && <PrintCheck checks={checks} check={check} setNozzle={setNozzle} overlay={overlay} setOverlay={setOverlay}
        sup={supports?.parts ? supports : null} supOn={supOverlay} setSupOn={setSupOverlay} />}
      {swaps?.z_mm && <Swaps swaps={swaps} one={oneNozzle} setOne={setOneNozzle} bands={bands} setBands={setBands} counts={swapCounts} />}
    </Panel>
  );
}

function Followup({ onSend }) {
  const [text, setText] = useState("");
  return (
    <input className="followup-box" value={text} placeholder="Answer (Enter)" onClick={(e) => e.stopPropagation()}
      onChange={(e) => setText(e.target.value)}
      onKeyDown={(e) => { if (e.key === "Enter" && text.trim()) { onSend(text.trim()); setText(""); } }} />
  );
}

export function ReviewPanel({ comments, change, send, review, active, flyTo }) {
  const { meta } = useViewer();
  const [showDone, setShowDone] = useState(false);
  const shown = comments.filter((c) => showDone || c.status !== "resolved");
  const setStatus = (c) => change({ upsert: { ...c, status: c.status === "resolved" ? "open" : "resolved" } });
  const say = (c, text) => change({ upsert: { ...c, status: "open", thread: [...(c.thread || []), { by: "person", text, at: new Date().toISOString() }] } });
  const unsent = review.sent > (review.seen || "");
  return (
    <Panel title={`Notes · ${comments.filter((c) => c.status !== "resolved").length} open`}
      extra={<label className="muted"><input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} /> resolved</label>}>
      <div className="send">
        <button disabled={!comments.some((c) => c.status !== "resolved")} onClick={(e) => { e.stopPropagation(); send(); }}>Send to agent</button>
        <span className="muted">{unsent ? (review.listening ? "sending..." : "sent, waiting for an agent")
          : review.listening ? "agent is listening" : "no agent listening"}</span>
      </div>
      {shown.length === 0 && <Note>Press Note (c) in the viewport, then click the model to pin a note to that spot.</Note>}
      {shown.map((c) => (
        <div key={c.id} className={`comment ${active === c.id ? "active" : ""} ${c.status}`} onClick={() => flyTo(c)}>
          <div className="line">
            <span className="num">{c.n}</span>
            <span className="mono">{c.part}</span>
            <span className="spacer" />
            <button className="ghost small" onClick={(e) => { e.stopPropagation(); setStatus(c); }}>{c.status === "resolved" ? "reopen" : "resolve"}</button>
            <button className="ghost small" onClick={(e) => { e.stopPropagation(); change({ delete: c.id }); }}>x</button>
          </div>
          {c.face && <div className="muted">{c.face.feature ? `${c.face.feature}: ` : ""}{c.face.label}</div>}
          <p>{c.text}</p>
          {c.reply && <p className="reply">{c.reply}</p>}
          {(c.thread || []).map((t) => <p key={t.by + t.at} className={t.by === "agent" ? "reply" : "followup"}>{t.text}</p>)}
          {(c.reply || c.thread?.length > 0) && c.status !== "resolved" && <Followup onSend={(text) => say(c, text)} />}
          <div className="muted">at {c.point.join(", ")} {meta.unit}</div>
        </div>
      ))}
    </Panel>
  );
}
