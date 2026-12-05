def page_window(page: int, page_size: int, *, max_page_size: int = 100) -> tuple[int, int, int]:
    safe_page = max(page, 1)
    safe_size = min(max(page_size, 1), max_page_size)
    return safe_page, safe_size, (safe_page - 1) * safe_size
