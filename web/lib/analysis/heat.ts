import type { Fixation, FixationGrid, Size } from "@/lib/schema.gen";

/** The desktop fold every heat map is drawn over, in page px. */
export const FOLD: Size = { w: 1440, h: 900 };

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

/**
 * Bins one visitor's fixations above the fold into a cols × rows grid,
 * weighted by dwell. Every event carries desktop page px, mobile visitors' too.
 */
export function fixationCells(fixations: Fixation[], cols = 12, rows = 8): HeatCell[] {
  const cw = FOLD.w / cols;
  const ch = FOLD.h / rows;
  const cells: HeatCell[] = Array.from({ length: cols * rows }, (_, i) => ({
    x: (i % cols) * cw,
    y: Math.floor(i / cols) * ch,
    w: cw,
    h: ch,
    heat: 0,
  }));
  for (const { x, y, duration_ms } of fixations) {
    if (x < 0 || y < 0 || x >= FOLD.w || y >= FOLD.h) continue;
    cells[Math.floor(y / ch) * cols + Math.floor(x / cw)].heat += duration_ms;
  }
  return normalise(cells);
}

function normalise(cells: HeatCell[]): HeatCell[] {
  const max = Math.max(0, ...cells.map((cell) => cell.heat));
  return max > 0 ? cells.map((cell) => ({ ...cell, heat: cell.heat / max })) : [];
}

/**
 * A blob of attention, drawn as a soft density kernel. Overlapping kernels add up and the sum is
 * coloured through the turbo scale, so a page reads like eye-tracking output.
 */
export interface Blob {
  /** Centre and size in fold px. */
  cx: number;
  cy: number;
  w: number;
  h: number;
  /** 0 (faint) to 3 (hottest): how much density the kernel adds. */
  tier: number;
  /** The neighbourhood's summed heat, in the cells' units. */
  mass: number;
}

/** The gaze dot's colour, Leo's lime #E4F222. */
export const HEAT_COLOUR = "#E4F222";

const TIER_FLOOR = [0.1, 0.3, 0.5, 0.75];

/**
 * One blob per local peak, coolest first so the hottest paint on top. A peak
 * is a cell at least as warm as its eight neighbours; its blob centres on the
 * neighbourhood's weighted centre and grows with its heat, so a page gets a
 * handful of distinct blobs rather than a haze of one per cell.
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
      return {
        cx,
        cy,
        w: cell.w * (2.6 + 3.2 * spread),
        h: cell.h * (1.8 + 2 * spread),
        tier: TIER_FLOOR.findLastIndex((floor) => cell.heat >= floor),
        mass,
      };
    });
}

/** The warmest cell over the fold as a share of all the page's attention, so normalised heat converts back. */
export function foldPeak(grid: FixationGrid, fold: Size = FOLD): number {
  const ch = grid.page.h / grid.rows;
  const rows = Math.min(grid.rows, Math.ceil(fold.h / ch));
  return Math.max(0, ...grid.weights.slice(0, rows * grid.cols));
}
