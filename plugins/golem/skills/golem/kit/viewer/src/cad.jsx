// CAD: the clicked face, parameters that rebuild the part, named features and a section cut.
import { useEffect, useMemo, useRef, useState } from "react";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import { CellsEditor } from "./cells.jsx";
import { Check, Choice, Field, FieldGroups, Note, useMenu, Panel, Row, Rows, Section, Seg, Stats, Track, fmt, useViewer } from "./ui.jsx";

// The face id golem.brep wrote on each vertex; absent on plain meshes.
export const faceAt = (mesh, face) => {
  const a = mesh.geometry.attributes._face;
  return a && face ? Math.round(a.getX(face.a)) : null;
};

const mm = (v) => Math.round(v * 100) / 100;

// Paint the triangles of the picked faces over the model.
export function FaceHighlight({ root, faces }) {
  const invalidate = useThree((s) => s.invalidate);
  const geometry = useMemo(() => {
    if (!root || !faces.length) return null;
    const wanted = new Set(faces), out = [], v = new THREE.Vector3();
    root.updateMatrixWorld(true);
    root.traverse((o) => {
      const id = o.isMesh && o.visible && o.geometry.attributes._face;
      if (!id) return;
      const { index, attributes: { position } } = o.geometry;
      for (let i = 0; i < index.count; i += 3) {
        if (!wanted.has(Math.round(id.getX(index.getX(i))))) continue;
        for (let k = 0; k < 3; k++) out.push(...v.fromBufferAttribute(position, index.getX(i + k)).applyMatrix4(o.matrixWorld).toArray());
      }
    });
    return new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(out, 3));
  }, [root, faces]);
  useEffect(() => { invalidate(); return () => geometry?.dispose(); }, [geometry, invalidate]);
  return geometry && (
    <mesh geometry={geometry} raycast={() => {}} renderOrder={4}>
      <meshBasicMaterial color="#e2702f" transparent opacity={0.55} side={THREE.DoubleSide} depthWrite={false} polygonOffset polygonOffsetFactor={-4} polygonOffsetUnits={-4} />
    </mesh>
  );
}

// The CAD drawing look: hard edges drawn over the shaded part.
export function HardEdges({ root }) {
  const invalidate = useThree((s) => s.invalidate);
  const planes = useThree((s) => s.gl.clippingPlanes);
  useEffect(() => {
    if (!root) return undefined;
    const material = new THREE.LineBasicMaterial({ color: "#26323a", transparent: true, opacity: 0.55 });
    const added = [];
    root.traverse((o) => {
      if (!o.isMesh) return;
      const lines = new THREE.LineSegments(new THREE.EdgesGeometry(o.geometry, 25), material);
      lines.raycast = () => {};
      o.add(lines);
      added.push(lines);
    });
    invalidate();
    return () => { added.forEach((l) => { l.parent?.remove(l); l.geometry.dispose(); }); material.dispose(); invalidate(); };
  }, [root, invalidate, planes]);
  return null;
}

// Cut the model open. axis is in the script's Z-up coordinates; three is Y-up.
export function SectionCut({ cut, box }) {
  const { gl, invalidate } = useThree();
  useEffect(() => {
    if (!cut || !box) { gl.clippingPlanes = []; invalidate(); return undefined; }
    const [normal, lo, hi] = {
      x: [new THREE.Vector3(-1, 0, 0), box.min.x, box.max.x],
      y: [new THREE.Vector3(0, 0, 1), -box.max.z, -box.min.z],
      z: [new THREE.Vector3(0, -1, 0), box.min.y, box.max.y],
    }[cut.axis];
    gl.clippingPlanes = [new THREE.Plane(normal, lo + (hi - lo) * cut.at + 1e-4)];
    invalidate();
    return () => { gl.clippingPlanes = []; };
  }, [cut, box, gl, invalidate]);
  return null;
}

const pretty = (k) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

