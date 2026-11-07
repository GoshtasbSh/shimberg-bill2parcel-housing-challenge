// Index of the generated Figma icon components (app/scripts/icons.mjs); do not edit, run `pnpm icons`.
// FIGMA_ICONS maps each Figma icon name (Icon/<slug>) to its component. Session F1 made it.
import { IconAlert } from "./alert";
import { IconArrowRight } from "./arrow-right";
import { IconBook } from "./book";
import { IconChart } from "./chart";
import { IconCheckCircle } from "./check-circle";
import { IconCheck } from "./check";
import { IconChevronDown } from "./chevron-down";
import { IconChevronRight } from "./chevron-right";
import { IconCircleDashed } from "./circle-dashed";
import { IconCircleSlash } from "./circle-slash";
import { IconClock } from "./clock";
import { IconCommand } from "./command";
import { IconCopy } from "./copy";
import { IconDatabase } from "./database";
import { IconDownload } from "./download";
import { IconEngine } from "./engine";
import { IconExternal } from "./external";
import { IconFileText } from "./file-text";
import { IconFilter } from "./filter";
import { IconGrid } from "./grid";
import { IconHome } from "./home";
import { IconInfo } from "./info";
import { IconKey } from "./key";
import { IconLayers } from "./layers";
import { IconLock } from "./lock";
import { IconMap } from "./map";
import { IconMenu } from "./menu";
import { IconMoon } from "./moon";
import { IconPin } from "./pin";
import { IconPlay } from "./play";
import { IconQuote } from "./quote";
import { IconScale } from "./scale";
import { IconSearch } from "./search";
import { IconShare } from "./share";
import { IconShieldCheck } from "./shield-check";
import { IconSliders } from "./sliders";
import { IconSparkles } from "./sparkles";
import { IconStop } from "./stop";
import { IconTable } from "./table";
import { IconTerminal } from "./terminal";
import { IconTrace } from "./trace";
import { IconUndo } from "./undo";
import { IconUpload } from "./upload";
import { IconX } from "./x";

export { IconAlert, IconArrowRight, IconBook, IconChart, IconCheckCircle, IconCheck, IconChevronDown, IconChevronRight, IconCircleDashed, IconCircleSlash, IconClock, IconCommand, IconCopy, IconDatabase, IconDownload, IconEngine, IconExternal, IconFileText, IconFilter, IconGrid, IconHome, IconInfo, IconKey, IconLayers, IconLock, IconMap, IconMenu, IconMoon, IconPin, IconPlay, IconQuote, IconScale, IconSearch, IconShare, IconShieldCheck, IconSliders, IconSparkles, IconStop, IconTable, IconTerminal, IconTrace, IconUndo, IconUpload, IconX };

export const FIGMA_ICONS = {
  "alert": IconAlert,
  "arrow-right": IconArrowRight,
  "book": IconBook,
  "chart": IconChart,
  "check-circle": IconCheckCircle,
  "check": IconCheck,
  "chevron-down": IconChevronDown,
  "chevron-right": IconChevronRight,
  "circle-dashed": IconCircleDashed,
  "circle-slash": IconCircleSlash,
  "clock": IconClock,
  "command": IconCommand,
  "copy": IconCopy,
  "database": IconDatabase,
  "download": IconDownload,
  "engine": IconEngine,
  "external": IconExternal,
  "file-text": IconFileText,
  "filter": IconFilter,
  "grid": IconGrid,
  "home": IconHome,
  "info": IconInfo,
  "key": IconKey,
  "layers": IconLayers,
  "lock": IconLock,
  "map": IconMap,
  "menu": IconMenu,
  "moon": IconMoon,
  "pin": IconPin,
  "play": IconPlay,
  "quote": IconQuote,
  "scale": IconScale,
  "search": IconSearch,
  "share": IconShare,
  "shield-check": IconShieldCheck,
  "sliders": IconSliders,
  "sparkles": IconSparkles,
  "stop": IconStop,
  "table": IconTable,
  "terminal": IconTerminal,
  "trace": IconTrace,
  "undo": IconUndo,
  "upload": IconUpload,
  "x": IconX,
} as const;

export type FigmaIconName = keyof typeof FIGMA_ICONS;
