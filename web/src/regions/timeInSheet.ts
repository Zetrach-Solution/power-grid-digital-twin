import { createContext } from "react";

/**
 * True for the time panel opened inside the phone's sheet, under the sheet's time row. That row carries play, the cursor's date and hour, and (with a window set) the way back to
 * the whole year, so the panel there leaves out its own (Designer, Zetrach-Solution/power-grid-dt-history#1538 follow-up) and runs no player of its own.
 */
export const TimeInSheet = createContext(false);
