// Things drawn in the 3D view: the model, overlays, pins and the note draft.
import { useEffect, useMemo, useRef, useState } from "react";
import { useThree } from "@react-three/fiber";
import { Html, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { faceAt } from "./cad.jsx";
import { TONE, fmt, swapTone } from "./ui.jsx";

// Scene-kit GLBs are Y-up; their scripts are Z-up. Model coords = (x, -z, y).
export const toModel = (p) => [p.x, -p.z, p.y].map((v) => Math.round(v * 100) / 100);
export const fromModel = ([x, y, z]) => [x, z, -y];

export const VIEWS = {
  iso: [1, 0.8, 1], front: [1, 0.25, 0.001], south: [0.2, 0.35, 1], back: [-1, 0.6, -0.3],
  north: [0.3, 0.5, -1], top: [0, 1, 0.001], low: [1, 0.12, 0.7],
};

export const partName = (o) => {
  const n = o.userData?.name || o.name || "";
  const g = o.parent?.userData?.name || o.parent?.name;
  return n.includes("/") || !g || g === "Scene" ? n : `${g}/${n}`;
};

// Black filament shades to a flat silhouette, so very dark colors are lifted to a charcoal on screen.
const shown = (hex) => {
  const c = new THREE.Color(hex), hsl = {};
  c.getHSL(hsl);
  return hsl.l < 0.16 ? c.setHSL(hsl.h, hsl.s, 0.16) : c;
};

export function Model({ url, toon, palette, hidden, hiddenGroups, lift, onPick, onHover, onLoaded }) {
  const { scene } = useGLTF(url);
  const invalidate = useThree((s) => s.invalidate);
  const root = useMemo(() => {
    const s = scene.clone(true);
    s.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = o.receiveShadow = true;
      o.userData.std = o.material;
      o.userData.true = o.userData.true || "#" + o.material.color.getHexString();
      o.userData.toon = new THREE.MeshToonMaterial({ color: o.material.color.clone(), name: o.material.name });
    });
    return s;
  }, [scene]);

  useEffect(() => {
    root.traverse((o) => {
      if (!o.isMesh) return;
      const color = shown(palette?.[o.userData.std.name]?.color || o.userData.true);
      o.userData.std.color.set(color);
      o.userData.toon.color.set(color);
      o.material = toon ? o.userData.toon : o.userData.std;
      const pn = partName(o);
      o.visible = !hidden.has(o.userData.std.name) && !hiddenGroups.has(pn.split("/")[0]) && !hiddenGroups.has(pn);
      o.userData.y0 ??= o.position.y;
      o.position.y = o.userData.y0 + (lift?.[pn] || 0);   // the model is Y-up in three
    });
    invalidate();   // the canvas draws on demand
  }, [root, toon, palette, hidden, hiddenGroups, lift, invalidate]);

  useEffect(() => onLoaded(root), [root, onLoaded]);

  return (
    <primitive
      object={root}
      onClick={(e) => {
        if (e.delta > 4) return;
        e.stopPropagation();
        const n = e.face ? e.face.normal.clone().transformDirection(e.object.matrixWorld) : new THREE.Vector3(0, 1, 0);
        onPick({ point: e.point.clone(), normal: n, part: partName(e.object), slot: e.object.userData.std?.name, face: faceAt(e.object, e.face) });
      }}
      onPointerMove={(e) => { e.stopPropagation(); onHover(partName(e.object)); }}
      onPointerOut={() => onHover(null)}
    />
  );
}

export function Rig({ api }) {
  const { camera, gl, controls, scene, invalidate } = useThree();
  useEffect(() => { api.current = { camera, gl, controls, scene, invalidate }; }, [camera, gl, controls, scene, invalidate, api]);
  return null;
}

// The model's bounding box with its three sizes, in model units and, at a physical scale, in mm.
export function Ruler({ box, unit, mmPerUnit }) {
  const helper = useMemo(() => new THREE.Box3Helper(box, "#e0563b"), [box]);
  const size = box.getSize(new THREE.Vector3());
  const { min, max } = box;
  const c = box.getCenter(new THREE.Vector3());
  const label = (v) => `${fmt(v)} ${unit}` + (mmPerUnit ? ` · ${fmt(v * mmPerUnit)} mm` : "");
  const tags = [
    [[c.x, min.y, max.z], `x ${label(size.x)}`],
    [[max.x, min.y, c.z], `y ${label(size.z)}`],
    [[max.x, max.y, max.z], `z ${label(size.y)}`],
  ];
  return (
    <>
      <primitive object={helper} />
      {tags.map(([p, t], i) => <Html key={i} position={p} center zIndexRange={[15, 0]}><div className="ruler-tag">{t}</div></Html>)}
    </>
  );
}

