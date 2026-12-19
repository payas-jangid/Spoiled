import { useState } from "react";
import { ingestTitleUnit } from "../../api/client";
import { CloseIcon } from "../../components/Icons";
import type { MediaType } from "../../types/api";

interface IngestModalProps {
  open: boolean;
  defaultSlug: string;
  defaultName: string;
  defaultMediaType: MediaType;
  defaultPosterUrl?: string | null;
  onClose: () => void;
  onIngested: (slug: string, unitOrder: number) => Promise<void>;
}

export function IngestModal({
  open,
  defaultSlug,
  defaultName,
  defaultMediaType,
  defaultPosterUrl,
  onClose,
  onIngested,
}: IngestModalProps) {
  const [slug, setSlug] = useState(defaultSlug || "clockwork-paradox");
  const [titleName, setTitleName] = useState(defaultName || "The Clockwork Paradox");
  const [mediaType, setMediaType] = useState<MediaType>(defaultMediaType);
  const [posterUrl, setPosterUrl] = useState(defaultPosterUrl ?? "");
  const [season, setSeason] = useState(1);
  const [episode, setEpisode] = useState(4);
  const [chapter, setChapter] = useState(6);
  const [minutes, setMinutes] = useState(30);
  const [unitName, setUnitName] = useState("");
  const [sourceType, setSourceType] = useState("markdown");
  const [rawContent, setRawContent] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const isEpisodic = mediaType === "tv_show" || mediaType === "anime";
  const isMovie = mediaType === "movie";
  const unitOrder = isMovie ? minutes : isEpisodic ? season * 10000 + episode : chapter;
  const unitLabel = isMovie
    ? `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}:00`
    : isEpisodic
      ? `S${String(season).padStart(2, "0")}E${String(episode).padStart(2, "0")}`
      : `Ch. ${chapter}`;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!slug.trim() || !titleName.trim() || !rawContent.trim()) return;
    setSubmitting(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await ingestTitleUnit(slug.trim(), {
        title_name: titleName.trim(),
        media_type: mediaType,
        unit_order: unitOrder,
        unit_label: unitLabel,
        unit_name: unitName.trim(),
        source_type: sourceType,
        raw_content: rawContent.trim(),
        season_number: isEpisodic ? season : undefined,
        episode_number: isEpisodic ? episode : undefined,
        chapter_number: isEpisodic ? undefined : chapter,
        poster_url: posterUrl.trim() || undefined,
      });
      setStatusMsg(
        `Indexed ${res.unit_label}: ${res.embedded_chunks} embedded, ${res.skipped_duplicates} deduplicated.`
      );
      await onIngested(slug.trim(), unitOrder);
      onClose();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Ingest Story Content">
      <div className="modal-card">
        <div className="panel-header" style={{ marginBottom: 0 }}>
          <h3 className="panel-title">Add Episode or Chapter</h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close modal">
            <CloseIcon size={15} />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="form-grid">
            <label className="field-label">
              Title Slug
              <input className="input-field" value={slug} onChange={(e) => setSlug(e.target.value)} required />
            </label>
            <label className="field-label">
              Title Name
              <input className="input-field" value={titleName} onChange={(e) => setTitleName(e.target.value)} required />
            </label>
            <label className="field-label">
              Format
              <select
                className="input-field"
                value={mediaType}
                onChange={(e) => setMediaType(e.target.value as MediaType)}
              >
                <option value="tv_show">TV Show</option>
                <option value="anime">Anime</option>
                <option value="movie">Movie</option>
                <option value="book">Book</option>
                <option value="manga">Manga</option>
              </select>
            </label>
            <label className="field-label">
              Source Parser
              <select
                className="input-field"
                value={sourceType}
                onChange={(e) => setSourceType(e.target.value)}
              >
                <option value="markdown">Markdown Recap / Notes</option>
                <option value="chapter">Book / Manga Chapter</option>
                <option value="srt">SRT Subtitles</option>
              </select>
            </label>
          </div>

          {isEpisodic ? (
            <div className="form-grid">
              <label className="field-label">
                Season
                <input
                  type="number"
                  min={1}
                  className="input-field"
                  value={season}
                  onChange={(e) => setSeason(Number(e.target.value))}
                />
              </label>
              <label className="field-label">
                Episode
                <input
                  type="number"
                  min={1}
                  className="input-field"
                  value={episode}
                  onChange={(e) => setEpisode(Number(e.target.value))}
                />
              </label>
            </div>
          ) : isMovie ? (
            <label className="field-label">
              Runtime Checkpoint (minutes)
              <input
                type="number"
                min={1}
                className="input-field"
                value={minutes}
                onChange={(e) => setMinutes(Number(e.target.value))}
              />
            </label>
          ) : (
            <label className="field-label">
              Chapter Number
              <input
                type="number"
                min={1}
                className="input-field"
                value={chapter}
                onChange={(e) => setChapter(Number(e.target.value))}
              />
            </label>
          )}

          <div className="form-grid">
            <label className="field-label">
              Episode / Chapter Name (optional)
              <input
                className="input-field"
                placeholder={`e.g., ${unitLabel} title`}
                value={unitName}
                onChange={(e) => setUnitName(e.target.value)}
              />
            </label>
            <label className="field-label">
              Poster / Cover URL (optional)
              <input
                className="input-field"
                placeholder="https://... or /posters/clockwork-paradox.svg"
                value={posterUrl}
                onChange={(e) => setPosterUrl(e.target.value)}
              />
            </label>
          </div>

          <label className="field-label">
            Content ({unitLabel})
            <textarea
              className="input-field"
              rows={6}
              placeholder="Paste Markdown headings/notes or raw .srt subtitle dialogue..."
              value={rawContent}
              onChange={(e) => setRawContent(e.target.value)}
              required
            />
          </label>

          {error ? <p className="pill pill-warn">{error}</p> : null}
          {statusMsg ? <p className="pill pill-ok">{statusMsg}</p> : null}

          <div className="panel-header" style={{ marginBottom: 0 }}>
            <span className="muted-note">Cursor: {unitLabel} (order {unitOrder})</span>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Indexing..." : "Add & Index"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
