// A "cells" field: rows of named cells drawn as a plan with the last row on top. Drag a wall
// between cells to change their widths, or between rows to change their depths. Reads and writes
// text: rows split by "/", cells by ",", a cell's width weight after ":", a row's depth weight
// after ";" ("a,b:1.5;2/c"). ends labels the top and bottom edges (["back", "front"]). extent
// ([width, depth] in mm) draws the plan to scale and labels each cell with its size, with gap mm
// of wall between cells. grid ({ value: "3x3x7", set, pitch, inset }) draws the first two numbers
// as cells along the outside edges, clickable to add or remove one, and sizes the plan from them.
import { Fragment, useEffect, useState } from "react";
import { useMenu } from "./ui.jsx";

const parse = (text) => (text || "").split("/").map((r) => {
  const [cells, w] = r.split(";");
  return {
    w: w ? Number(w) : 1,
    cells: cells.split(",").map((c) => { const [name, cw] = c.split(":"); return { name, w: cw ? Number(cw) : 1 }; }),
  };
});
const weight = (w) => (Math.abs(w - 1) < 0.01 ? "" : +w.toFixed(2));
const format = (rows) => rows.map((r) =>
  r.cells.map((c) => (weight(c.w) === "" ? c.name : `${c.name}:${weight(c.w)}`)).join(",") + (weight(r.w) === "" ? "" : `;${weight(r.w)}`)).join("/");

// Moves weight between neighbours a and b of list as the pointer travels along the plan's size.
function dragPair(e, list, a, b, size, axis, apply, done) {
  e.preventDefault();
  const total = list.reduce((n, x) => n + x.w, 0), pair = list[a].w + list[b].w;
  const p0 = axis === "x" ? e.clientX : e.clientY, w0 = list[a].w;
  let last = null;
  const move = (ev) => {
    const d = ((axis === "x" ? ev.clientX : ev.clientY) - p0) / size * total;
    const w = Math.min(pair - 0.2, Math.max(0.2, Math.round((w0 + d) * 10) / 10));
    last = apply(w, +(pair - w).toFixed(1));
  };
  const up = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    if (last) done(last);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}

// Each span's length when total is split by weight with gap between spans.
const spans = (list, total, gap) => {
  const sum = list.reduce((n, x) => n + x.w, 0), free = total - gap * (list.length - 1);
  return list.map((x) => (free * x.w) / sum);
};
const mm = (v) => (v >= 100 ? Math.round(v) : +v.toFixed(1));

// One bar per grid cell along an edge; the last can be removed, a dashed bar adds one.
function GridRuler({ n, axis, onChange }) {
  return (
    <div className={`grid-ruler ${axis}`}>
      {Array.from({ length: n }, (_, i) => i === n - 1 && n > 1
        ? <button key={i} type="button" className="grid-bar last" title="remove a grid cell" onClick={() => onChange(n - 1)}>×</button>
        : <span key={i} className="grid-bar" />)}
      <button type="button" className="grid-bar add" title="add a grid cell" onClick={() => onChange(n + 1)}>+</button>
    </div>
  );
}