// The part's parameters as an editor. A script may describe its fields in source.fields
// ({key: {label, group, hint, placeholder, kind, ends}}) and offer choices in source.choices:
// on and off shows as a checkbox, up to three options as a segmented control and more as a menu,
// kind "cells" as a full-width cell plan. A live model (source.live) rebuilds on every change, a text
// field when it loses focus. Every change is sent at once; the server builds only the newest. preview
// says which params are wanted, so a prebuilt variant can show at once.
function Params({ source, rebuild, preview, building }) {
  const [edits, setEdits] = useState({});
  const [drafts, setDrafts] = useState({});
  const onMenu = useMenu();
  const [advanced, setAdvancedState] = useState(() => localStorage.getItem("golem.advanced") === "1");
  const setAdvanced = (on) => { localStorage.setItem("golem.advanced", on ? "1" : "0"); setAdvancedState(on); };
  const sent = useRef(null);
  const names = Object.keys(source.defaults || {});
  const saved = (k) => String(source.params?.[k] ?? source.defaults[k]);
  const shown = (k) => edits[k] ?? saved(k);
  const values = (over = {}) => Object.fromEntries(names.map((k) => [k, over[k] ?? shown(k)]));
  const pending = names.filter((k) => shown(k) !== saved(k));
  useEffect(() => setEdits((e) => Object.fromEntries(Object.entries(e).filter(([k, v]) => v !== saved(k)))), [source]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!source.live || !pending.length) return;
    const v = JSON.stringify(values());
    if (v === sent.current) return;
    sent.current = v;
    rebuild(values());
  });
  if (!names.length) return <Note>The script declares no params.</Note>;
  const set = (k, v) => {
    setEdits((e) => ({ ...e, [k]: v }));
    preview?.(values({ [k]: v }));
  };
  const commitDraft = (k) => {
    if (drafts[k] == null) return;
    set(k, drafts[k]);
    setDrafts(({ [k]: _, ...rest }) => rest);
  };
  const isChanged = (k) => shown(k) !== String(source.defaults[k]);
  const reset = (list) => {
    const back = Object.fromEntries(list.map((f) => [f.key, String(source.defaults[f.key])]));
    setEdits((e) => ({ ...e, ...back }));
    preview?.(values(back));
  };
  const display = (f) => {
    const v = shown(f.key), options = source.choices?.[f.key];
    if (options?.includes("on") && options.length === 2) return v === "on" ? f.label.toLowerCase() : null;
    return f.kind === "cells" ? `${v.split("/").reduce((n, r) => n + r.split(",").length, 0)} cells` : f.kind === "dims" ? v.replace(/x/g, " × ") + (f.unit || "") : v || null;
  };
  const isSwitch = (k) => { const o = source.choices?.[k]; return o?.length === 2 && o.includes("on") && o.includes("off"); };
  // Choices and text first, switches gathered under them as one stack of checkboxes.
  const all = names.map((k) => ({ key: k, label: pretty(k), ...source.fields?.[k] }))
    .sort((a, b) => isSwitch(a.key) - isSwitch(b.key));
  // Advanced fields stay out of the way until asked for from the right-click menu.
  const fields = all.filter((f) => advanced || !f.advanced);
  const hiddenGroups = [...new Set(all.filter((f) => f.advanced).map((f) => f.group || "options"))];
  const menu = (list, name) => onMenu(() => [
    name && { label: `Reset ${name}`, run: () => reset(list), disabled: !list.some((f) => isChanged(f.key)) },
    { label: "Reset all", run: () => reset(all), disabled: !all.some((f) => isChanged(f.key)) },
    hiddenGroups.length > 0 && "-",
    hiddenGroups.length > 0 && { label: `Show ${hiddenGroups.join(", ")}`, checked: advanced, run: () => setAdvanced(!advanced) },
  ]);
  return (
    <form className="editor" onSubmit={(e) => { e.preventDefault(); rebuild(values()); }}>
      <FieldGroups fields={fields} menu={menu}
        summary={(list) => list.map(display).filter(Boolean).join(" · ")}
        tools={(list) => list.some((f) => isChanged(f.key)) && <button type="button" className="link" onClick={() => reset(list)}>Reset</button>}
        render={(f) => {
          const k = f.key, options = source.choices?.[k];
          if (isSwitch(k)) {
            return (
              <Field key={k} hint={f.hint} changed={isChanged(k)} onReset={() => set(k, String(source.defaults[k]))}>
                <Check label={f.label} on={shown(k) === "on"} onChange={(on) => set(k, on ? "on" : "off")} />
              </Field>
            );
          }
          return (
            <Field key={k} label={f.label} hint={f.hint} full={f.kind === "cells"}
              changed={isChanged(k)} onReset={() => set(k, String(source.defaults[k]))}>
              {f.kind === "dims"
                ? <Track value={shown(k).split("x").map(Number)[f.track]} min={f.min} max={f.max} unit={f.unit} stops={f.stops} mm={f.mm}
                    onChange={(v) => set(k, shown(k).split("x").map((x, i) => (i === f.track ? v : x)).join("x"))} />
                : f.kind === "cells"
                ? <CellsEditor value={shown(k)} ends={f.ends} extent={f.extent} gap={f.gap} onChange={(v) => set(k, v)}
                    grid={f.grid && { ...f.grid, value: shown(f.grid.field), set: (v) => set(f.grid.field, v) }} />
                : options
                  ? <Choice options={options} value={shown(k)} onChange={(v) => set(k, v)} />
                  : <input value={drafts[k] ?? shown(k)} placeholder={f.placeholder} spellCheck={false}
                      className={drafts[k] != null && drafts[k] !== shown(k) ? "pending" : ""}
                      onChange={(e) => setDrafts((d) => ({ ...d, [k]: e.target.value }))}
                      onBlur={() => commitDraft(k)}
                      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } }} />}
            </Field>
          );
        }} />
      {!source.live && <div className="editor-foot"><button type="submit" disabled={building || !pending.length}>Rebuild</button></div>}
    </form>
  );
}

