import { MapContainer, Polyline, TileLayer } from "react-leaflet";
import type { LatLngBoundsExpression } from "leaflet";
import type { MapConfig, TransportResult } from "../types";

export default function RouteMap({
  result,
  config,
}: {
  result: TransportResult;
  config: MapConfig | null;
}) {
  const coordinates = result.route_geometry?.coordinates;
  const positions = (coordinates ?? [])
    .filter((coordinate) => coordinate.length >= 2 && coordinate.every(Number.isFinite))
    .map(([longitude, latitude]): [number, number] => [latitude, longitude]);
  if (!config || positions.length < 2) return null;

  return (
    <div className="map-shell transport-map">
      <MapContainer
        key={`${result.origin}-${result.destination}`}
        bounds={positions as LatLngBoundsExpression}
        boundsOptions={{ padding: [24, 24] }}
        scrollWheelZoom={false}
        className="map-canvas"
      >
        <TileLayer url={config.url} attribution={config.attribution} />
        <Polyline positions={positions} pathOptions={{ color: "#245347", weight: 5 }} />
      </MapContainer>
      <p className="map-credit">Driving route from OSRM. Map tiles © OpenStreetMap contributors.</p>
    </div>
  );
}
