import { useEffect, useMemo, useState } from "react";
import { fetchCharacterGraph } from "../../api/client";
import { CharacterAvatar } from "../../components/CharacterAvatar";
import type { EntityNode, MediaTitle, MediaUnit, RelationEdge, StoryGraph } from "../../types/api";

interface CharacterGraphPanelProps {
  title: MediaTitle | null;
  currentUnit: MediaUnit | null;
  graph?: StoryGraph | null;
  loading?: boolean;
  error?: string | null;
  selectedEntityId?: string | null;
  onSelectEntityId?: (entityId: string | null) => void;
}

interface PositionedNode {
  entity: EntityNode;
  x: number;
  y: number;
}

function nodeStroke(entityType: string): string {
  if (entityType === "character") return "#d4d4d8";
  if (entityType === "artifact") return "#71717a";
  return "#52525b";
}

function layoutNodes(entities: EntityNode[], width = 840, height = 520): PositionedNode[] {
  const count = entities.length;
  if (count === 0) return [];
  if (count === 1) {
    return [{ entity: entities[0], x: width / 2, y: height / 2 }];
  }

  const cx = width / 2;
  const cy = height / 2;
  const rx = Math.min(315, width * 0.375);
  const ry = Math.min(190, height * 0.365);

  return entities.map((entity, index) => {
    const angle = (2 * Math.PI * index) / count - Math.PI / 2;
    return {
      entity,
      x: cx + rx * Math.cos(angle),
      y: cy + ry * Math.sin(angle),
    };
  });
}

