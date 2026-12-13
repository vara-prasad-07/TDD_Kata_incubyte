export function Pager({ data, onPage }) {
  const { page, page_size, total } = data;
  const last = Math.max(1, Math.ceil(total / page_size));
  if (last === 1 && page === 1) return null;
  return (
    <nav className="spread mt-4" aria-label="Pagination">
      <button
        type="button"
        className="outlineBtn"
        aria-label="Previous page"
        disabled={page === 1}
        onClick={() => onPage(Math.min(last, page - 1))}
      >
        Previous
      </button>
      <span>
        {page > last ? "Page unavailable" : `Page ${page} of ${last}`}
      </span>
      <button
        type="button"
        className="outlineBtn"
        aria-label="Next page"
        disabled={page >= last}
        onClick={() => onPage(page + 1)}
      >
        Next
      </button>
    </nav>
  );
}

export function pageNumber(params) {
  const value = Number(params.get("page"));
  return Number.isInteger(value) && value > 0 && value <= 2147483647
    ? value
    : 1;
}
