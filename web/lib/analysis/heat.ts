import type { Fixation, FixationGrid, Size } from "@/lib/schema.gen";

/** The desktop fold every heat map is drawn over, in page px. */
export const FOLD: Size = { w: 1440, h: 900 };

/**
 * Mobile visitors' fixations are in the 390-wide mobile page's px. Their first
 * viewport is mapped onto the desktop fold, viewport to viewport.
 */
const MOBILE_VIEWPORT: Size = { w: 390, h: 844 };

/** One cell of attention over the fold: a box in fold px and its weight, 0–1 of the hottest cell. */
export interface HeatCell {
  x: number;
  y: number;
  w: number;
  h: number;
  heat: number;
}

/** The grid's rows that overlap the fold, scaled so the hottest cell is 1. */
export function foldCells(grid: FixationGrid, fold: Size = FOLD): HeatCell[] {
  const cw = grid.page.w / grid.cols;
  const ch = grid.page.h / grid.rows;
  const sx = fold.w / grid.page.w;
  const rows = Math.min(grid.rows, Math.ceil(fold.h / ch));
  const cells: HeatCell[] = [];
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < grid.cols; c++) {
      const weight = grid.weights[r * grid.cols + c] ?? 0;
      cells.push({ x: c * cw * sx, y: r * ch * sx, w: cw * sx, h: ch * sx, heat: weight });
    }
  }
  return normalise(cells);
}

/** Bins one visitor's fixations above the fold into a cols × rows grid, weighted by dwell. */
export function fixationCells(fixations: Fixation[], cols = 12, rows = 8): HeatCell[] {
  const mobile = isMobileScanpath(fixations);
  const cw = FOLD.w / cols;
  const ch = FOLD.h / rows;
  const cells: HeatCell[] = Array.from({ length: cols * rows }, (_, i) => ({
    x: (i % cols) * cw,
    y: Math.floor(i / cols) * ch,
    w: cw,
    h: ch,
    heat: 0,
  }));
  for (const fixation of fixations) {
    const { x, y } = toFold(fixation, mobile);
    if (x < 0 || y < 0 || x >= FOLD.w || y >= FOLD.h) continue;
    cells[Math.floor(y / ch) * cols + Math.floor(x / cw)].heat += fixation.duration_ms;
  }
  return normalise(cells);
}

/**
 * crowd.visit doesn't say which device a visitor used. Mobile scanpaths never
 * leave the 390 px wide mobile page, and desktop ones always do in practice.
 */
export function isMobileScanpath(fixations: Fixation[]): boolean {
  return fixations.length > 0 && fixations.every((f) => f.x <= MOBILE_VIEWPORT.w);
}

/** A fixation's position over the desktop fold, in fold px. */
export function toFold({ x, y }: Fixation, mobile: boolean): { x: number; y: number } {
  if (!mobile) return { x, y };
  return { x: (x * FOLD.w) / MOBILE_VIEWPORT.w, y: (y * FOLD.h) / MOBILE_VIEWPORT.h };
}

function normalise(cells: HeatCell[]): HeatCell[] {
  const max = Math.max(0, ...cells.map((cell) => cell.heat));
  return max > 0 ? cells.map((cell) => ({ ...cell, heat: cell.heat / max })) : [];
}

/** A soft attention blob, as in Paper's "Heat Map" frame: an ellipse filled with a radial gradient. */
export interface Blob {
  /** Centre and size in fold px. */
  cx: number;
  cy: number;
  w: number;
  h: number;
  gradient: string;
}

/** The four gradients of Paper's "Heat Map" frame, coolest to hottest. */
const RAMP = [
  "#2BD99B80 0%, #2F6BFF40 58%, #2F6BFF00 100%",
  "#FFD23CD9 0%, #2BD99B99 42%, #2F6BFF4D 72%, #2F6BFF00 100%",
  "#FF7A1FF2 0%, #FFD23CB3 38%, #2BD99B66 68%, #2F6BFF00 100%",
  "#E5172E 0%, #FF7A1FE6 28%, #FFD23CB3 52%, #2BD99B66 76%, #2F6BFF00 100%",
];
const TIER_FLOOR = [0.1, 0.3, 0.5, 0.75];

/**
 * One blob per local peak, coolest first so the hottest paint on top. A peak
 * is a cell at least as warm as its eight neighbours; its blob centres on the
 * neighbourhood's weighted centre and grows with its heat, so a page gets a
 * handful of distinct blobs, as in Paper, rather than a haze of one per cell.
 */
export function blobs(cells: HeatCell[]): Blob[] {
  const byPosition = new Map(cells.map((cell) => [`${Math.round(cell.x)},${Math.round(cell.y)}`, cell]));
  const neighbours = (cell: HeatCell) =>
    [-1, 0, 1].flatMap((dy) =>
      [-1, 0, 1].flatMap((dx) => {
        const key = `${Math.round(cell.x + dx * cell.w)},${Math.round(cell.y + dy * cell.h)}`;
        const neighbour = byPosition.get(key);
        return neighbour ? [neighbour] : [];
      }),
    );

  return cells
    .filter((cell) => cell.heat >= TIER_FLOOR[0] && neighbours(cell).every((n) => n.heat <= cell.heat))
    .sort((a, b) => a.heat - b.heat)
    .map((cell) => {
      const around = neighbours(cell);
      const mass = around.reduce((sum, n) => sum + n.heat, 0);
      const cx = around.reduce((sum, n) => sum + (n.x + n.w / 2) * n.heat, 0) / mass;
      const cy = around.reduce((sum, n) => sum + (n.y + n.h / 2) * n.heat, 0) / mass;
      const spread = Math.min(1, mass / 4);
      const tier = TIER_FLOOR.findLastIndex((floor) => cell.heat >= floor);
      return {
        cx,
        cy,
        w: cell.w * (2.6 + 3.2 * spread),
        h: cell.h * (1.8 + 2 * spread),
        gradient: `radial-gradient(circle farthest-corner at 50% 50% in oklab, ${RAMP[tier]})`,
      };
    });
}
