// The county map component slot of the results pages. Session F3 made it (WP1). The route file (app/src/routes/public/results.tsx)
// owns every dynamic import of the results pages (page, outlines), because a dynamic import inside a lazy chunk makes rolldown split
// React out of the first-route chunk (+1.6 KB gz, over the ARCH-18 cap; measured 2026-11-09); the page reads the map through this slot.
import { createContext, useContext, type ComponentProps, type ComponentType } from "react";
import type CountyMapType from "./CountyMap";

export type MapComponent = ComponentType<ComponentProps<typeof CountyMapType>>;

const Slot = createContext<MapComponent | null>(null);

export const MapSlot = Slot.Provider;

/** The lazy county map the route passed in (null in unit tests that render a page without the route). */
export function useCountyMap(): MapComponent | null {
  return useContext(Slot);
}
