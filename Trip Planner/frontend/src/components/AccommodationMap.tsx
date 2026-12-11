import { useEffect, useMemo } from "react";
import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";
import type { LatLngBoundsExpression } from "leaflet";
import PhotoCredit from "./PhotoCredit";
import type {
  AccommodationProperty,
  DestinationLocation,
  MapConfig,
  Photo,
} from "../types";

interface AccommodationMapProps {
  center: DestinationLocation;
  properties: AccommodationProperty[];
  config: MapConfig;
  illustrativePhoto?: Photo;
  onSelectProperty: (property: AccommodationProperty) => void;
}

function FitProperties({
  center,
  properties,
}: Pick<AccommodationMapProps, "center" | "properties">) {
  const map = useMap();
  const bounds = useMemo<LatLngBoundsExpression>(
    () => [
      [center.latitude, center.longitude] as [number, number],
      ...properties.map(
        (property): [number, number] => [property.latitude, property.longitude],
      ),
    ],
    [center, properties],
  );
  useEffect(() => {
    if (properties.length) {
      map.fitBounds(bounds, { padding: [28, 28], maxZoom: 14 });
    }
  }, [bounds, map, properties.length]);
  return null;
}

export default function AccommodationMap({
  center,
  properties,
  config,
  illustrativePhoto,
  onSelectProperty,
}: AccommodationMapProps) {
  return (
    <div className="map-shell accommodation-map-shell">
      <MapContainer
        key={`${center.latitude}-${center.longitude}`}
        center={[center.latitude, center.longitude]}
        zoom={12}
        scrollWheelZoom={false}
        className="map-canvas accommodation-map-canvas"
      >
        <TileLayer url={config.url} attribution={config.attribution} />
        <FitProperties center={center} properties={properties} />
        <Marker position={[center.latitude, center.longitude]}>
          <Popup>{center.name ?? center.display_name}</Popup>
        </Marker>
        {properties.map((property) => {
          const photo = property.photo ?? illustrativePhoto;
          const photoLabel =
            property.photo_status === "property_specific" && property.photo
              ? "Property photo"
              : "Illustrative destination photo";
          return (
            <Marker
              key={property.property_id}
              position={[property.latitude, property.longitude]}
              eventHandlers={{
                click: () => onSelectProperty(property),
              }}
            >
              <Popup>
                <div className="accommodation-map-popup">
                  <strong>{property.name}</strong>
                  <span>{property.property_type.replace(/_/g, " ")}</span>
                  {(property.address || property.locality) && (
                    <span>{property.address ?? property.locality}</span>
                  )}
                  {photo && (
                    <>
                      <small>{photoLabel}</small>
                      <PhotoCredit photo={photo} compact />
                    </>
                  )}
                  {property.website && (
                    <a href={property.website} target="_blank" rel="noreferrer">
                      Property website
                    </a>
                  )}
                  <a href={property.source_url} target="_blank" rel="noreferrer">
                    OpenStreetMap record
                  </a>
                  <button
                    type="button"
                    onClick={() => onSelectProperty(property)}
                  >
                    View property details
                  </button>
                </div>
              </Popup>
            </Marker>
          );
        })}
      </MapContainer>
      <p className="map-credit">
        Accommodation locations from OpenStreetMap. Map tiles © OpenStreetMap
        contributors.
      </p>
    </div>
  );
}
