def highlights(page, start, end):
    """Normalized display rectangles (left, top, width, height) after page rotation."""
    boxes = []
    for word in page.words[start:end]:
        x, y, right, bottom = word[:4]
        x, right = x / page.width, right / page.width
        y, bottom = y / page.height, bottom / page.height
        for _ in range(page.rotation // 90):
            x, y, right, bottom = 1 - bottom, x, 1 - y, right
        boxes.append((x, y, right - x, bottom - y))
    return boxes
