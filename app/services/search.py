from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.models import Document
from app.services.text import to_search_query

# Слабые фрагменты обычно находятся по одному общему слову и только путают модель.
MIN_RELATIVE_SCORE = 0.7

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
