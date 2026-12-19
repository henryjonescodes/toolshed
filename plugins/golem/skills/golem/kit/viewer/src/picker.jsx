import { useEffect, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

const q = (f) => encodeURIComponent(f);
const W = 320, H = 240;
const SIDECAR = /\.(lod-[^/]*|check-n[^/]*|overhang)\.glb$/;

// "projects/gridfinity/parts/boxes/build/x.glb" -> "gridfinity / boxes"
const groupOf = (f) => {
  const i = f.lastIndexOf("/");
  const dir = i < 0 ? "." : f.slice(0, i).replace(/\/build(?=\/|$)/, "");
  return dir.replace(/^projects\//, "").replace(/\/parts\//, " / ").replace(/\//g, " / ");
};
const nameOf = (f) => f.slice(f.lastIndexOf("/") + 1, -4).replace(/_/g, " ");
const ago = (ms) => {
  const m = (Date.now() - ms) / 60000;
  return m < 60 ? `${Math.max(1, Math.round(m))} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};

// One offscreen renderer draws every missing thumbnail in turn and the server keeps it beside the model.
let renderer;
async function renderThumb(f) {
  renderer ||= new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: true });
  renderer.setSize(W, H);
  renderer.setPixelRatio(2);
  const gltf = await new GLTFLoader().loadAsync(`/model/${f.split("/").map(q).join("/")}`);
  const scene = new THREE.Scene();
  const root = gltf.scene;
  root.rotation.x = 0;                              // GLBs are Y-up already
  scene.add(root);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8f98, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(3, 5, 4);
  scene.add(sun);
  const box = new THREE.Box3().setFromObject(root), size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
  const r = size.length() / 2 || 1;
  const cam = new THREE.PerspectiveCamera(30, W / H, r / 100, r * 100);
  cam.position.copy(c).add(new THREE.Vector3(1, 0.85, 1.15).normalize().multiplyScalar(r / Math.sin((30 * Math.PI) / 360) * 0.92));
  cam.lookAt(c);
  renderer.render(scene, cam);
  const png = renderer.domElement.toDataURL("image/png");
  root.traverse((o) => { o.geometry?.dispose(); [o.material].flat().forEach((m) => m?.dispose()); });
  await fetch(`/api/thumb?f=${q(f)}`, { method: "POST", body: png });
  return png;
}

// Every model, newest first, grouped by folder, each with a rendered thumbnail.
export function Picker() {
  const [list, setList] = useState([]);
  const [find, setFind] = useState("");
  const [thumbs, setThumbs] = useState({});
  useEffect(() => { fetch("/api/list").then((r) => r.json()).then(setList); }, []);
  useEffect(() => {
    let stop = false;
    (async () => {
      for (const m of list) {
        if (stop) return;
        if (m.thumb || SIDECAR.test(m.f)) continue;
        try {
          const png = await renderThumb(m.f);
          setThumbs((t) => ({ ...t, [m.f]: png }));
        } catch { /* a model that fails to load keeps its placeholder */ }
      }
    })();
    return () => { stop = true; };
  }, [list]);
  const groups = new Map();
  for (const m of list) {
    if (SIDECAR.test(m.f) || !m.f.toLowerCase().includes(find.toLowerCase())) continue;
    const g = groupOf(m.f);
    groups.set(g, [...(groups.get(g) || []), m]);
  }
  const src = (m) => thumbs[m.f] || (m.thumb && `/model/${m.thumb.split("/").map(q).join("/")}?t=${m.mtime}`);
  return (
    <div className="picker">
      <header>
        <h2>golem viewer</h2>
        <input autoFocus placeholder="Find a model" value={find} onChange={(e) => setFind(e.target.value)} />
      </header>
      {[...groups].map(([g, models]) => (
        <section key={g}>
          <h3>{g} <span>{models.length}</span></h3>
          <div className="cards">
            {models.map((m) => (
              <a key={m.f} className="card" href={`?f=${q(m.f)}`} title={m.f}>
                <div className="thumb">{src(m) ? <img src={src(m)} alt="" /> : <span className="spin" />}</div>
                <div className="cardname">{nameOf(m.f)}</div>
                <div className="cardmeta">{ago(m.mtime)}{m.open > 0 && <span className="badge warn">{m.open} open</span>}</div>
              </a>
            ))}
          </div>
        </section>
      ))}
      {!list.length && <p className="note">No models yet. Run a model script and it shows here.</p>}
    </div>
  );
}