export function CellsEditor({ value, onChange, ends = [], extent, gap = 0, grid }) {
  const nums = grid ? String(grid.value).split("x").map(Number) : null;
  if (nums) extent = [grid.pitch * nums[0] - grid.inset, grid.pitch * nums[1] - grid.inset];
  const setGrid = (i, v) => grid.set(nums.map((x, j) => (j === i ? v : x)).join("x"));
  const [rows, setRows] = useState(() => parse(value));
  useEffect(() => setRows(parse(value)), [value]);
  const commit = (next) => {
    setRows(next);
    if (format(next) !== value) onChange(format(next));
  };
  const mapRow = (ri, f) => rows.map((r, i) => (i === ri ? f(r) : r));
  const setCells = (ri, f) => mapRow(ri, (r) => ({ ...r, cells: f(r.cells) }));

  const dragCell = (e, ri, ci) => dragPair(e, rows[ri].cells, ci, ci + 1, e.currentTarget.parentElement.getBoundingClientRect().width, "x",
    (wa, wb) => { const next = setCells(ri, (cs) => cs.map((c, j) => (j === ci ? { ...c, w: wa } : j === ci + 1 ? { ...c, w: wb } : c))); setRows(next); return next; },
    commit);
  // Rows are drawn back on top: the wall under row ri (dragged down) grows ri and shrinks ri - 1.
  const dragRow = (e, ri) => dragPair(e, rows, ri, ri - 1, e.currentTarget.parentElement.getBoundingClientRect().height, "y",
    (wa, wb) => { const next = rows.map((r, i) => (i === ri ? { ...r, w: wa } : i === ri - 1 ? { ...r, w: wb } : r)); setRows(next); return next; },
    commit);

  const onMenu = useMenu();
  const even = (list) => list.map((x) => ({ ...x, w: 1 }));
  const cellMenu = (ri, ci) => onMenu(() => [
    { label: "Split compartment", run: () => commit(setCells(ri, (cs) => cs.flatMap((c, j) => (j === ci ? [{ ...c, w: c.w / 2 }, { name: "", w: c.w / 2 }] : [c])))) },
    { label: "Remove compartment", run: () => commit(setCells(ri, (cs) => cs.filter((_, j) => j !== ci))), disabled: rows[ri].cells.length < 2 },
    { label: "Equal widths in this row", run: () => commit(setCells(ri, even)), disabled: rows[ri].cells.every((c) => c.w === 1) },
    "-",
    { label: `Add row${ends[0] ? ` at the ${ends[0]}` : ""}`, run: () => commit([...rows, { w: 1, cells: [{ name: "", w: 1 }] }]) },
    { label: "Remove row", run: () => commit(rows.filter((_, i) => i !== ri)), disabled: rows.length < 2, danger: true },
    { label: "Equal depths", run: () => commit(even(rows)), disabled: rows.every((r) => r.w === 1) },
  ]);
  const order = rows.map((r, ri) => [r, ri]).reverse();
  const depths = extent && spans(rows, extent[1], gap);
  const style = extent ? { "--ratio": extent[0] / extent[1] } : { height: rows.length * 30 };
  return (
    <div className={`plan ${extent ? "fixed" : ""}`} style={style}>
      {ends[0] && <span className="plan-edge top">{ends[0]}</span>}
      <button type="button" className="plan-addrow" title={`add a row${ends[0] ? ` at the ${ends[0]}` : ""}`}
        onClick={() => commit([...rows, { w: 1, cells: [{ name: "", w: 1 }] }])}>+</button>
      {order.map(([row, ri], k) => (
        <Fragment key={ri}>
          {k > 0 && <span className="plan-rowwall" title="drag to change the depths" onPointerDown={(e) => dragRow(e, ri + 1)} />}
          <div className="plan-row" style={{ flex: `${row.w} 1 0` }}>
            {row.cells.map((c, ci, cells, widths = extent && spans(cells, extent[0], gap)) => (
              <Fragment key={ci}>
                {ci > 0 && <span className="plan-wall" title="drag to change the widths" onPointerDown={(e) => dragCell(e, ri, ci - 1)} />}
                <div className="cell" style={{ flex: `${c.w} 1 0` }} onContextMenu={cellMenu(ri, ci)}>
                  <input value={c.name} placeholder="name" spellCheck={false}
                    onChange={(e) => setRows(setCells(ri, (cs) => cs.map((x, j) => (j === ci ? { ...x, name: e.target.value } : x))))}
                    onBlur={() => commit(rows)}
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } }} />
                  {extent ? <span className="cell-size">{mm(widths[ci])} × {mm(depths[ri])}</span>
                    : weight(c.w) !== "" && <span className="cell-size">{+c.w.toFixed(1)}×</span>}
                  {row.cells.length > 1 &&
                    <button type="button" className="cell-x" title="remove this cell"
                      onClick={() => commit(setCells(ri, (cs) => cs.filter((_, j) => j !== ci)))}>×</button>}
                </div>
              </Fragment>
            ))}
            <button type="button" className="cell-add" title="add a cell to this row"
              onClick={() => commit(setCells(ri, (cs) => [...cs, { name: "", w: 1 }]))}>+</button>
            {rows.length > 1 &&
              <button type="button" className="row-x" title="remove this row"
                onClick={() => commit(rows.filter((_, i) => i !== ri))}>×</button>}
          </div>
        </Fragment>
      ))}
      {ends[1] && <span className="plan-edge bottom">{ends[1]}</span>}
      {extent && <span className="plan-total">{mm(extent[0])} × {mm(extent[1])} mm inside</span>}
      {nums && <GridRuler n={nums[0]} axis="x" onChange={(v) => setGrid(0, v)} />}
      {nums && <GridRuler n={nums[1]} axis="y" onChange={(v) => setGrid(1, v)} />}
    </div>
  );
}
