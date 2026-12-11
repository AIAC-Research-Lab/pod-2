import { useEffect, useMemo } from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import type { LatLngBoundsExpression } from "leaflet";
import type { DestinationLocation, MapConfig, Place } from "../types";

interface MapViewProps {
  center: DestinationLocation;
  places: Place[];
  config: MapConfig;
  selectedPlaceId?: string;
  routeLines?: Array<Array<[number, number]>>;
  onSelectPlace?: (place: Place) => void;
  onAddPlace?: (place: Place) => void;
}

const EMPTY_ROUTE_LINES: Array<Array<[number, number]>> = [];

function FitPlaces({
  places,
  center,
  routeLines,
}: {
  places: Place[];
  center: DestinationLocation;
  routeLines: Array<Array<[number, number]>>;
}) {
  const map = useMap();
  const bounds = useMemo<LatLngBoundsExpression>(
    () => [
      [center.latitude, center.longitude] as [number, number],
      ...places.map((place): [number, number] => [place.latitude, place.longitude]),
      ...routeLines.flat(),
    ],
    [center, places, routeLines],
  );
  useEffect(() => {
    if (places.length > 0) {
      map.fitBounds(bounds, { padding: [24, 24], maxZoom: 14 });
    }
  }, [bounds, map, places.length]);
  return null;
}

export default function MapView({
  center,
  places,
  config,
  selectedPlaceId,
  routeLines = EMPTY_ROUTE_LINES,
  onSelectPlace,
  onAddPlace,
}: MapViewProps) {
  return (
    <div className="map-shell">
      <MapContainer
        center={[center.latitude, center.longitude]}
        zoom={13}
        scrollWheelZoom={false}
        className="map-canvas"
      >
        <TileLayer url={config.url} attribution={config.attribution} />
        <FitPlaces center={center} places={places} routeLines={routeLines} />
        {routeLines.map((route, index) => (
          <Polyline
            key={`route-${index}`}
            positions={route}
            pathOptions={{ color: "#315746", weight: 4, opacity: 0.72 }}
          />
        ))}
        <Marker position={[center.latitude, center.longitude]}>
          <Popup>{center.name ?? center.display_name}</Popup>
        </Marker>
        {places.map((place) => (
          <Marker
            key={place.place_id}
            position={[place.latitude, place.longitude]}
            eventHandlers={{
              click: () => onSelectPlace?.(place),
            }}
          >
            <Popup>
              <strong>{place.name}</strong>
              <br />
              {place.category}
              {onSelectPlace && (
                <>
                  <br />
                  <button type="button" onClick={() => onSelectPlace(place)}>
                    View place details
                  </button>
                </>
              )}
              {onAddPlace && (
                <>
                  <br />
                  <button type="button" onClick={() => onAddPlace(place)}>
                    Add to a trip
                  </button>
                </>
              )}
            </Popup>
          </Marker>
        ))}
      </MapContainer>
      <p className="map-credit">Map data and tiles © OpenStreetMap contributors.</p>
      {selectedPlaceId && (
        <span className="sr-only" aria-live="polite">
          Selected place {selectedPlaceId}
        </span>
      )}
    </div>
  );
}
