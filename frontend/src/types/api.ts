export type MediaType = "tv_show" | "anime" | "movie" | "book" | "manga";

export type TriviaCategory = "production" | "easter_egg" | "callback" | "quiz";

export interface MediaTitle {
  id: string;
  slug: string;
  name: string;
  media_type: MediaType;
  description: string;
  created_at: string;
  poster_url?: string | null;
}

export interface MediaUnit {
  id: string;
  title_id: string;
  unit_order: number;
  label: string;
  name: string;
  season_number?: number | null;
  episode_number?: number | null;
  chapter_number?: number | null;
}

export interface Citation {
  chunk_id: string;
  unit_order: number;
  unit_label: string;
  excerpt: string;
  score: number;
  scene_ref?: string | null;
}

export interface AskResponse {
  title_slug: string;
  cursor_label: string;
  cursor_unit_order: number;
  answer: string;
  abstained: boolean;
  cached: boolean;
  citations: Citation[];
}

export interface EntityNode {
  id: string;
  canonical_name: string;
  entity_type: string;
  description: string;
  introduced_at_unit_order: number;
  introduced_unit_label: string;
  image_url?: string | null;
}

export interface RelationEdge {
  id: string;
  source_entity_id: string;
  target_entity_id: string;
  relation_type: string;
  summary: string;
  revealed_at_unit_order: number;
  revealed_unit_label: string;
  valid_until_unit_order?: number | null;
}

export interface StoryGraph {
  title_slug: string;
  cursor_label: string;
  cursor_unit_order: number;
  entities: EntityNode[];
  relations: RelationEdge[];
  llm_enabled?: boolean;
  llm_provider?: string;
}

export interface AddRelationPayload {
  source_name: string;
  target_name: string;
  relation_type: string;
  summary: string;
  revealed_at_unit_order: number;
  revealed_unit_label?: string;
  valid_until_unit_order?: number;
}

export interface GraphExtractResponse {
  status: string;
  title_id: string;
  unit_order: number;
  unit_label: string;
  entities_upserted: number;
  relations_upserted: number;
}

export interface PlotEnrichResponse {
  status: string;
  title_slug: string;
  source_title?: string | null;
  units_indexed: number;
  entities_upserted: number;
  relations_upserted: number;
  llm_enabled: boolean;
  message: string;
}

export interface WatchRoom {
  id: string;
  title_id: string;
  slug: string;
  name: string;
  created_at: string;
}

export interface ViewerWatchMessage {
  id: string;
  room_id: string;
  author: string;
  spoiler_unit_order: number;
  spoiler_unit_label: string;
  locked: boolean;
  body: string | null;
  revealed: boolean;
  created_at: string;
}

export type WatchSocketEvent =
  | {
      type: "history";
      cursor_unit_order: number;
      cursor_label: string;
      messages: ViewerWatchMessage[];
    }
  | {
      type: "message";
      message: ViewerWatchMessage;
    }
  | {
      type: "revealed";
      message: ViewerWatchMessage;
    };

export interface DependencyCheck {
  name: string;
  healthy: boolean;
  detail?: string | null;
}

export interface ReadinessStatus {
  status: string;
  checks: DependencyCheck[];
}

export interface IngestUnitPayload {
  title_name: string;
  media_type: MediaType;
  unit_order: number;
  unit_label: string;
  raw_content: string;
  source_type: string;
  unit_name?: string;
  title_description?: string;
  season_number?: number;
  episode_number?: number;
  chapter_number?: number;
  poster_url?: string | null;
}

export interface IngestSyncResponse {
  status: string;
  title_id: string;
  unit_id: string;
  unit_label: string;
  total_chunks: number;
  embedded_chunks: number;
  skipped_duplicates: number;
}

export interface StoryTrivia {
  id: string;
  title_id: string;
  category: TriviaCategory;
  prompt: string;
  fact: string;
  revealed_at_unit_order: number;
  revealed_unit_label: string;
  scene_ref?: string | null;
  author: string;
  created_at: string;
}

export interface TriviaFeed {
  title_slug: string;
  cursor_label: string;
  cursor_unit_order: number;
  items: StoryTrivia[];
  locked_count: number;
}

export interface CreateTriviaPayload {
  category: TriviaCategory;
  prompt: string;
  fact: string;
  revealed_at_unit_order: number;
  revealed_unit_label?: string;
  scene_ref?: string;
  author?: string;
}

export interface SimilarTitleRecommendation {
  slug: string;
  name: string;
  media_type: MediaType;
  description: string;
  genres: string[];
  mood_tags: string[];
  match_reason: string;
  similarity_score: number;
  source: string;
  in_library: boolean;
  external_id?: string | null;
  poster_url?: string | null;
}

export interface SimilarTitlesResponse {
  title_slug: string;
  recommendations: SimilarTitleRecommendation[];
}

export interface CatalogSearchResult {
  external_id: string;
  slug: string;
  name: string;
  media_type: MediaType;
  description: string;
  genres: string[];
  release_year?: string | null;
  poster_url?: string | null;
  source: string;
}

export interface CatalogImportPayload {
  external_id: string;
  slug: string;
  name: string;
  media_type: MediaType;
  description: string;
  genres: string[];
  poster_url?: string | null;
}

export interface CatalogImportResponse {
  title_slug: string;
  title_name: string;
  media_type: MediaType;
  poster_url?: string | null;
  units_imported: number;
  characters_imported: number;
  first_unit_order: number;
  first_unit_label: string;
  source: string;
}
