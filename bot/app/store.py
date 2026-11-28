"""요청 저장소 (명세 6장). 서버는 PostgreSQL + pgvector, 테스트는 메모리 구현을 쓴다."""

from dataclasses import replace
from datetime import datetime
from typing import Protocol

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Integer, String, Text, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.domain import FixRequest, Status
from app.embedding import DIMENSION, cosine


class RequestStore(Protocol):
    def create(
        self,
        requester: str,
        requester_id: str,
        channel_id: str,
        raw: str,
        response_url: str = "",
    ) -> FixRequest: ...

    def get(self, request_id: int) -> FixRequest | None: ...

    def save(self, request: FixRequest) -> None: ...

    def similar(
        self, embedding: list[float], limit: int, exclude_id: int
    ) -> list[tuple[FixRequest, float]]: ...

    def by_jira_key(self, key: str) -> list[FixRequest]: ...

    def tracked(self) -> list[FixRequest]:
        """⑦에서 Jira 상태를 확인할 요청 (이슈가 있고 아직 끝나지 않은 것)."""
        ...


class Base(DeclarativeBase):
    pass


class FixRequestRow(Base):
    __tablename__ = "fix_request"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requester: Mapped[str] = mapped_column(String(100))
    requester_id: Mapped[str] = mapped_column(String(64))
    channel_id: Mapped[str] = mapped_column(String(64))
    raw_text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text, default="")
    part: Mapped[str] = mapped_column(String(16), default="")
    assignee: Mapped[str] = mapped_column(String(100), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    risk_high: Mapped[bool] = mapped_column(Boolean, default=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSION), nullable=True)
    matched_key: Mapped[str] = mapped_column(String(32), default="")
    jira_key: Mapped[str] = mapped_column(String(32), default="", index=True)
    jira_status: Mapped[str] = mapped_column(String(32), default="")
    response_url: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


FIELDS = (
    "requester",
    "requester_id",
    "channel_id",
    "raw_text",
    "status",
    "summary",
    "part",
    "assignee",
    "description",
    "risk_high",
    "matched_key",
    "jira_key",
    "jira_status",
    "response_url",
)

# 이슈가 있는 요청 중 ⑦에서 계속 확인할 상태 (DONE 이 되면 추적을 끝낸다)
TRACKED_STATUS = (Status.CREATED, Status.MERGED)


def _to_domain(row: FixRequestRow) -> FixRequest:
    embedding = list(row.embedding) if row.embedding is not None else None
    values = {name: getattr(row, name) for name in FIELDS}
    return FixRequest(id=row.id, embedding=embedding, created_at=row.created_at, **values)


class SqlStore:
    def __init__(self, database_url: str):
        self._engine = create_engine(database_url, pool_pre_ping=True)

    def create(
        self,
        requester: str,
        requester_id: str,
        channel_id: str,
        raw: str,
        response_url: str = "",
    ) -> FixRequest:
        with Session(self._engine) as session, session.begin():
            row = FixRequestRow(
                requester=requester,
                requester_id=requester_id,
                channel_id=channel_id,
                raw_text=raw,
                status=Status.RECEIVED,
                response_url=response_url,
            )
            session.add(row)
            session.flush()
            return _to_domain(row)

    def get(self, request_id: int) -> FixRequest | None:
        with Session(self._engine) as session:
            row = session.get(FixRequestRow, request_id)
            return _to_domain(row) if row else None

    def save(self, request: FixRequest) -> None:
        with Session(self._engine) as session, session.begin():
            row = session.get(FixRequestRow, request.id)
            if row is None:
                raise KeyError(request.id)
            for name in FIELDS:
                setattr(row, name, getattr(request, name))
            row.embedding = request.embedding

    def similar(
        self, embedding: list[float], limit: int, exclude_id: int
    ) -> list[tuple[FixRequest, float]]:
        distance = FixRequestRow.embedding.cosine_distance(embedding)
        with Session(self._engine) as session:
            rows = session.execute(
                select(FixRequestRow, distance)
                .where(FixRequestRow.embedding.is_not(None), FixRequestRow.id != exclude_id)
                .order_by(distance)
                .limit(limit)
            ).all()
            return [(_to_domain(row), 1.0 - float(dist)) for row, dist in rows]

    def by_jira_key(self, key: str) -> list[FixRequest]:
        with Session(self._engine) as session:
            rows = session.scalars(select(FixRequestRow).where(FixRequestRow.jira_key == key))
            return [_to_domain(row) for row in rows]

    def tracked(self) -> list[FixRequest]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(FixRequestRow).where(
                    FixRequestRow.jira_key != "", FixRequestRow.status.in_(TRACKED_STATUS)
                )
            )
            return [_to_domain(row) for row in rows]


class MemoryStore:
    def __init__(self) -> None:
        self._rows: dict[int, FixRequest] = {}

    def create(
        self,
        requester: str,
        requester_id: str,
        channel_id: str,
        raw: str,
        response_url: str = "",
    ) -> FixRequest:
        request = FixRequest(
            len(self._rows) + 1,
            requester,
            requester_id,
            channel_id,
            raw,
            response_url=response_url,
        )
        self._rows[request.id] = request
        return replace(request)

    def get(self, request_id: int) -> FixRequest | None:
        request = self._rows.get(request_id)
        return replace(request) if request else None

    def save(self, request: FixRequest) -> None:
        self._rows[request.id] = replace(request)

    def similar(
        self, embedding: list[float], limit: int, exclude_id: int
    ) -> list[tuple[FixRequest, float]]:
        scored = [
            (replace(r), cosine(embedding, r.embedding))
            for r in self._rows.values()
            if r.embedding is not None and r.id != exclude_id
        ]
        return sorted(scored, key=lambda pair: pair[1], reverse=True)[:limit]

    def by_jira_key(self, key: str) -> list[FixRequest]:
        return [replace(r) for r in self._rows.values() if r.jira_key == key]

    def tracked(self) -> list[FixRequest]:
        return [
            replace(r) for r in self._rows.values() if r.jira_key and r.status in TRACKED_STATUS
        ]
