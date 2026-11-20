// The application and evaluator share a fixed UTC clock (requirement ROOT). ARC_NOW overrides it.
export const now = () => process.env.ARC_NOW ?? "2026-07-21T12:02:00.000Z";
