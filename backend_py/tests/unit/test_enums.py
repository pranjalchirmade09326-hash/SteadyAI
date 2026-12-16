from __future__ import annotations

from app.models.enums import ALL_POSTGRES_ENUMS, UserRole, pg_enum


def test_all_24_prisma_enums_present() -> None:
    assert len(ALL_POSTGRES_ENUMS) == 24
    names = [name for name, _ in ALL_POSTGRES_ENUMS]
    assert len(set(names)) == 24
    for name, cls in ALL_POSTGRES_ENUMS:
        col_type = pg_enum(cls, name)
        assert col_type.native_enum is True
        assert col_type.create_type is False
        assert col_type.name == name
        assert list(col_type.enums) == [m.value for m in cls]

    assert [r.value for r in UserRole] == ["MEMBER", "COACH", "ADMIN"]