// Faces golem.printcheck flagged for one nozzle: red will not print, amber is one line.
export function Overlay({ url }) {
  const { scene } = useGLTF(url);
  const root = useMemo(() => {
    const s = scene.clone(true);
    s.traverse((o) => {
      if (!o.isMesh) return;
      o.material = new THREE.MeshBasicMaterial({
        color: TONE[o.material.name] || TONE.amber,
        polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4,
      });
      o.renderOrder = 2;
      o.raycast = () => {};
    });
    return s;
  }, [scene]);
  return <primitive object={root} />;
}

// Translucent slabs round the model at the layers that change filament, shaded by swap count.
export function SwapBands({ swaps, counts, box }) {
  const runs = useMemo(() => {
    const k = swaps.mm_per_unit, h = swaps.layer / k / 2, out = [];
    counts.forEach((c, i) => {
      if (!c) return;
      const z = swaps.z_mm[i] / k, last = out[out.length - 1];
      if (last && last.c === c && Math.abs(last.z1 - (z - h)) < 1e-6) last.z1 = z + h;
      else out.push({ c, z0: z - h, z1: z + h });
    });
    return out;
  }, [swaps, counts]);
  const size = box.getSize(new THREE.Vector3()), ctr = box.getCenter(new THREE.Vector3());
  return runs.map((r, i) => (
    <mesh key={i} position={[ctr.x, (r.z0 + r.z1) / 2, ctr.z]} raycast={() => {}} renderOrder={3}>
      <boxGeometry args={[size.x * 1.04, Math.max(r.z1 - r.z0, 1e-3), size.z * 1.04]} />
      <meshBasicMaterial color={swapTone(r.c)} transparent opacity={0.28} depthWrite={false} />
    </mesh>
  ));
}

// The view as the person saw it, with the note's pin drawn on: pins are HTML, so the canvas lacks them.
export function shotWithPin(canvas, ndc, n) {
  const out = document.createElement("canvas");
  out.width = canvas.width;
  out.height = canvas.height;
  const g = out.getContext("2d");
  g.drawImage(canvas, 0, 0);
  const r = Math.max(out.width, out.height) / 80;
  const x = ((ndc.x + 1) / 2) * out.width, y = ((1 - ndc.y) / 2) * out.height;
  g.fillStyle = "#e2702f";
  g.strokeStyle = "white";
  g.lineWidth = r / 5;
  g.beginPath();
  g.arc(x, y, r, 0, Math.PI * 2);
  g.fill();
  g.stroke();
  g.fillStyle = "white";
  g.font = `bold ${r * 1.2}px sans-serif`;
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.fillText(String(n), x, y);
  return out.toDataURL("image/png");
}

export function Pin({ c, active, onClick }) {
  return (
    <Html position={c.three} center zIndexRange={[20, 0]}>
      <div className={`pin ${c.status === "resolved" ? "done" : ""} ${active ? "active" : ""}`} onClick={onClick} title={c.text}>{c.n}</div>
    </Html>
  );
}

export function Draft({ draft, onSave, onCancel }) {
  const [text, setText] = useState("");
  const box = useRef(null);
  useEffect(() => { const id = setTimeout(() => box.current?.focus(), 50); return () => clearTimeout(id); }, []);
  const save = () => text.trim() && onSave(text.trim());
  return (
    <>
    <Html position={draft.point} center zIndexRange={[31, 0]}>
      <div className="pin drafting"><span>+</span></div>
    </Html>
    <Html position={draft.point} zIndexRange={[30, 0]}>
      <div className="draft" onPointerDown={(e) => e.stopPropagation()}>
        <div className="draft-part">{draft.part}</div>
        {draft.info && <div className="draft-face">{draft.info.feature ? `${draft.info.feature}: ` : ""}{draft.info.label}</div>}
        <textarea ref={box} value={text} placeholder="Note on this spot... (Enter saves, Esc cancels)"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); save(); }
            if (e.key === "Escape") onCancel();
          }} />
        <div className="line">
          <button onClick={save}>Save</button>
          <button className="ghost" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </Html>
    </>
  );
}
