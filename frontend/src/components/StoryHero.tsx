import { CharacterAvatar } from "./CharacterAvatar";
import { ArrowLeftIcon, ArrowRightIcon } from "./Icons";
import { PosterThumb } from "./PosterThumb";
import type { EntityNode, MediaTitle, MediaType, MediaUnit } from "../types/api";

interface StoryHeroProps {
  title: MediaTitle | null;
  units: MediaUnit[];
  currentUnit: MediaUnit | null;
  characters: EntityNode[];
  charactersLoading?: boolean;
  onSelectUnitOrder: (unitOrder: number) => void;
  onInspectCharacter?: (entityId: string) => void;
}

const FORMAT_LABELS: Record<MediaType, string> = {
  tv_show: "TV Show",
  anime: "Anime",
  movie: "Movie",
  book: "Book",
  manga: "Manga",
};

export function StoryHero({
  title,
  units,
  currentUnit,
  characters,
  charactersLoading = false,
  onSelectUnitOrder,
  onInspectCharacter,
}: StoryHeroProps) {
  const currentIndex = currentUnit
    ? units.findIndex((u) => u.unit_order === currentUnit.unit_order)
    : -1;
  const hiddenCount = currentIndex >= 0 ? Math.max(0, units.length - currentIndex - 1) : 0;

  return (
    <header className="story-hero" aria-label="Active Story Overview and Progress Boundary">
      {title?.poster_url ? (
        <div
          className="story-hero-backdrop"
          style={{ backgroundImage: `url("${title.poster_url}")` }}
          aria-hidden="true"
        />
      ) : null}
      <div className="story-hero-scrim" aria-hidden="true" />

      <div className="story-hero-inner">
        <div className="story-hero-main">
          {title ? (
            <div className="story-hero-poster-frame">
              <PosterThumb
                posterUrl={title.poster_url}
                title={title.name}
                mediaType={title.media_type}
                size="hero"
              />
            </div>
          ) : null}

          <div className="story-hero-info">
            <div className="story-hero-meta">
              {title ? <span className="pill">{FORMAT_LABELS[title.media_type]}</span> : null}
              {currentUnit ? (
                <span className="cursor-badge" data-testid="cursor-badge">
                  {currentUnit.label}
                </span>
              ) : null}
              {units.length > 0 && currentUnit ? (
                <span className="muted-note" style={{ fontSize: "0.78rem" }}>
                  {hiddenCount > 0
                    ? `${hiddenCount} future ${hiddenCount === 1 ? "unit" : "units"} locked`
                    : "Up to date"}
                </span>
              ) : null}
            </div>

            <h2 className="story-hero-title">{title?.name ?? "Select a Story"}</h2>

            {title?.description ? (
              <p className="story-hero-description">{title.description}</p>
            ) : null}

            {units.length > 0 && currentUnit ? (
              <div className="story-hero-progress">
                <div className="progress-top-line">
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn-compact"
                      aria-label="Previous unit"
                      disabled={currentIndex <= 0}
                      onClick={() => onSelectUnitOrder(units[currentIndex - 1].unit_order)}
                    >
                      <ArrowLeftIcon size={13} />
                    </button>
                    <select
                      id="progress-unit-select"
                      name="unitOrder"
                      aria-label="Jump to episode or chapter"
                      className="unit-select"
                      value={currentUnit.unit_order}
                      onChange={(e) => onSelectUnitOrder(Number(e.target.value))}
                    >
                      {units.map((unit, idx) => (
                        <option key={unit.id} value={unit.unit_order}>
                          {unit.label}
                          {unit.name ? ` · ${unit.name}` : ""}
                          {idx > currentIndex ? " (Locked)" : ""}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="btn btn-compact"
                      aria-label="Next unit"
                      disabled={currentIndex < 0 || currentIndex >= units.length - 1}
                      onClick={() => onSelectUnitOrder(units[currentIndex + 1].unit_order)}
                    >
                      <ArrowRightIcon size={13} />
                    </button>
                  </div>
                  <span className="muted-note" style={{ fontSize: "0.75rem" }}>
                    {currentUnit.name ? currentUnit.name : `Through ${currentUnit.label}`}
                  </span>
                </div>

                <input
                  id="progress-slider"
                  name="progressSlider"
                  aria-label="Progress scrubber"
                  className="slider-input"
                  type="range"
                  min={0}
                  max={units.length - 1}
                  value={Math.max(0, currentIndex)}
                  onChange={(e) => {
                    const idx = Number(e.target.value);
                    const target = units[idx];
                    if (target) onSelectUnitOrder(target.unit_order);
                  }}
                />
              </div>
            ) : null}
          </div>
        </div>

        {title && currentUnit ? (
          <section className="cast-strip" aria-label="Characters introduced so far">
            <div className="cast-strip-head">
              <span className="sidebar-heading">
                Characters introduced so far ({characters.length})
              </span>
              {charactersLoading ? (
                <span className="muted-note" style={{ fontSize: "0.72rem" }}>
                  Syncing cast...
                </span>
              ) : characters.length > 0 ? (
                <span className="muted-note" style={{ fontSize: "0.72rem" }}>
                  Up to {currentUnit.label} · click to open in graph
                </span>
              ) : null}
            </div>

            {characters.length > 0 ? (
              <div className="cast-strip-row">
                {characters.map((character) => (
                  <button
                    key={character.id}
                    type="button"
                    className="cast-chip"
                    onClick={() => onInspectCharacter?.(character.id)}
                    title={character.description || character.canonical_name}
                  >
                    <CharacterAvatar
                      imageUrl={character.image_url}
                      name={character.canonical_name}
                      size="md"
                    />
                    <span className="cast-chip-meta">
                      <span className="cast-chip-name">{character.canonical_name}</span>
                      <span className="cast-chip-unit">{character.introduced_unit_label}</span>
                    </span>
                  </button>
                ))}
              </div>
            ) : (
              <p className="muted-note" style={{ margin: 0, fontSize: "0.8rem" }}>
                {charactersLoading
                  ? "Loading characters revealed so far..."
                  : "No characters revealed up to this checkpoint yet."}
              </p>
            )}
          </section>
        ) : null}
      </div>
    </header>
  );
}
