"""Полнотекстовый поиск фрагментов правил средствами PostgreSQL (tsvector, ts_rank)."""

from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.models import Document
from app.services.text import to_search_query

# Фрагменты заметно слабее лучшего обычно попадают в выдачу из-за одного общего
# слова («Суточная потребность в пище» на вопрос про укрытие). Маленькая модель
# путается в таком шуме, поэтому они отбрасываются.
MIN_RELATIVE_SCORE = 0.7

# ts_rank учитывает веса из search_vector: совпадение в названии раздела (вес A)
# ценится в 10 раз выше, чем в тексте (вес D).
SEARCH_SQL = text(
    """
    SELECT d.id, ts_rank(d.search_vector, q.query) AS score
    FROM documents d
    JOIN sources s ON s.id = d.source_id
    CROSS JOIN to_tsquery('russian', :query) AS q(query)
    WHERE d.search_vector @@ q.query AND s.edition = :edition
    ORDER BY score DESC
    LIMIT :limit
    """
)


def search_documents(db: Session, query: str, edition: str, limit: int) -> list[Document]:
    """Возвращает наиболее релевантные фрагменты выбранной редакции."""
    tsquery = to_search_query(query)
    if not tsquery:
        return []
    rows = db.execute(SEARCH_SQL, {"query": tsquery, "edition": edition, "limit": limit}).all()
    if not rows:
        return []
    best = rows[0].score
    ids = [row.id for row in rows if row.score >= best * MIN_RELATIVE_SCORE]
    documents = db.scalars(
        select(Document).options(joinedload(Document.source)).where(Document.id.in_(ids))
    ).all()
    by_id = {document.id: document for document in documents}
    return [by_id[i] for i in ids]
