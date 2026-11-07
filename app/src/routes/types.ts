// The shape of one entry in a route registry: a path and the element it renders.
// Session F1 made it (WP3); App.tsx turns every entry into a react-router Route.
export type AppRoute = { path: string; element: React.ReactNode };
