"""PostgreSQL implementation of GraphRepository with progress-gated visibility."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.db.models import EntityRelationORM, StoryEntityORM
from app.domain.errors import InvalidProgressError
from app.domain.models import EntityRelation, StoryEntity, normalize_entity_name


def _to_domain_entity(row: StoryEntityORM) -> StoryEntity:
    return StoryEntity(
        id=row.id,
        title_id=row.title_id,
        canonical_name=row.canonical_name,
        entity_type=row.entity_type,
        description=row.description,
        introduced_at_unit_order=row.introduced_at_unit_order,
        introduced_unit_label=row.introduced_unit_label,
        image_url=row.image_url,
    )


def _to_domain_relation(row: EntityRelationORM) -> EntityRelation:
    return EntityRelation(
        id=row.id,
        title_id=row.title_id,
        source_entity_id=row.source_entity_id,
        target_entity_id=row.target_entity_id,
        relation_type=row.relation_type,
        summary=row.summary,
        revealed_at_unit_order=row.revealed_at_unit_order,
        revealed_unit_label=row.revealed_unit_label,
        valid_until_unit_order=row.valid_until_unit_order,
    )


class PostgresGraphRepository:
    """PostgreSQL adapter implementing GraphRepository."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def upsert_entities(self, entities: Sequence[StoryEntity]) -> list[StoryEntity]:
        if not entities:
            return []

        deduped: dict[tuple[UUID, str], StoryEntity] = {}
        for entity in entities:
            key = (entity.title_id, normalize_entity_name(entity.canonical_name))
            existing = deduped.get(key)
            if (
                existing is None
                or entity.introduced_at_unit_order < existing.introduced_at_unit_order
            ):
                deduped[key] = entity

        values = [
            {
                "id": entity.id,
                "title_id": entity.title_id,
                "canonical_name": entity.canonical_name.strip(),
                "normalized_name": normalize_entity_name(entity.canonical_name),
                "entity_type": entity.entity_type,
                "description": entity.description,
                "image_url": entity.image_url,
                "introduced_at_unit_order": entity.introduced_at_unit_order,
                "introduced_unit_label": entity.introduced_unit_label,
            }
            for entity in deduped.values()
        ]
        stmt = pg_insert(StoryEntityORM).values(values)
        existing_is_cast = or_(
            StoryEntityORM.introduced_unit_label == "Cast",
            StoryEntityORM.description.like("Portrayed by %"),
        )
        incoming_is_real_intro = stmt.excluded.introduced_unit_label != "Cast"
        existing_is_placeholder = StoryEntityORM.introduced_unit_label == "Cast"
        earlier_incoming = (
            stmt.excluded.introduced_at_unit_order < StoryEntityORM.introduced_at_unit_order
        )
        replace_intro = or_(
            earlier_incoming,
            (existing_is_placeholder & incoming_is_real_intro),
            (
                existing_is_cast
                & incoming_is_real_intro
                & (stmt.excluded.description != "")
                & (~stmt.excluded.description.like("Portrayed by %"))
            ),
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_story_entities_title_name",
            set_={
                "introduced_at_unit_order": case(
                    (
                        replace_intro,
                        stmt.excluded.introduced_at_unit_order,
                    ),
                    else_=func.least(
                        StoryEntityORM.introduced_at_unit_order,
                        stmt.excluded.introduced_at_unit_order,
                    ),
                ),
                "introduced_unit_label": case(
                    (replace_intro, stmt.excluded.introduced_unit_label),
                    else_=StoryEntityORM.introduced_unit_label,
                ),
                "description": case(
                    (StoryEntityORM.description == "", stmt.excluded.description),
                    (
                        existing_is_cast
                        & (stmt.excluded.description != "")
                        & (~stmt.excluded.description.like("Portrayed by %")),
                        stmt.excluded.description,
                    ),
                    else_=StoryEntityORM.description,
                ),
                "image_url": func.coalesce(
                    stmt.excluded.image_url,
                    StoryEntityORM.image_url,
                ),
            },
        ).returning(StoryEntityORM)

        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
            await session.commit()
            return [_to_domain_entity(row) for row in rows]

    async def upsert_relations(self, relations: Sequence[EntityRelation]) -> int:
        if not relations:
            return 0

        deduped: dict[tuple[UUID, UUID, UUID, str, int], EntityRelation] = {}
        for rel in relations:
            key = (
                rel.title_id,
                rel.source_entity_id,
                rel.target_entity_id,
                rel.relation_type,
                rel.revealed_at_unit_order,
            )
            deduped[key] = rel

        values = [
            {
                "id": rel.id,
                "title_id": rel.title_id,
                "source_entity_id": rel.source_entity_id,
                "target_entity_id": rel.target_entity_id,
                "relation_type": rel.relation_type,
                "summary": rel.summary,
                "revealed_at_unit_order": rel.revealed_at_unit_order,
                "revealed_unit_label": rel.revealed_unit_label,
                "valid_until_unit_order": rel.valid_until_unit_order,
            }
            for rel in deduped.values()
        ]
        stmt = pg_insert(EntityRelationORM).values(values)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_entity_relations_fact",
            set_={
                "summary": stmt.excluded.summary,
                "revealed_unit_label": stmt.excluded.revealed_unit_label,
                "valid_until_unit_order": stmt.excluded.valid_until_unit_order,
            },
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            await session.commit()
            return int(result.rowcount or 0)

    async def get_visible_graph(
        self,
        title_id: UUID,
        max_unit_order: int,
    ) -> tuple[list[StoryEntity], list[EntityRelation]]:
        if max_unit_order < 1:
            raise InvalidProgressError("max_unit_order must be >= 1")

        entities_stmt = (
            select(StoryEntityORM)
            .where(
                StoryEntityORM.title_id == title_id,
                StoryEntityORM.introduced_at_unit_order <= max_unit_order,
            )
            .order_by(
                StoryEntityORM.introduced_at_unit_order.asc(),
                StoryEntityORM.canonical_name.asc(),
            )
        )
        async with self._session_factory() as session:
            entity_rows = (await session.execute(entities_stmt)).scalars().all()
            visible_ids = [row.id for row in entity_rows]
            if not visible_ids:
                return [], []

            relations_stmt = (
                select(EntityRelationORM)
                .where(
                    EntityRelationORM.title_id == title_id,
                    EntityRelationORM.revealed_at_unit_order <= max_unit_order,
                    or_(
                        EntityRelationORM.valid_until_unit_order.is_(None),
                        EntityRelationORM.valid_until_unit_order > max_unit_order,
                    ),
                    EntityRelationORM.source_entity_id.in_(visible_ids),
                    EntityRelationORM.target_entity_id.in_(visible_ids),
                )
                .order_by(
                    EntityRelationORM.revealed_at_unit_order.asc(),
                    EntityRelationORM.relation_type.asc(),
                )
            )
            relation_rows = (await session.execute(relations_stmt)).scalars().all()

        return (
            [_to_domain_entity(row) for row in entity_rows],
            [_to_domain_relation(row) for row in relation_rows],
        )
