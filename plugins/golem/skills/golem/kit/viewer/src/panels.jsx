// The sidebar panels. Each reads shared state from ViewerContext and draws with the ui blocks.
import { useState } from "react";
import { Caret, Eye, Level, Loading, Note, Panel, Pills, Radio, Row, Rows, Section, Seg, Stats, TONE, fmt, flip, swapTone, useViewer } from "./ui.jsx";

export function ColorsPanel() {
  const { slots, groups, palettes, palette, setPalette, colorOf, hidden, setHidden } = useViewer();
  const schemes = Object.keys(palettes);
  const count = (slot) => groups.reduce((k, [, parts]) => k + parts.filter((p) => p.slot === slot).length, 0);
  return (
    <Panel id="materials" title="Colors" extra={schemes.length > 0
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

export function OutlinerPanel({ file, lods, base, pickVersion, tris }) {
  const { groups, hidden, hiddenGroups, setHiddenGroups, hover, colorOf, levels, mix, setMix, gridfinity } = useViewer();
  const level = (key) => mix[key] ?? mix[key.split("/")[0]] ?? base;
  const tag = (key) => levels.length > 1 && <Level value={level(key)} own={key in mix} levels={levels} onChange={(v) => setMix(key, v)} />;
  const [open, setOpen] = useState(new Set());
  const total = groups.reduce((n, [, parts]) => n + parts.length, 0);
  return (
    <Panel id="outliner" title="Outliner" extra={<span className="muted">{total}</span>}>
      <Versions file={file} lods={lods} base={base} pick={pickVersion} tris={tris} mixed={Object.keys(mix).some((k) => k !== "*")} />
      <Section title="Parts" info="Groups and their parts. The level tag picks a detail version for one group or part; alt-click returns it to the version above."
        summary={`${groups.length} groups, ${Object.keys(mix).filter((k) => k !== "*").length || "no"} set apart`}
        tools={<span className="muted">{groups.length} groups</span>}>
      <Rows>
        {groups.map(([g, parts]) => {
          const off = groupOff(hiddenGroups, g, parts);
          return (
            <div key={g} className="group">
              <Row lead={<><Eye on={!off} onClick={() => toggleGroup(hiddenGroups, setHiddenGroups, g, parts)} /><Caret open={open.has(g)} /></>}
                name={g} tag={<>{gfTag(gridfinity, g)}{tag(g)}</>} counts={[[parts.length]]} dim={off} hot={hover?.split("/")[0] === g} onClick={() => flip(setOpen, open, g)} />
              {open.has(g) && parts.map((p) => (
                <Row key={p.name} depth={1} lead={<Eye on={!hiddenGroups.has(p.name)} onClick={() => flip(setHiddenGroups, hiddenGroups, p.name)} />}
                  swatch={colorOf(p.slot)} name={p.name.slice(g.length + 1)} mono tag={tag(p.name)}
                  dim={off || hiddenGroups.has(p.name) || hidden.has(p.slot)} hot={hover === p.name} />
              ))}
            </div>
          );
        })}
      </Rows>
      </Section>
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

// The detail version every part starts from; a part's own level tag below overrides it.
function Versions({ file, lods, base, pick, tris, mixed }) {
  const rows = [{ label: "", tris }, ...lods.filter((l) => l.label !== "mix")];
  const full = Math.max(...rows.map((l) => l.tris || 0), 1);
  const mix = lods.find((l) => l.label === "mix");
  return (
    <Section title="Versions" info={`The detail version for every part. A part's level tag overrides it, composing a mix. Cut another: golem lod ${file} --tol 0.05 --min-size 0.3`}
      summary={mixed && mix ? `mix of ${base || "full"}, ${Math.round(mix.tris / 1000)}k` : `${base || "full"}, ${Math.round((rows.find((l) => l.label === base)?.tris || 0) / 1000)}k`}
      tools={<span className="muted">{mixed && mix ? `mix ${Math.round(mix.tris / 1000)}k` : rows.length}</span>}>
      <Rows>
        {rows.map((l) => (
          <Row key={l.label || "full"} lead={<Radio on={base === l.label} />} name={l.label || "full"}
            bar={[[l.tris / full, TONE.value]]} counts={[[l.tris ? `${Math.round(l.tris / 1000)}k` : ""]]}
            hot={base === l.label} onClick={() => pick(l.label)} title={mixed ? "use this version for every part (clears the per-part levels)" : undefined} />
        ))}
      </Rows>
    </Section>
  );
}

function Printability({ checks, check, setNozzle, overlay, setOverlay }) {
  const worst = Math.max(...check.parts.map((p) => p.red_mm2 + p.amber_mm2), 1);
  return (
    <Section title="Printability" info="Faces thinner than the nozzle (red) or one line wide (amber), from golem.printcheck."
      summary={`${fmt(check.red_mm2)} red · ${fmt(check.amber_mm2)} amber`}
      tools={<>
        <select value={check.nozzle} onChange={(e) => setNozzle(Number(e.target.value))} title="nozzle and layer height">
          {checks.map((c) => <option key={c.nozzle} value={c.nozzle}>{c.nozzle} mm nozzle{c.layer ? ` · ${c.layer} layer` : ""}</option>)}
        </select>
        <Eye on={overlay} onClick={() => setOverlay(!overlay)} />
      </>}>
      <Pills items={[{ text: `${fmt(check.red_mm2)} mm² won't print`, tone: "red" }, { text: `${fmt(check.amber_mm2)} mm² one line`, tone: "amber" }]} />
      <PartBars rows={check.parts.filter((p) => p.red_mm2 + p.amber_mm2 >= 1).slice(0, 14)}
        bar={(p) => [[p.red_mm2 / worst, TONE.red], [p.amber_mm2 / worst, TONE.amber]]}
        counts={(p) => [[p.red_mm2 >= 1 ? fmt(p.red_mm2) : "", "red"], [fmt(p.amber_mm2), "amber"]]} />
    </Section>
  );
}

function Supports({ sup, on, setOn }) {
  const worst = Math.max(...sup.parts.map((p) => p.overhang_mm2 + p.ceiling_mm2), 1);
  const none = sup.overhang_mm2 + sup.ceiling_mm2 < 1;
  return (
    <Section title="Supports" info={`Faces steeper than ${sup.angle}° from vertical with air below (overhang), and flat ceilings wider than a ${sup.bridge_mm} mm bridge, from golem.overhang.`}
      summary={none ? "none needed" : `${fmt(sup.overhang_mm2)} overhang · ${fmt(sup.ceiling_mm2)} ceiling`}
      tools={sup.file && <Eye on={on} onClick={() => setOn(!on)} />}>
      <Pills items={[
        { text: `${fmt(sup.overhang_mm2)} mm² overhang`, tone: "overhang" },
        { text: `${fmt(sup.ceiling_mm2)} mm² wide ceiling`, tone: "ceiling" },
        { text: `${fmt(sup.bridge_mm2)} mm² bridges` },
      ]} />
      {none ? <Note>Prints without supports.</Note> : (
        <PartBars rows={sup.parts.filter((p) => p.overhang_mm2 + p.ceiling_mm2 >= 1).slice(0, 14)}
          bar={(p) => [[p.overhang_mm2 / worst, TONE.overhang], [p.ceiling_mm2 / worst, TONE.ceiling]]}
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
      summary={one ? `${swaps.total_one} swaps` : `${swaps.total} swaps + ${swaps.total_switches} switches`}
      tools={<>
        {swaps.extruders > 1 && <Seg value={one} onChange={setOne} options={[[true, "1 nozzle"], [false, `${swaps.extruders} nozzles`]]} />}
        <Eye on={bands} onClick={() => setBands(!bands)} />
      </>}>
      <Pills items={[
        { text: `${one ? swaps.total_one : swaps.total} swaps`, tone: "amber" },
        !one && { text: `${swaps.total_switches} nozzle switches` },
        { text: `${swaps.z_mm.length} layers` },
      ]} />
      <SwapStrip counts={counts} onHover={setAt} />
      <div className="axis">
        {at == null ? <><span>bottom</span><span>layer height</span><span>top</span></>
          : <span>{fmt(swaps.z_mm[at] - swaps.z0_mm)} mm · {counts[at]} swaps · {swaps.sets[at].join(", ")}</span>}
      </div>
      <PartBars rows={swaps.parts.slice(0, 8)} bar={(p) => [[p.layers / top, TONE.amber]]} counts={(p) => [[p.layers]]}
        title={(p) => `the only ${p.filament} piece on ${p.layers} layers that also print another filament`} />
    </Section>
  );
}

const ROLES = [["baseplate", "Baseplates"], ["bin", "Bins"], ["label", "Labels"]];

// Gridfinity scenes: show or hide parts by role, lift stacked bins apart, and list each bin's size.
function Gridfinity({ gf, explode, setExplode }) {
  const { hiddenGroups, setHiddenGroups } = useViewer();
  const partsOf = (role) => Object.entries(gf.roles).filter(([, r]) => r === role).map(([p]) => p);
  const shown = (role) => partsOf(role).some((p) => !hiddenGroups.has(p) && !hiddenGroups.has(p.split("/")[0]));
  const toggle = (role) => {
    const ps = partsOf(role), on = shown(role), next = new Set(hiddenGroups);
    ps.forEach((p) => {
      if (on) next.add(p);
      else { next.delete(p); next.delete(p.split("/")[0]); }   // showing a role shows its parts' groups too
    });
    setHiddenGroups(next);
  };
  const stacked = gf.bins.some((b) => b.z_u > 0);
  return (
    <Section title="Gridfinity" info="Shortcuts onto the outliner's visibility: show or hide every part of a role. Sizes show as tags on the outliner's groups. A baseplate that is already printed starts hidden."
      summary={`${gf.bins.length} bins${stacked ? ", stacked" : ""}`}
      tools={stacked && <Seg title="lift stacked bins apart" value={explode} onChange={setExplode} options={[[false, "stacked"], [true, "exploded"]]} />}>
      <Rows>
        {ROLES.filter(([r]) => partsOf(r).length).map(([r, label]) => (
          <Row key={r} lead={<Eye on={shown(r)} onClick={() => toggle(r)} />} name={label} counts={[[new Set(partsOf(r).map((p) => p.split("/")[0])).size]]} dim={!shown(r)} />
        ))}
      </Rows>
    </Section>
  );
}

export function PrintPanel({ printer, lod, checking, checks, check, setNozzle, overlay, setOverlay, supports, supOverlay, setSupOverlay, swaps, oneNozzle, setOneNozzle, bands, setBands, swapCounts, explode, setExplode }) {
  const { meta, size, gridfinity } = useViewer();
  const k = meta.mmPerUnit;
  return (
    <Panel id="print" title="3D printing" extra={printer.printer && <span className="muted">{printer.printer}</span>}>
      {k && size ? (
        <Stats items={[
          ["scale", meta.unit === "m" ? `1:${Math.round(1000 / k)}` : meta.unit === "mm" && k === 1 ? "full size" : `${fmt(k)} mm/${meta.unit}`],
          ["footprint", `${fmt(size[0] * k)} × ${fmt(size[1] * k)}`],
          ["height", `${fmt(size[2] * k)} mm`],
        ]} />
      ) : <Note>No physical scale. Pass mm_per_unit to finish() to size a print.</Note>}
      {gridfinity && <Gridfinity gf={gridfinity} explode={explode} setExplode={setExplode} />}
      {checking === true && <Loading text={`Checking ${lod || "full"}…`} />}
      {typeof checking === "string" && <Note>{checking}</Note>}
      {check && <Printability checks={checks} check={check} setNozzle={setNozzle} overlay={overlay} setOverlay={setOverlay} />}
      {supports?.parts && <Supports sup={supports} on={supOverlay} setOn={setSupOverlay} />}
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
    <Panel id="review" title={`Review · ${comments.filter((c) => c.status !== "resolved").length} open`}
      extra={<label className="muted"><input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} /> resolved</label>}>
      <div className="send">
        <button onClick={(e) => { e.stopPropagation(); send(); }}>Send to agent</button>
        <span className="muted">{unsent ? (review.listening ? "sending..." : "sent, waiting for an agent")
          : review.listening ? "agent is listening" : "no agent listening"}</span>
      </div>
      {shown.length === 0 && <Note>Turn on pin notes (c) and click the model to pin a note to that spot.</Note>}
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