export function CadPanel({ info, picked, setPicked, rebuild, preview, building, error }) {
  const { meta } = useViewer();
  const cad = info?.cad, source = info?.source;
  const features = useMemo(() => {
    const by = new Map();
    cad?.faces.forEach((f) => f.feature && by.set(f.feature, [...(by.get(f.feature) || []), f]));
    return [...by.entries()];
  }, [cad]);
  const face = picked.length ? cad?.faces[picked[0]] : null;
  return (
    <Panel title="Part" extra={source && (
      <span className={`status ${error && !building ? "failed" : ""}`} title={error && !building ? error : source.script}>
        {building ? <i className="spin" /> : <i className={error ? "bad" : "ok"} />}
        {building ? "Building" : error ? "Build failed" : source.script.split("/").pop()}
      </span>)}>
      {cad && (
        <Stats items={[
          ["Volume", `${fmt(cad.volume_mm3 / 1000)} cm³`],
          ["Faces", cad.faces.length],
          ["Mesh", cad.valid && !cad.bad_edges ? "watertight" : `${cad.bad_edges} bad edges`],
        ]} />
      )}
      {source && <Params source={source} rebuild={rebuild} preview={preview} building={building} />}
      {cad && (
        <Section title="Selection" summary={face ? face.label : "click a face"}>
          {face ? (
            <div className="facts">
              <b>{face.feature ? `${face.feature}: ` : ""}{picked.length > 1 ? `${picked.length} faces` : face.label}</b>
              {picked.length === 1 && <>
                <span>size {face.size.map(mm).join(" × ")} mm</span>
                <span>centre {face.center.join(", ")}</span>
                <span>area {mm(face.area)} mm²</span>
              </>}
              {face.params && <span>shaped by {face.params.join(", ")}</span>}
            </div>
          ) : <Note>Click a face to measure it.</Note>}
          {features.length > 0 && (
            <Rows>
              {features.map(([name, faces]) => (
                <Row key={name} name={name} counts={[[faces.length]]} hot={picked.length > 0 && face?.feature === name}
                  onClick={() => setPicked(faces.map((f) => f.id))} title="select this feature" />
              ))}
            </Rows>
          )}
        </Section>
      )}
      {cad && <Note>{cad.files.join(", ")} ({meta.unit})</Note>}
    </Panel>
  );
}
