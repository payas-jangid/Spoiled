"""Unit tests for cloud PostgreSQL URL normalization (Neon/Supabase/Render)."""

from app.adapters.db.session import normalize_asyncpg_url


def test_normalize_neon_and_render_urls_for_asyncpg() -> None:
    neon_url = (
        "postgresql://user:secret@ep-cool-sky.us-east-2.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    clean, args = normalize_asyncpg_url(neon_url)
    assert clean == "postgresql+asyncpg://user:secret@ep-cool-sky.us-east-2.aws.neon.tech/neondb"
    assert args == {"ssl": "require"}

    render_url = "postgres://user:pass@dpg-123/spoiled"
    clean_r, args_r = normalize_asyncpg_url(render_url)
    assert clean_r == "postgresql+asyncpg://user:pass@dpg-123/spoiled"
    assert args_r == {}

    local_url = "postgresql+asyncpg://spoiled:pw@localhost:5433/spoiled"
    clean_l, args_l = normalize_asyncpg_url(local_url)
    assert clean_l == local_url
    assert args_l == {}
