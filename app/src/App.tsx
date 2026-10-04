// Root component of the Bill2Parcel workbench: the home placeholder at / and the kit gallery at /gallery.
// Session 09; the router itself is provided by main.tsx so tests can use a memory router.
import { Link, Route, Routes } from "react-router";
import Gallery from "./gallery/Gallery";

function Home(): React.JSX.Element {
  return (
    <main style={{ padding: 24 }}>
      <h1>Bill2Parcel</h1>
      <p>Workbench under construction</p>
      <p>
        <Link to="/gallery">Open the component gallery</Link>
      </p>
    </main>
  );
}

export default function App(): React.JSX.Element {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/gallery" element={<Gallery />} />
    </Routes>
  );
}
