// CAD: the clicked face, parameters that rebuild the part, named features and a section cut.
import { useEffect, useMemo, useState } from "react";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import { Note, Panel, Row, Rows, Section, Seg, Stats, fmt, useViewer } from "./ui.jsx";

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

function Params({ source, rebuild, building }) {
  const [edits, setEdits] = useState({});
  useEffect(() => setEdits({}), [source]);
  const names = Object.keys(source.defaults || {});
  if (!names.length) return <Note>The script declares no params.</Note>;
  const shown = (k) => edits[k] ?? String(source.params[k]);
  const dirty = names.some((k) => shown(k) !== String(source.params[k]));
  const off = names.filter((k) => String(source.params[k]) !== String(source.defaults[k]));
  const go = (next) => rebuild(next);
  return (
    <form onSubmit={(e) => { e.preventDefault(); go(Object.fromEntries(names.map((k) => [k, shown(k)]))); }}>
      {names.map((k) => (
        <label key={k} className={`param ${String(source.params[k]) !== String(source.defaults[k]) ? "changed" : ""}`} title={`script default ${source.defaults[k]}`}>
          <span className="mono">{k}</span>
          <input value={shown(k)} onChange={(e) => setEdits({ ...edits, [k]: e.target.value })} />
        </label>
      ))}
      <div className="send">
        <button type="submit" disabled={building || !dirty}>{building ? "Rebuilding..." : "Rebuild"}</button>
        {off.length > 0 && <button type="button" className="ghost" onClick={() => go(source.defaults)}>Defaults</button>}
      </div>
    </form>
  );
}

export function CadPanel({ info, picked, setPicked, rebuild, building, error, edges, setEdges, cut, setCut }) {
  const { meta } = useViewer();
  const cad = info?.cad, source = info?.source;
  const features = useMemo(() => {
    const by = new Map();
    cad?.faces.forEach((f) => f.feature && by.set(f.feature, [...(by.get(f.feature) || []), f]));
    return [...by.entries()];
  }, [cad]);
  const face = picked.length ? cad?.faces[picked[0]] : null;
  return (
    <Panel id="cad" title="Part" extra={source && <span className="muted" title={source.script}>{source.script.split("/").pop()}</span>}>
      {cad && (
        <Stats items={[
          ["volume", `${fmt(cad.volume_mm3 / 1000)} cm³`],
          ["faces", cad.faces.length],
          ["mesh", cad.valid && !cad.bad_edges ? "watertight" : `${cad.bad_edges} bad edges`],
        ]} />
      )}
      {cad && (
        <Section title="Selected" summary={face?.label || "nothing"}>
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
        </Section>
      )}
      {features.length > 0 && (
        <Section title="Features" summary={`${features.length}`}>
          <Rows>
            {features.map(([name, faces]) => (
              <Row key={name} name={name} counts={[[faces.length]]} hot={picked.length > 0 && face?.feature === name}
                onClick={() => setPicked(faces.map((f) => f.id))} />
            ))}
          </Rows>
        </Section>
      )}
      {source && (
        <Section title="Parameters" summary={Object.entries(source.params).map(([k, v]) => `${k} ${v}`).join(", ")}>
          <Params source={source} rebuild={rebuild} building={building} />
          {error && <Note>{error}</Note>}
        </Section>
      )}
      <Section title="Look inside" summary={cut ? `cut ${cut.axis}` : "whole"}
        tools={<Seg title="cut the model open along an axis" value={cut?.axis || ""} onChange={(a) => setCut(a ? { axis: a, at: cut?.at ?? 0.5 } : null)}
          options={[["", "off"], ["x", "x"], ["y", "y"], ["z", "z"]]} />}>
        {cut && <input type="range" className="cut" min="0" max="1" step="0.005" value={cut.at} onChange={(e) => setCut({ ...cut, at: Number(e.target.value) })} />}
        <label className="muted"><input type="checkbox" checked={edges} onChange={(e) => setEdges(e.target.checked)} /> hard edges (e)</label>
      </Section>
      {cad && <Note>{cad.files.join(", ")} ({meta.unit})</Note>}
    </Panel>
  );
}
