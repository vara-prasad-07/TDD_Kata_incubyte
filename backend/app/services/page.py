"""Return a limited slice and aggregate metadata from one PostgreSQL snapshot."""

from sqlalchemy import select, true
from sqlalchemy.orm import aliased


def read_page(session, model, statement, summary, order, page, page_size, eager=None):
    # Starting from the aggregate preserves totals even on an empty last page.
    stats = summary.subquery()
    selection = (
        statement.order_by(*order(model))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    item = aliased(model, selection.subquery())
    query = (
        select(stats, item)
        .select_from(stats)
        .outerjoin(item, true())
        .order_by(*order(item))
    )
    if eager:
        query = query.options(*eager(item))
    rows = session.execute(query).all()
    if not rows:
        return None
    metadata = {key: rows[0]._mapping[key] for key in stats.c.keys()}
    return [row[-1] for row in rows if row[-1] is not None], metadata
