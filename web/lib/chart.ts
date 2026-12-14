// Small pure helpers for the SVG price chart (no chart library needed).

export function scale([d0, d1]: [number, number], [r0, r1]: [number, number]): (v: number) => number {
  if (d1 === d0) return () => (r0 + r1) / 2;
  return (v) => r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);
}

/** A closed area between the lower and upper band: along the top, then back along the bottom. */
export function bandPath(pts: { x: number; lo: number; hi: number }[], sx: (v: number) => number, sy: (v: number) => number): string {
  if (!pts.length) return "";
  const r = (n: number) => Math.round(n * 10) / 10;
  const top = pts.map((p, i) => `${i ? "L" : "M"}${r(sx(p.x))},${r(sy(p.hi))}`);
  const bottom = [...pts].reverse().map((p) => `L${r(sx(p.x))},${r(sy(p.lo))}`);
  return top.join("") + bottom.join("") + "Z";
}

export function linePath(pts: { x: number; y: number }[], sx: (v: number) => number, sy: (v: number) => number): string {
  const r = (n: number) => Math.round(n * 10) / 10;
  return pts.map((p, i) => `${i ? "L" : "M"}${r(sx(p.x))},${r(sy(p.y))}`).join("");
}
