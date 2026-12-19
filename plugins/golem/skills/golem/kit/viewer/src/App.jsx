import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Canvas } from "@react-three/fiber";
import { Bvh, OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { CadPanel, FaceHighlight, HardEdges, SectionCut, faceAt } from "./cad.jsx";
import { Picker } from "./picker.jsx";
import { ColorsPanel, OutlinerPanel, PrintPanel, ReviewPanel } from "./panels.jsx";
import { Draft, Model, Overlay, Pin, Rig, Ruler, SwapBands, VIEWS, fromModel, partName, shotWithPin, toModel } from "./stage.jsx";
import { Icon, MenuHost, Popover, Properties, Seg, Toggle, ViewerContext, fmt, useFetched, usePolled } from "./ui.jsx";

const params = new URLSearchParams(location.search);
const q = (f) => encodeURIComponent(f);
const KEY_VIEWS = { 1: "iso", 2: "front", 3: "south", 4: "back", 5: "north", 6: "top", 7: "low" };

// The model's print files, fetched when the menu opens, each a plain download link.
function Downloads({ f }) {
  const [files, setFiles] = useState(null);
  useEffect(() => { fetch(`/api/files?f=${encodeURIComponent(f)}`).then((r) => r.json()).then(setFiles); }, [f]);
  if (!files) return <div className="menu"><span className="muted">Looking…</span></div>;
  if (!files.length) return <div className="menu"><span className="muted">No print files beside this model.</span></div>;
  return (
    <div className="menu">
      {files.map((x) => (
        <a key={x.url} className="menu-link" href={x.url} download={x.name}>
          <span>{x.name}</span><kbd>{x.bytes > 1e6 ? `${(x.bytes / 1e6).toFixed(1)} MB` : `${Math.round(x.bytes / 1e3)} KB`}</kbd>
        </a>
      ))}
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
  const [menu, setMenu] = useState(null);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme || "dark");
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem("golem.theme", theme); }, [theme]);
  const [building, setBuilding] = useState(0);
  const [preview, setPreview] = useState(null);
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
  // Prebuilt variants, loaded up front so a param change swaps the mesh before the rebuild lands.
  const variants = usePolled(info?.source?.prebuild ? `/api/variants?f=${q(f)}` : null, 2000, []);
  useEffect(() => variants.forEach((v) => useGLTF.preload(v.url)), [variants]);
  useEffect(() => setPreview(null), [f]);
  const sameParams = (a, b) => !!a && !!b && Object.keys(b).every((k) => String(a[k]) === String(b[k]));
  useEffect(() => { if (preview && sameParams(info?.source?.params, preview)) setPreview(null); }, [info, preview]);
  const variantUrl = !lod && variants.find((v) => sameParams(v.params, preview || info?.source?.params))?.url;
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
    const d = (r / Math.tan((a.camera.fov * Math.PI) / 360)) * k / Math.min(a.camera.aspect, 1);
    // big scenes (a whole multi-plate project) and narrow panes push the camera far out
    a.camera.far = Math.max(2000, (d + r) * 4);
    a.camera.near = a.camera.far / 20000;
    a.camera.updateProjectionMatrix();
    camera(ctr.clone().addScaledVector(dir.clone().normalize(), d), ctr);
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

  // Every request goes out at once; building counts the ones still answering.
  const rebuild = useCallback((values) => {
    setPreview(values);
    setBuilding((n) => n + 1);
    setBuildError(null);
    fetch(`/api/rebuild?f=${q(f)}`, { method: "POST", body: JSON.stringify(values) }).then((r) => r.json())
      .then((j) => setBuildError(j.ok === false ? `Rebuild failed: ${j.log.split("\n").filter(Boolean).pop()}` : null))
      .catch((e) => setBuildError(String(e))).finally(() => setBuilding((n) => n - 1));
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
  const url = variantUrl || (mtime ? `/model/${q(shownFile)}?v=${mtime}` : null);
  const pins = comments.filter((c) => c.status !== "resolved" || active === c.id);
  const parts = scene.groups.reduce((n, [, p]) => n + p.length, 0);

  return (
    <ViewerContext.Provider value={ctx}>
      <MenuHost>
      <div className="app">
        <div className="stage">
          <Canvas frameloop="demand" shadows camera={{ fov: 35, near: 0.1, far: 2000, position: [40, 30, 40] }}
            gl={{ preserveDrawingBuffer: true, antialias: true }} onPointerMissed={() => { setActive(null); setMenu(null); }}>
            <color attach="background" args={[theme === "dark" ? "#2b2f33" : "#e9eef2"]} />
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
              <Popover id="view" label="View" menu={menu} setMenu={setMenu} title="camera views (1 to 7)">
                <div className="menu">
                  {Object.keys(VIEWS).map((v, i) => (
                    <button key={v} onClick={() => { view(v); setMenu(null); }}><span>{v}</span><kbd>{i + 1}</kbd></button>
                  ))}
                </div>
              </Popover>
              <Toggle on={toon} set={setToon} label="Outline" k="t" />
              {info?.cad && <Toggle on={edges} set={setEdges} label="Edges" k="e" />}
              <Toggle on={ruler} set={setRuler} label="Ruler" k="r" />
              <Popover id="section" label="Section" on={!!cut} menu={menu} setMenu={setMenu} title="cut the model open to see inside">
                <Seg value={cut?.axis || ""} onChange={(a) => setCut(a ? { axis: a, at: cut?.at ?? 0.5 } : null)}
                  options={[["", "Off"], ["x", "X"], ["y", "Y"], ["z", "Z"]]} />
                {cut && <input type="range" className="cut" min="0" max="1" step="0.005" value={cut.at}
                  onChange={(e) => setCut({ ...cut, at: Number(e.target.value) })} />}
              </Popover>
            </div>
            <div className="group">
              <Toggle on={commenting} set={setCommenting} label="Note" k="c" />
              <Popover id="download" label="Download" menu={menu} setMenu={setMenu} title="save the model's print files">
                <Downloads f={f} />
              </Popover>
              <button className="tool" onClick={() => snap("view")} title="save a PNG to _out/snaps">Snapshot</button>
              <button className="tool icon-tool" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} title={`switch to ${theme === "dark" ? "light" : "dark"}`}>
                <Icon name={theme === "dark" ? "sun" : "moon"} size={14} />
              </button>
            </div>
          </div>
          <div className="statusbar">
            <span>{scene.tris.toLocaleString()} tris</span>
            <span>{parts} parts</span>
            {size && <span>{size.map(fmt).join(" × ")} {meta.unit}{meta.mmPerUnit && !(meta.unit === "mm" && meta.mmPerUnit === 1) ? ` · ${size.map((d) => fmt(d * meta.mmPerUnit)).join(" × ")} mm` : ""}</span>}
            <span className="spacer" />
            <span>{hover || (commenting ? "click the model to pin a note" : "")}</span>
          </div>
          {flash && <div className="flash">{flash}</div>}
        </div>
        <aside onContextMenu={(e) => e.preventDefault()}>
          <OutlinerPanel file={f.split("/").pop()} lods={lods} base={base} pickVersion={pickVersion} tris={fullTris}
            explode={explode} setExplode={setExplode} />
          <Properties tabs={[
            (info?.cad || info?.source) && { id: "part", icon: "part", label: "Part", body: (
              <CadPanel info={info} picked={faces} setPicked={setFaces} rebuild={rebuild} preview={setPreview} building={building > 0} error={buildError} />) },
            { id: "colors", icon: "colors", label: "Colors", body: <ColorsPanel /> },
            { id: "print", icon: "print", label: "Print", badge: check?.red_mm2 >= 1 ? "!" : null, badgeTone: "red", body: (
              <PrintPanel printer={printer} lod={lod}
                checking={checking} checks={checks} check={check} setNozzle={setNozzle} overlay={overlay} setOverlay={setOverlay}
                supports={supports} supOverlay={supOverlay} setSupOverlay={setSupOverlay}
                swaps={swaps} oneNozzle={one} setOneNozzle={setOneNozzle} bands={bands} setBands={setBands} swapCounts={swapCounts} />) },
            { id: "notes", icon: "notes", label: "Notes", badge: comments.filter((c) => c.status !== "resolved").length || null, body: (
              <ReviewPanel comments={comments} change={change} send={send} review={review} active={active} flyTo={flyTo} />) },
          ]} />
        </aside>
      </div>
      </MenuHost>
    </ViewerContext.Provider>
  );
}
