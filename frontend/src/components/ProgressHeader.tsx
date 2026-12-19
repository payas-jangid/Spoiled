import type { MediaTitle, MediaUnit } from "../types/api";
import { ArrowLeftIcon, ArrowRightIcon } from "./Icons";
import { PosterThumb } from "./PosterThumb";

interface ProgressHeaderProps {
  title: MediaTitle | null;
  units: MediaUnit[];
  currentUnit: MediaUnit | null;
  onSelectUnitOrder: (unitOrder: number) => void;
}

export function ProgressHeader({
  title,
  units,
  currentUnit,
  onSelectUnitOrder,
}: ProgressHeaderProps) {
  const currentIndex = currentUnit
    ? units.findIndex((u) => u.unit_order === currentUnit.unit_order)
    : -1;
  const hiddenCount = currentIndex >= 0 ? Math.max(0, units.length - currentIndex - 1) : 0;

  return (
    <header className="progress-header" aria-label="Active Story Progress Boundary">
      <div className="progress-title-wrap">
        {title ? (
          <PosterThumb
            posterUrl={title.poster_url}
            title={title.name}
            mediaType={title.media_type}
            size="md"
          />
        ) : null}
        <div className="progress-title-meta">
          <h2 className="progress-story-name">{title?.name ?? "Select a Story"}</h2>
          {title?.description ? <span className="progress-story-sub">{title.description}</span> : null}
        </div>
      </div>

      {units.length > 0 && currentUnit ? (
        <div className="progress-controls">
          <div className="progress-top-line">
            <div className="progress-badge-row">
              <span className="cursor-badge" data-testid="cursor-badge">
                {currentUnit.label}
              </span>
              <span className="muted-note" style={{ fontSize: "0.76rem" }}>
                {hiddenCount > 0
                  ? `${hiddenCount} future ${hiddenCount === 1 ? "unit" : "units"} locked`
                  : "Up to date"}
              </span>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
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
    </header>
  );
}