export function CharacterGraphPanel({
  title,
  currentUnit,
  graph: controlledGraph,
  loading: controlledLoading,
  error: controlledError,
  selectedEntityId: controlledSelectedId,
  onSelectEntityId,
}: CharacterGraphPanelProps) {
  const isControlled = controlledGraph !== undefined;
  const [localGraph, setLocalGraph] = useState<StoryGraph | null>(null);
  const [localLoading, setLocalLoading] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [localSelectedEntityId, setLocalSelectedEntityId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);

  const graph = isControlled ? controlledGraph : localGraph;
  const loading = isControlled ? Boolean(controlledLoading) : localLoading;
  const error = isControlled ? (controlledError ?? null) : localError;
  const selectedEntityId =
    controlledSelectedId !== undefined ? controlledSelectedId : localSelectedEntityId;

  function selectEntity(entityId: string | null) {
    if (onSelectEntityId) {
      onSelectEntityId(entityId);
    } else {
      setLocalSelectedEntityId(entityId);
    }
    setSelectedEdgeId(null);
  }

  useEffect(() => {
    if (isControlled) return;
    let cancelled = false;
    if (!title || !currentUnit) {
      setLocalGraph(null);
      return;
    }

    setLocalLoading(true);
    setLocalError(null);
    fetchCharacterGraph(title.slug, currentUnit.unit_order, currentUnit.label)
      .then((data) => {
        if (cancelled) return;
        setLocalGraph(data);
        setSelectedEdgeId(null);
        setLocalSelectedEntityId((prev) =>
          prev && data.entities.some((e) => e.id === prev)
            ? prev
            : data.entities.find((e) => e.entity_type === "character")?.id ??
              data.entities[0]?.id ??
              null
        );
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setLocalError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLocalLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [isControlled, title?.slug, currentUnit?.unit_order, currentUnit?.label]);

  useEffect(() => {
    setSelectedEdgeId(null);
  }, [title?.slug, currentUnit?.unit_order]);

  const positioned = useMemo(() => layoutNodes(graph?.entities ?? []), [graph?.entities]);
  const posById = useMemo(
    () => new Map(positioned.map((item) => [item.entity.id, item])),
    [positioned]
  );
  const entityById = useMemo(
    () => new Map((graph?.entities ?? []).map((e) => [e.id, e])),
    [graph?.entities]
  );
  const characters = useMemo(
    () => (graph?.entities ?? []).filter((e) => e.entity_type === "character"),
    [graph?.entities]
  );

  const selectedEntity =
    (selectedEntityId ? entityById.get(selectedEntityId) : null) ??
    characters[0] ??
    graph?.entities[0] ??
    null;
  const effectiveSelectedId = selectedEntity?.id ?? null;
  const selectedEdge: RelationEdge | null =
    selectedEdgeId && graph ? graph.relations.find((r) => r.id === selectedEdgeId) ?? null : null;

  const connectedRelations = useMemo(() => {
    if (!graph || !selectedEntity) return [];
    return graph.relations.filter(
      (r) => r.source_entity_id === selectedEntity.id || r.target_entity_id === selectedEntity.id
    );
  }, [graph, selectedEntity]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="graph-layout">
        <div className="panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="panel-header" style={{ marginBottom: 0 }}>
            <div>
              <h2 className="panel-title">Character Graph</h2>
              <p className="muted-note">
                {graph?.entities.length ?? 0} entities · {graph?.relations.length ?? 0} links up to{" "}
                <strong>{currentUnit?.label ?? "—"}</strong>
              </p>
            </div>
            <span className="pill">{loading ? "Syncing..." : currentUnit?.label ?? "—"}</span>
          </div>

          {error ? <p className="pill pill-warn">{error}</p> : null}

          <div className="graph-canvas-wrap">
            {positioned.length === 0 ? (
              <div style={{ height: 460, display: "grid", placeItems: "center", padding: 24 }}>
                <p className="muted-note">
                  {loading
                    ? "Loading character graph..."
                    : "No entities revealed up to this checkpoint yet."}
                </p>
              </div>
            ) : (
              <svg
                className="graph-svg"
                viewBox="0 0 840 520"
                role="img"
                aria-label="Character relationship graph"
              >
                <defs>
                  <marker
                    id="arrow-default"
                    viewBox="0 0 10 10"
                    refX="9"
                    refY="5"
                    markerWidth="6"
                    markerHeight="6"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="rgba(255, 255, 255, 0.3)" />
                  </marker>
                  <marker
                    id="arrow-active"
                    viewBox="0 0 10 10"
                    refX="9"
                    refY="5"
                    markerWidth="7"
                    markerHeight="7"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#fafafa" />
                  </marker>
                  {positioned.map(({ entity }) =>
                    entity.image_url ? (
                      <clipPath key={`clip-${entity.id}`} id={`node-clip-${entity.id}`}>
                        <circle r={effectiveSelectedId === entity.id ? 26 : 22} />
                      </clipPath>
                    ) : null
                  )}
                </defs>

                {graph?.relations.map((edge, idx) => {
                  const src = posById.get(edge.source_entity_id);
                  const tgt = posById.get(edge.target_entity_id);
                  if (!src || !tgt) return null;

                  const dx = tgt.x - src.x;
                  const dy = tgt.y - src.y;
                  const dist = Math.hypot(dx, dy) || 1;
                  const offset = 34;
                  const x1 = src.x + (dx / dist) * offset;
                  const y1 = src.y + (dy / dist) * offset;
                  const x2 = tgt.x - (dx / dist) * (offset + 6);
                  const y2 = tgt.y - (dy / dist) * (offset + 6);
                  // Gently pull edge pills toward the interior center so they clear outer node sublabels.
                  const rawMx = (x1 + x2) / 2;
                  const rawMy = (y1 + y2) / 2;
                  const pull = 0.2;
                  const mx = rawMx + (420 - rawMx) * pull;
                  const my = rawMy + (260 - rawMy) * pull + (idx % 2 === 0 ? -12 : 12);

                  const isHighlighted =
                    selectedEdgeId === edge.id ||
                    effectiveSelectedId === edge.source_entity_id ||
                    effectiveSelectedId === edge.target_entity_id;
                  const edgeLabelWidth = Math.max(84, edge.relation_type.length * 6.4 + 14);

                  return (
                    <g
                      key={edge.id}
                      className="graph-edge"
                      style={{ cursor: "pointer" }}
                      onClick={() => setSelectedEdgeId(edge.id)}
                    >
                      <line
                        x1={x1}
                        y1={y1}
                        x2={x2}
                        y2={y2}
                        stroke={isHighlighted ? "#e4e4e7" : "rgba(255, 255, 255, 0.16)"}
                        strokeWidth={isHighlighted ? 2 : 1.25}
                        markerEnd={isHighlighted ? "url(#arrow-active)" : "url(#arrow-default)"}
                      />
                      <rect
                        x={mx - edgeLabelWidth / 2}
                        y={my - 10}
                        width={edgeLabelWidth}
                        height={18}
                        rx={5}
                        fill="#09090b"
                        stroke={isHighlighted ? "rgba(255, 255, 255, 0.38)" : "rgba(255, 255, 255, 0.12)"}
                        strokeWidth={1}
                      />
                      <text
                        x={mx}
                        y={my + 3}
                        textAnchor="middle"
                        fontSize="10"
                        fontFamily="Geist Mono, monospace"
                        fill={isHighlighted ? "#fafafa" : "#a1a1aa"}
                      >
                        {edge.relation_type}
                      </text>
                    </g>
                  );
                })}

                {positioned.map(({ entity, x, y }) => {
                  const isSelected = effectiveSelectedId === entity.id;
                  const radius = isSelected ? 27 : 23;
                  const initials = entity.canonical_name
                    .split(/\s+/)
                    .slice(0, 2)
                    .map((part) => part[0]?.toUpperCase() ?? "")
                    .join("");
                  return (
                    <g
                      key={entity.id}
                      className="graph-node"
                      transform={`translate(${x}, ${y})`}
                      style={{ cursor: "pointer" }}
                      onClick={() => selectEntity(entity.id)}
                    >
                      <circle
                        r={radius}
                        fill={isSelected ? "#18181b" : "#0a0a0c"}
                        stroke={isSelected ? "#fafafa" : nodeStroke(entity.entity_type)}
                        strokeWidth={isSelected ? 2.2 : 1.4}
                      />
                      {entity.image_url ? (
                        <image
                          href={entity.image_url}
                          x={-radius + 1}
                          y={-radius + 1}
                          width={(radius - 1) * 2}
                          height={(radius - 1) * 2}
                          clipPath={`url(#node-clip-${entity.id})`}
                          preserveAspectRatio="xMidYMid slice"
                        />
                      ) : (
                        <text y={4} textAnchor="middle" fontSize="11" fontWeight="600" fill="#fafafa">
                          {initials}
                        </text>
                      )}
                      <text
                        y={radius + 16}
                        textAnchor="middle"
                        fontSize="11.5"
                        fontWeight="500"
                        fill="#fafafa"
                        stroke="#000000"
                        strokeWidth={4}
                        paintOrder="stroke"
                      >
                        {entity.canonical_name}
                      </text>
                      <text
                        y={radius + 31}
                        textAnchor="middle"
                        fontSize="10"
                        fontFamily="Geist Mono, monospace"
                        fill="#71717a"
                        stroke="#000000"
                        strokeWidth={3}
                        paintOrder="stroke"
                      >
                        {entity.introduced_unit_label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            )}
          </div>
        </div>

        <aside className="panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h3 className="panel-title">Inspector</h3>

          {selectedEdge ? (
            <div className="citation-card citation-card-active">
              <div className="panel-header" style={{ marginBottom: 6 }}>
                <span className="pill pill-accent">{selectedEdge.relation_type}</span>
                <span className="pill">{selectedEdge.revealed_unit_label}</span>
              </div>
              <p style={{ margin: "0 0 6px", fontWeight: 600 }}>
                {entityById.get(selectedEdge.source_entity_id)?.canonical_name ?? "?"} &rarr;{" "}
                {entityById.get(selectedEdge.target_entity_id)?.canonical_name ?? "?"}
              </p>
              <p className="muted-note" style={{ color: "var(--text-primary)" }}>
                {selectedEdge.summary}
              </p>
            </div>
          ) : null}

          {selectedEntity ? (
            <div className="citation-card">
              <div className="inspector-entity-head">
                <CharacterAvatar
                  imageUrl={selectedEntity.image_url}
                  name={selectedEntity.canonical_name}
                  size="lg"
                />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="panel-header" style={{ marginBottom: 4 }}>
                    <strong style={{ fontSize: "0.95rem" }}>{selectedEntity.canonical_name}</strong>
                    <span className="pill">{selectedEntity.entity_type}</span>
                  </div>
                  <p className="muted-note" style={{ margin: 0 }}>
                    Introduced at <strong>{selectedEntity.introduced_unit_label}</strong>
                  </p>
                </div>
              </div>
              <p
                style={{
                  margin: "10px 0 0",
                  lineHeight: 1.55,
                  fontSize: "0.84rem",
                  color: "var(--text-primary)",
                }}
              >
                {selectedEntity.description || "No description recorded up to this unit."}
              </p>
            </div>
          ) : (
            <p className="muted-note">Select any node or link to inspect details.</p>
          )}

          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div className="muted-note" style={{ fontWeight: 500 }}>
              Links ({connectedRelations.length})
            </div>
            {connectedRelations.map((edge) => {
              const sourceName = entityById.get(edge.source_entity_id)?.canonical_name ?? "?";
              const targetName = entityById.get(edge.target_entity_id)?.canonical_name ?? "?";
              return (
                <div
                  key={edge.id}
                  className={`citation-card ${selectedEdgeId === edge.id ? "citation-card-active" : ""}`}
                  onClick={() => setSelectedEdgeId(edge.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") setSelectedEdgeId(edge.id);
                  }}
                >
                  <div className="panel-header" style={{ marginBottom: 4 }}>
                    <span
                      style={{
                        fontFamily: "var(--font-mono)",
                        fontSize: "0.73rem",
                        color: "var(--text-primary)",
                      }}
                    >
                      {sourceName} &rarr; {edge.relation_type} &rarr; {targetName}
                    </span>
                    <span className="pill">{edge.revealed_unit_label}</span>
                  </div>
                  <p className="muted-note">{edge.summary}</p>
                </div>
              );
            })}
          </div>
        </aside>
      </div>

      {characters.length > 0 ? (
        <section className="panel" aria-label="Characters roster">
          <div className="panel-header" style={{ marginBottom: 14 }}>
            <div>
              <h3 className="panel-title">Characters Introduced So Far ({characters.length})</h3>
              <p className="muted-note">
                Only characters revealed up to <strong>{currentUnit?.label ?? "—"}</strong> appear
                here.
              </p>
            </div>
          </div>

          <div className="characters-grid">
            {characters.map((character) => {
              const active = effectiveSelectedId === character.id;
              return (
                <button
                  key={character.id}
                  type="button"
                  className={`character-card ${active ? "character-card-active" : ""}`}
                  onClick={() => selectEntity(character.id)}
                >
                  <CharacterAvatar
                    imageUrl={character.image_url}
                    name={character.canonical_name}
                    size="xl"
                  />
                  <div className="character-card-body">
                    <div className="panel-header" style={{ marginBottom: 6 }}>
                      <strong style={{ fontSize: "0.95rem" }}>{character.canonical_name}</strong>
                      <span className="pill">{character.introduced_unit_label}</span>
                    </div>
                    <p className="character-card-desc">
                      {character.description || "Introduced in this part of the story."}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      ) : null}
    </div>
  );
}
