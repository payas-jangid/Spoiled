import { useEffect, useState } from "react";
import { discoverCatalogTitles, fetchSimilarTitles, ingestTitleUnit } from "../../api/client";
import { PlusIcon, SendIcon } from "../../components/Icons";
import { PosterThumb } from "../../components/PosterThumb";
import type {
  CatalogSearchResult,
  MediaTitle,
  SimilarTitleRecommendation,
} from "../../types/api";

interface SimilarTitlesPanelProps {
  title: MediaTitle | null;
  onSelectTitle: (slug: string) => void;
  onImportedTitle: (slug: string, unitOrder: number) => Promise<void>;
}

export function SimilarTitlesPanel({
  title,
  onSelectTitle,
  onImportedTitle,
}: SimilarTitlesPanelProps) {
  const [recommendations, setRecommendations] = useState<SimilarTitleRecommendation[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<CatalogSearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [searching, setSearching] = useState(false);
  const [importingSlug, setImportingSlug] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!title) {
      setRecommendations([]);
      return;
    }

    setLoading(true);
    setError(null);
    fetchSimilarTitles(title.slug, 6)
      .then((res) => {
        if (!cancelled) setRecommendations(res.recommendations);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [title?.slug]);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    setSearching(true);
    setError(null);
    try {
      const items = await discoverCatalogTitles(searchQuery, undefined, 6);
      setSearchResults(items);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSearching(false);
    }
  }

  async function handleImportCandidate(candidate: CatalogSearchResult) {
    setImportingSlug(candidate.slug);
    setError(null);
    const isMovie = candidate.media_type === "movie";
    const isEpisodic = candidate.media_type === "tv_show" || candidate.media_type === "anime";
    const unitOrder = isMovie ? 15 : isEpisodic ? 10001 : 1;
    const unitLabel = isMovie ? "00:15:00" : isEpisodic ? "S01E01" : "Ch. 1";

    try {
      await ingestTitleUnit(candidate.slug, {
        title_name: candidate.name,
        media_type: candidate.media_type,
        title_description: candidate.description,
        unit_order: unitOrder,
        unit_label: unitLabel,
        unit_name: isMovie ? "Opening Act" : "Premiere",
        source_type: "markdown",
        raw_content: `# ${candidate.name}\n${candidate.description || "Premiere premise indexed in Spoiled."}`,
        season_number: isEpisodic ? 1 : undefined,
        episode_number: isEpisodic ? 1 : undefined,
        chapter_number: isMovie || isEpisodic ? undefined : 1,
        poster_url: candidate.poster_url || undefined,
      });
      await onImportedTitle(candidate.slug, unitOrder);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setImportingSlug(null);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Similar to {title?.name ?? "This Story"}</h2>
            <p className="muted-note">
              Matched via spoiler-free pgvector theme similarity and curated recommendations
            </p>
          </div>
          <span className="pill">{loading ? "Matching..." : `${recommendations.length} picks`}</span>
        </div>

        {error ? <p className="pill pill-warn">{error}</p> : null}

        {recommendations.length === 0 ? (
          <p className="muted-note">No similar titles loaded yet.</p>
        ) : (
          <div className="cards-grid">
            {recommendations.map((rec) => (
              <article key={rec.slug} className="msg-card poster-card" data-testid="similar-card">
                <PosterThumb
                  posterUrl={rec.poster_url}
                  title={rec.name}
                  mediaType={rec.media_type}
                  size="lg"
                />
                <div className="poster-card-body">
                  <div className="panel-header" style={{ marginBottom: 8 }}>
                    <strong style={{ fontSize: "0.95rem" }}>{rec.name}</strong>
                    <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <span className="pill">{rec.media_type.replace("_", " ")}</span>
                      <span className="pill pill-accent">
                        {Math.round(rec.similarity_score * 100)}% match
                      </span>
                    </div>
                  </div>

                  <p style={{ margin: "0 0 8px", fontSize: "0.84rem", color: "var(--text-primary)", lineHeight: 1.5 }}>
                    {rec.description}
                  </p>

                  <p className="muted-note" style={{ marginBottom: 10 }}>
                    {rec.match_reason}
                  </p>

                  <div className="panel-header" style={{ marginBottom: 0 }}>
                    <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                      {rec.genres.slice(0, 3).map((g) => (
                        <span key={g} className="pill">
                          {g}
                        </span>
                      ))}
                    </div>
                    {rec.in_library ? (
                      <button
                        type="button"
                        className="btn btn-compact"
                        onClick={() => onSelectTitle(rec.slug)}
                      >
                        Open in Library
                      </button>
                    ) : null}
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>

      <div className="panel">
        <div className="panel-header">
          <div>
            <h3 className="panel-title">Discover &amp; Import Movies or Series</h3>
            <p className="muted-note">
              Search the catalog (curated offline or live TMDB when configured) to add new titles
            </p>
          </div>
        </div>

        <form className="ask-form" onSubmit={(e) => void handleSearch(e)}>
          <input
            id="discover-catalog-input"
            aria-label="Search movies or series to import"
            className="input-field"
            placeholder="Search e.g. Dark, Coherence, Primer, Knives Out..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          <button type="submit" className="btn btn-primary" disabled={searching}>
            {searching ? "..." : "Search"}
            <SendIcon size={13} />
          </button>
        </form>

        {searchResults.length > 0 ? (
          <div className="cards-grid" style={{ marginTop: 14 }}>
            {searchResults.map((item) => (
              <div key={item.external_id} className="msg-card poster-card">
                <PosterThumb
                  posterUrl={item.poster_url}
                  title={item.name}
                  mediaType={item.media_type}
                  size="md"
                />
                <div className="poster-card-body">
                  <div className="panel-header" style={{ marginBottom: 6 }}>
                    <strong style={{ fontSize: "0.92rem" }}>
                      {item.name}
                      {item.release_year ? ` (${item.release_year})` : ""}
                    </strong>
                    <span className="pill">{item.media_type.replace("_", " ")}</span>
                  </div>
                  <p className="muted-note" style={{ marginBottom: 10 }}>
                    {item.description}
                  </p>
                  <button
                    type="button"
                    className="btn btn-compact"
                    disabled={importingSlug === item.slug}
                    onClick={() => void handleImportCandidate(item)}
                  >
                    <PlusIcon size={12} />
                    {importingSlug === item.slug ? "Importing..." : "Add to Library"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}
