// The refusal page title (ARCH-17, D-3.5), in its own module so the first-route PageState fallback can name it without pulling the
// lazy RefusalPage chunk into the entry. Session F5r made it (lead gate BUG fix, 2026-11-09); RefusalPage.tsx re-exports it.
export const REFUSAL_TITLE = "This run's data does not match this app version";
