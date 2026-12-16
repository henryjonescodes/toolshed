import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Canvas } from "@react-three/fiber";
import { Bvh, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { CadPanel, FaceHighlight, HardEdges, SectionCut, faceAt } from "./cad.jsx";
import { ColorsPanel, OutlinerPanel, PrintPanel, ReviewPanel } from "./panels.jsx";
import { Draft, Model, Overlay, Pin, Rig, Ruler, SwapBands, VIEWS, fromModel, partName, shotWithPin, toModel } from "./stage.jsx";
import { Toggle, ViewerContext, fmt, useFetched, usePolled } from "./ui.jsx";

const params = new URLSearchParams(location.search);
const q = (f) => encodeURIComponent(f);
const KEY_VIEWS = { 1: "iso", 2: "front", 3: "south", 4: "back", 5: "north", 6: "top", 7: "low" };

// Every model, newest first, grouped by folder. Versions of a model stay out of the list.
function Picker() {
  const [list, setList] = useState([]);
  const [find, setFind] = useState("");
  useEffect(() => { fetch("/api/list").then((r) => r.json()).then(setList); }, []);
  const groups = new Map();
  for (const m of list) {
    if (/\.(lod-[^/]*|check-n[^/]*|overhang)\.glb$/.test(m.f) || !m.f.toLowerCase().includes(find.toLowerCase())) continue;
    const i = m.f.lastIndexOf("/");
    // build/ is where a script writes; the list names the part.
    const dir = i < 0 ? "." : m.f.slice(0, i).replace(/\/build(?=\/|$)/, "");
    groups.set(dir, [...(groups.get(dir) || []), m]);
  }
  const open = (m) => m.open > 0 && <span className="badge warn">{m.open} open</span>;
  return (
    <div className="picker">
      <h2>golem viewer</h2>
      <input autoFocus placeholder="Find a model" value={find} onChange={(e) => setFind(e.target.value)} />
      {[...groups].map(([dir, models]) => (
        <section key={dir}>
          <h3>{dir}</h3>
          {models.map((m) => <a key={m.f} href={`?f=${q(m.f)}`}>{m.f.slice(m.f.lastIndexOf("/") + 1, -4)} {open(m)}</a>)}
        </section>
      ))}
      {!list.length && <p className="note">No models yet. Run a model script and it shows here.</p>}
    </div>
  );
}

export default function App() {
  const f = params.get("f");
  return f ? <Viewer f={f} /> : <Picker />;
}

function Viewer({ f }) {
  // display
  const [toon, setToon] = useState(params.get("toon") !== "0");
  const [ruler, setRuler] = useState(params.get("ruler") === "1");
  const [overlay, setOverlay] = useState(params.get("check") === "1");
  const [supOverlay, setSupOverlay] = useState(false);
  const [bands, setBands] = useState(false);
  const [oneNozzle, setOneNozzle] = useState(false);
  const [palette, setPalette] = useState(params.get("palette") || "");
  const [hidden, setHidden] = useState(new Set());            // slots
  const [hiddenGroups, setHiddenGroups] = useState(new Set()); // group and part names
  const [explode, setExplode] = useState(false);              // gridfinity: lift stacked bins apart
  // CAD
  const [faces, setFaces] = useState([]);                     // highlighted face ids
  const [edges, setEdges] = useState(params.get("edges") !== "0");
  const [cut, setCut] = useState(null);                       // {axis, at 0..1}
  const [building, setBuilding] = useState(false);
  const [buildError, setBuildError] = useState(null);
  const [root, setRoot] = useState(null);
  // model
  const [lod, setLod] = useState(params.get("lod") || "");
  const [nozzle, setNozzle] = useState(null);
  const [scene, setScene] = useState({ tris: 0, slots: [], groups: [], palettes: {}, meta: { unit: "", mmPerUnit: null, box: null } });
  const [checking, setChecking] = useState(null);             // true while running, an error line, or null
  const [mix, setMixState] = useState({});                    // detail level per part, group or "*"
  // review
  const [comments, setComments] = useState([]);
  const [commenting, setCommenting] = useState(true);
  const [draft, setDraft] = useState(null);
  const [active, setActive] = useState(null);
  const [hover, setHover] = useState(null);
  const [picked, setPicked] = useState(null);
  const [flash, setFlash] = useState(null);
  const api = useRef(null);
  const rootRef = useRef(null);
  const fitted = useRef(false);

  const dir = f.includes("/") ? f.slice(0, f.lastIndexOf("/") + 1) : "";
  const printer = usePolled("/api/printer", 30000, {});
  const fStat = usePolled(`/api/stat?f=${q(f)}`, 1000, {});
  const lods = useFetched(`/api/lods?f=${q(f)}`, fStat.lods, []);
  const shownFile = lod ? dir + (lods.find((l) => l.label === lod)?.file || "") : f;
  const stat = usePolled(`/api/stat?f=${q(shownFile)}`, 1000, {});
  const mtime = stat.mtime;
  const info = useFetched(`/api/info?f=${q(f)}`, fStat.info, null);
  useEffect(() => setFaces([]), [mtime]);   // face ids belong to one build
  const checks = useFetched(`/api/checks?f=${q(shownFile)}`, stat.checks, []);
  const swaps = useFetched(`/api/swaps?f=${q(shownFile)}`, stat.swaps, null);
  const supports = useFetched(`/api/overhangs?f=${q(shownFile)}`, stat.overhangs, null);
  const check = checks.find((c) => c.nozzle === nozzle) || checks[0];
  const { meta, palettes } = scene;
  const one = oneNozzle || (swaps?.extruders || 1) < 2;
  const swapCounts = swaps?.z_mm ? (one ? swaps.swaps_one : swaps.swaps) : [];

  // run the print and swap checks for the shown version when they are missing or older than it
  useEffect(() => {
    if (!meta.mmPerUnit || !mtime) return undefined;
    let alive = true;
    setChecking(true);
    fetch(`/api/check?f=${q(shownFile)}`, { method: "POST" }).then((r) => r.json()).then((j) => {
      if (alive) setChecking(j.ok === false ? `Check failed: ${j.log.split("\n").filter(Boolean).pop()}` : null);
    }).catch(() => alive && setChecking(null));
    return () => { alive = false; };
  }, [shownFile, mtime, meta.mmPerUnit]);

  // refetched whenever the file changes, so the agent's replies appear without a reload
  useEffect(() => { fetch(`/api/comments?f=${q(f)}`).then((r) => r.json()).then(setComments); }, [f, fStat.comments]);
  const review = usePolled(`/api/review?f=${q(f)}`, 2000, {});
  useEffect(() => { fetch(`/api/lodmix?f=${q(f)}`).then((r) => r.json()).then(setMixState).catch(() => {}); }, [f]);
  const levels = useMemo(() => ["", ...lods.map((l) => l.label).filter((l) => l !== "mix")], [lods]);
  // The version is the base level ("*"); a part or group set apart from it makes the composed "mix".
  const base = mix["*"] ?? (lod === "mix" ? "" : lod);
  const postMix = useCallback((next, then) => {
    setMixState(next);
    setChecking(true);
    fetch(`/api/lodmix?f=${q(f)}`, { method: "POST", body: JSON.stringify(next) }).then((r) => r.json()).then((j) => {
      setChecking(j.ok === false ? `Mix failed: ${j.log.split("\n").filter(Boolean).pop()}` : null);
      if (j.ok !== false) then();
    });
  }, [f]);
  const setMix = useCallback((key, label) => {
    const next = { ...mix, "*": base };
    if (label === undefined || label === next["*"]) delete next[key]; else next[key] = label;
    const own = Object.keys(next).filter((k) => k !== "*");
    postMix(own.length ? next : {}, () => setLod(own.length ? "mix" : base));
  }, [mix, base, postMix]);
  const [fullTris, setFullTris] = useState(() => Number(localStorage.getItem(`golem.tris.${f}`)) || 0);
  useEffect(() => {
    if (lod || !scene.tris) return;
    setFullTris(scene.tris);
    localStorage.setItem(`golem.tris.${f}`, scene.tris);
  }, [lod, scene.tris, f]);
  const pickVersion = useCallback((label) => {
    if (Object.keys(mix).length) postMix({}, () => setLod(label)); else setLod(label);
  }, [mix, postMix]);
  const change = useCallback((op) => fetch(`/api/comments?f=${q(f)}`, { method: "POST", body: JSON.stringify(op) })
    .then((r) => r.json()).then(setComments), [f]);
  const send = useCallback(() => fetch(`/api/review?f=${q(f)}`, { method: "POST" }), [f]);

  const camera = useCallback((eye, target) => {
    const a = api.current;
    a.camera.position.copy(eye);
    a.controls?.target.copy(target);
    a.controls?.update();
    a.invalidate();
  }, []);

  // look at a box from a direction, at the distance that fits it
  const fit = useCallback((box, dir, k = 0.95) => {
    const a = api.current;
    const ctr = box.getCenter(new THREE.Vector3());
    const r = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 0.5);
    camera(ctr.clone().addScaledVector(dir.clone().normalize(), (r / Math.tan((a.camera.fov * Math.PI) / 360)) * k / Math.min(a.camera.aspect, 1)), ctr);
  }, [camera]);

  const view = useCallback((name = "iso") => {
    const b = meta.box;
    if (!api.current || !b) return;
    fit(b, new THREE.Vector3(...(VIEWS[name] || VIEWS.iso)), name === "low" ? 0.6 : 0.95);
    if (name === "low") {
      api.current.controls?.target.setY(b.min.y + (b.getSize(new THREE.Vector3()).length() / 2) * 0.15);
      api.current.controls?.update();
      api.current.invalidate();
    }
  }, [fit, meta.box]);

  const frame = useCallback((name) => {
    const a = api.current, root = rootRef.current;
    if (!a || !root) return;
    const box = new THREE.Box3();
    root.traverse((o) => { if (o.isMesh && (partName(o) === name || partName(o).startsWith(name + "/"))) box.expandByObject(o); });   // a part or a group
    if (box.isEmpty()) return;
    fit(box, a.camera.position.clone().sub(a.controls?.target || box.getCenter(new THREE.Vector3())), 1.4);
    setPicked(name);
  }, [fit]);

  const flyTo = useCallback((c) => {
    if (!api.current || !c?.camera) return;
    camera(new THREE.Vector3(...c.camera.position), new THREE.Vector3(...c.camera.target));
    setActive(c.id);
  }, [camera]);

  const onLoaded = useCallback((root) => {
    rootRef.current = root;
    setRoot(root);
    const slots = new Map(), groups = new Map();
    let tris = 0;
    root.traverse((o) => {
      if (!o.isMesh) return;
      slots.set(o.userData.std.name, o.userData.true);
      tris += (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3;
      const pn = partName(o), g = pn.split("/")[0];
      groups.set(g, [...(groups.get(g) || []), { name: pn, slot: o.userData.std.name }]);
    });
    const u = root.userData;
    setScene({
      tris, slots: [...slots.entries()], groups: [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0])),
      palettes: u.palettes || (u.filaments ? { print: u.filaments } : {}),
      meta: { unit: u.unit || "units", mmPerUnit: u.mm_per_unit || null, box: new THREE.Box3().setFromObject(root) },
      gridfinity: u.gridfinity || null,
    });
    // roles a gridfinity scene starts hidden (a baseplate already in the drawer), once per file
    if (u.gridfinity?.hide?.length && !fitted.current) {
      const off = Object.entries(u.gridfinity.roles).filter(([, r]) => u.gridfinity.hide.includes(r)).map(([p]) => p);
      setHiddenGroups((h) => new Set([...h, ...off]));
    }
  }, []);

  useEffect(() => {
    if (meta.box && api.current && !fitted.current) { fitted.current = true; view(params.get("view") || "iso"); }
  }, [meta.box, view]);

  const snap = useCallback(async (name = "view") => {
    const a = api.current;
    a.controls?.update();
    a.gl.render(a.scene, a.camera);   // a hidden tab may not have drawn the latest camera yet
    const r = await fetch(`/api/snap?f=${q(f)}&view=${name}`, { method: "POST", body: a.gl.domElement.toDataURL("image/png") });
    const j = await r.json();
    setFlash(`Saved ${j.path.split("/").slice(-3).join("/")}`);
    setTimeout(() => setFlash(null), 2500);
    return j.path;
  }, [f]);

  useEffect(() => {
    // look(eye, target) takes model coords (Z up), as the scene script uses
    const look = (eye, target) => camera(new THREE.Vector3(...fromModel(eye)), new THREE.Vector3(...fromModel(target)));
    window.golem = {
      view, snap, look, frame, palette: setPalette, ruler: setRuler, overlay: setOverlay, supports: setSupOverlay, bands: setBands, nozzle: setNozzle, lod: setLod,
      swaps: () => swaps, checks: () => checks, lods: () => lods, tris: () => scene.tris, comments: () => comments,
      size: () => meta.box && meta.box.getSize(new THREE.Vector3()).toArray(),
      flyTo: (id) => flyTo(comments.find((c) => c.id === id)),
    };
  }, [view, snap, camera, frame, flyTo, comments, lods, scene, meta, checks, swaps]);

  useEffect(() => {
    const cycle = (v) => { const k = ["", ...Object.keys(palettes)]; return k[(k.indexOf(v) + 1) % k.length]; };
    const keys = { e: setEdges, c: setCommenting, t: setToon, r: setRuler, k: setOverlay, s: setBands };
    const onKey = (e) => {
      if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
      if (keys[e.key]) keys[e.key]((v) => !v);
      if (e.key === "p") setPalette(cycle);
      if (KEY_VIEWS[e.key]) view(KEY_VIEWS[e.key]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [view, palettes]);

  const rebuild = useCallback((values) => {
    setBuilding(true);
    setBuildError(null);
    fetch(`/api/rebuild?f=${q(f)}`, { method: "POST", body: JSON.stringify(values) }).then((r) => r.json())
      .then((j) => setBuildError(j.ok === false ? `Rebuild failed: ${j.log.split("\n").filter(Boolean).pop()}` : null))
      .catch((e) => setBuildError(String(e))).finally(() => setBuilding(false));
  }, [f]);

  const pick = (p) => {
    const face = p.face == null ? null : info?.cad?.faces[p.face];
    setFaces(face ? [face.id] : []);
    if (commenting) setDraft({ ...p, info: face });
  };

  const addComment = (text) => {
    const a = api.current;
    const n = comments.reduce((m, x) => Math.max(m, x.n || 0), 0) + 1;
    a.gl.render(a.scene, a.camera);
    change({ shot: shotWithPin(a.gl.domElement, draft.point.clone().project(a.camera), n), upsert: {
      id: Math.random().toString(36).slice(2, 9),
      text, part: draft.part, slot: draft.slot,
      ...(draft.info && { face: draft.info, params: info.source?.params }),
      point: toModel(draft.point),
      three: draft.point.toArray().map((v) => Math.round(v * 1000) / 1000),
      normal: toModel(draft.normal),
      camera: { position: a.camera.position.toArray(), target: a.controls.target.toArray() },
      status: "open", created: new Date().toISOString(), model_built: mtime ? new Date(mtime).toISOString() : null,
    } });
    setDraft(null);
  };

  // exploded view: each stacked bin rises by its stack level times a gap, in model units
  const lift = useMemo(() => {
    const g = scene.gridfinity;
    if (!explode || !g) return null;
    const level = Object.fromEntries(g.bins.map((b) => [b.name, b.z_u > 0 ? 1 : 0]));
    return Object.fromEntries(Object.keys(g.roles).map((p) => [p, (level[p.split("/")[0]] || 0) * 40]));
  }, [explode, scene.gridfinity]);
  const size = useMemo(() => { if (!meta.box) return null; const v = meta.box.getSize(new THREE.Vector3()); return [v.x, v.z, v.y]; }, [meta.box]);
  const colorOf = useCallback((slot) => palettes[palette]?.[slot]?.color || scene.slots.find(([s]) => s === slot)?.[1], [palettes, palette, scene.slots]);
  const ctx = useMemo(() => ({
    ...scene, size, palette, setPalette, colorOf, hidden, setHidden, hiddenGroups, setHiddenGroups, hover, picked, frame, levels, mix, setMix,
  }), [scene, size, palette, colorOf, hidden, hiddenGroups, hover, picked, frame, levels, mix, setMix]);
  const url = mtime ? `/model/${q(shownFile)}?v=${mtime}` : null;
  const pins = comments.filter((c) => c.status !== "resolved" || active === c.id);
  const parts = scene.groups.reduce((n, [, p]) => n + p.length, 0);

  return (
    <ViewerContext.Provider value={ctx}>
      <div className="app">
        <div className="stage">
          <Canvas frameloop="demand" shadows camera={{ fov: 35, near: 0.1, far: 2000, position: [40, 30, 40] }}
            gl={{ preserveDrawingBuffer: true, antialias: true }} onPointerMissed={() => setActive(null)}>
            <color attach="background" args={["#e9eef2"]} />
            <hemisphereLight args={["#ffffff", "#9aa58f", 1.1]} />
            <directionalLight position={[25, 40, 18]} intensity={2.2} castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-0.0005}
              shadow-camera-left={-30} shadow-camera-right={30} shadow-camera-top={30} shadow-camera-bottom={-30} shadow-camera-far={120} />
            <Suspense fallback={null}>
              {url && <Bvh firstHitOnly><Model url={url} toon={toon} palette={palettes[palette]} hidden={hidden} hiddenGroups={hiddenGroups} lift={lift}
                onHover={setHover} onLoaded={onLoaded} onPick={pick} /></Bvh>}
            </Suspense>
            {pins.map((c) => <Pin key={c.id} c={c} active={active === c.id} onClick={() => flyTo(c)} />)}
            {draft && <Draft draft={draft} onSave={addComment} onCancel={() => setDraft(null)} />}
            <OrbitControls makeDefault enableDamping={false} />
            <FaceHighlight root={root} faces={faces} />
            {edges && info?.cad && <HardEdges root={root} />}
            <SectionCut cut={cut} box={meta.box} />
            {overlay && check?.file && (
              <Suspense fallback={null}><Overlay url={`/model/${q(dir + check.file)}?v=${check.built}`} /></Suspense>
            )}
            {supOverlay && supports?.file && (
              <Suspense fallback={null}><Overlay url={`/model/${q(dir + supports.file)}?v=${supports.built}`} /></Suspense>
            )}
            {bands && swapCounts.length > 0 && meta.box && <SwapBands swaps={swaps} counts={swapCounts} box={meta.box} />}
            {ruler && meta.box && <Ruler box={meta.box} unit={meta.unit} mmPerUnit={meta.mmPerUnit} />}
            <Rig api={api} />
          </Canvas>
          <div className="titlechip">
            <a href="/" title="all models">‹ all</a>
            <b title={f}>{f.split("/").pop()}</b>
            {lod && <span className="badge">{lod}</span>}
            {overlay && check?.file && <span className="badge warn">check {check.nozzle} mm</span>}
          </div>
          <div className="toolbar">
            <div className="group">
              {Object.keys(VIEWS).map((v, i) => <button key={v} className="tool" onClick={() => view(v)} title={`${v} view (${i + 1})`}>{v}</button>)}
            </div>
            <div className="group">
              <Toggle on={toon} set={setToon} label="toon" k="t" />
              <Toggle on={ruler} set={setRuler} label="ruler" k="r" />
              <Toggle on={commenting} set={setCommenting} label="pin notes" k="c" />
            </div>
            <div className="group"><button className="tool" onClick={() => snap("view")} title="save a PNG to _out/snaps">snapshot</button></div>
          </div>
          <div className="statusbar">
            <span>{scene.tris.toLocaleString()} tris</span>
            <span>{parts} parts</span>
            {size && <span>{size.map(fmt).join(" × ")} {meta.unit}{meta.mmPerUnit ? ` · ${size.map((d) => fmt(d * meta.mmPerUnit)).join(" × ")} mm` : ""}</span>}
            <span className="spacer" />
            <span>{hover || (commenting ? "click the model to pin a note" : "")}</span>
          </div>
          {flash && <div className="flash">{flash}</div>}
        </div>
        <aside>
          {(info?.cad || info?.source) && <CadPanel info={info} picked={faces} setPicked={setFaces} rebuild={rebuild} building={building}
            error={buildError} edges={edges} setEdges={setEdges} cut={cut} setCut={setCut} />}
          <ColorsPanel />
          <OutlinerPanel file={f.split("/").pop()} lods={lods} base={base} pickVersion={pickVersion} tris={fullTris} />
          <PrintPanel printer={printer} lod={lod}
            checking={checking} checks={checks} check={check} setNozzle={setNozzle} overlay={overlay} setOverlay={setOverlay}
            supports={supports} supOverlay={supOverlay} setSupOverlay={setSupOverlay}
            swaps={swaps} oneNozzle={one} setOneNozzle={setOneNozzle} bands={bands} setBands={setBands} swapCounts={swapCounts}
            explode={explode} setExplode={setExplode} />
          <ReviewPanel comments={comments} change={change} send={send} review={review} active={active} flyTo={flyTo} />
        </aside>
      </div>
    </ViewerContext.Provider>
  );
}
