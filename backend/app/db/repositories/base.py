"""Generic base repository providing common CRUD persistence primitives."""

from collections.abc import Iterable, Sequence
from typing import Any, Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

ModelT = TypeVar("ModelT")


class BaseRepository(Generic[ModelT]):
    """Reusable data access foundation for future domain repositories."""

    def __init__(self, session: Session, model: type[ModelT]) -> None:
        self._session = session
        self._model = model

    @property
    def session(self) -> Session:
        """Return the active SQLAlchemy session."""
        return self._session

    @property
    def model(self) -> type[ModelT]:
        """Return the ORM model class managed by this repository."""
        return self._model

    def get_by_id(self, entity_id: Any) -> ModelT | None:
        """Fetch a single entity by its primary key."""
        return self._session.get(self._model, entity_id)

    def list_all(self, *, offset: int = 0, limit: int = 100) -> Sequence[ModelT]:
        """Fetch a paginated list of entities."""
        stmt = select(self._model).offset(offset).limit(limit)
        return self._session.scalars(stmt).all()

    def add(self, instance: ModelT) -> ModelT:
        """Stage a new entity instance in the current session."""
        self._session.add(instance)
        return instance

    def add_all(self, instances: Iterable[ModelT]) -> list[ModelT]:
        """Stage multiple entity instances in the current session."""
        items = list(instances)
        self._session.add_all(items)
        return items

    def delete(self, instance: ModelT) -> None:
        """Mark an entity instance for deletion in the current session."""
        self._session.delete(instance)

    def flush(self) -> None:
        """Flush pending session changes without committing the transaction."""
        self._session.flush()

    def refresh(self, instance: ModelT) -> ModelT:
        """Reload an entity instance's attributes from the database."""
        self._session.refresh(instance)
        return instance
