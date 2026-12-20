import { useEffect, useState } from "react";
import type { MediaType } from "../types/api";

export type PosterSize = "xs" | "sm" | "md" | "lg" | "hero";

interface PosterThumbProps {
  posterUrl?: string | null;
  title: string;
  mediaType?: MediaType;
  size?: PosterSize;
  className?: string;
}

const FORMAT_TAG: Record<MediaType, string> = {
  tv_show: "TV",
  anime: "ANIME",
  movie: "FILM",
  book: "BOOK",
  manga: "MANGA",
};

export function PosterThumb({
  posterUrl,
  title,
  mediaType,
  size = "sm",
  className = "",
}: PosterThumbProps) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [posterUrl]);

  const cleanTitle = title.trim() || "Story";
  const initial = cleanTitle.charAt(0).toUpperCase();
  const hasImage = Boolean(posterUrl && posterUrl.trim()) && !failed;

  return (
    <span
      className={`poster-thumb poster-${size} ${className}`.trim()}
      aria-hidden={hasImage ? undefined : true}
    >
      {hasImage ? (
        <img
          src={posterUrl!.trim()}
          alt={`${cleanTitle} poster`}
          className="poster-img"
          loading="lazy"
          onError={() => setFailed(true)}
        />
      ) : (
        <span className="poster-fallback">
          <span className="poster-fallback-initial">{initial}</span>
          {size === "md" || size === "lg" || size === "hero" ? (
            <span className="poster-fallback-tag">
              {mediaType ? FORMAT_TAG[mediaType] : "STORY"}
            </span>
          ) : null}
        </span>
      )}
    </span>
  );
}
