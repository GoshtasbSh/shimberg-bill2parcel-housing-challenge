// HTML scale bar and north arrow that sit beside the map, copied from the prototype's .float.scale: an N arrow and a 0, 50, 100, 200 Miles bar 200 px wide.
// Session 09; distances are approximate, so the accessible name says so, and the host decides where it floats and hides it on phones.
export function ScaleBar({ className }: { className?: string }): React.JSX.Element {
  return (
    <div className={`map-scale${className ? ` ${className}` : ""}`} data-testid="scale-bar" role="img" aria-label="Scale, approximate: 0 to 200 miles; north is up">
      <div className="map-scale-n" data-testid="north-arrow">N<br /><svg width="14" height="18" viewBox="0 0 14 18" aria-hidden="true"><path d="M7 1l6 16-6-4-6 4z" fill="currentColor" /></svg></div>
      <div className="map-scale-bar">
        <div className="map-scale-ticks"><span>0</span><span>50</span><span>100</span><span>200 Miles</span></div>
        <div className="map-scale-line"><i style={{ left: "25%" }} /><i style={{ left: "50%" }} /></div>
      </div>
    </div>
  );
}
