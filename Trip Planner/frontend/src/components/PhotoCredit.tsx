import { ImageOff } from "lucide-react";
import type { Photo } from "../types";

interface PhotoCreditProps {
  photo?: Photo | null;
  compact?: boolean;
}

export default function PhotoCredit({ photo, compact = false }: PhotoCreditProps) {
  if (!photo?.thumbnail_url || !photo.source_page_url) {
    return (
      <div className="photo-placeholder" aria-label="No licensed photo available">
        <ImageOff size={25} aria-hidden="true" />
        <span>Photograph unavailable</span>
      </div>
    );
  }

  return (
    <figure className={`photo-frame ${compact ? "photo-compact" : ""}`}>
      <img src={photo.thumbnail_url} alt={photo.title} loading="lazy" />
      <figcaption>
        <span>
          {photo.author ? `Photo: ${photo.author}` : "Creator not supplied"}
          {" · "}
          {photo.license && photo.license_url ? (
            <a href={photo.license_url} target="_blank" rel="noreferrer">
              {photo.license}
            </a>
          ) : (
            photo.license ?? "License not supplied"
          )}
        </span>
        <a href={photo.source_page_url} target="_blank" rel="noreferrer">
          Source and reuse terms
        </a>
        {photo.attribution && <small>{photo.attribution}</small>}
      </figcaption>
    </figure>
  );
}
