/**
 * Categorical series colours, assigned in fixed order (validated for colour-vision deficiency;
 * slots 2–3 are below 3:1 contrast, so every chart is paired with a table view and a legend).
 */
export const SERIES = ["#257de0", "#f47230", "#00b894"] as const;
export const GRID = "#e0e0e0";
export const AXIS = { fontSize: 12, fill: "#666666" };

/** Legend labels use the text colour, not the series colour (the swatch carries identity). */
export const legendText = (value: string) => <span style={{ color: "#191919" }}>{value}</span>;
