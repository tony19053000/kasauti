CLOSE_UP_SHEET = (768, 384)  # a small close-up is put in the middle of a plain sheet of this size
MOST_ENLARGED = 2


def close_up(image, box: Box):
    width, height = image.size
    left, top, right, bottom = (round(v * GRID) / GRID for v in box)
    x, y = min(int(left * width), width - 1), min(int(top * height), height - 1)
    crop = image.crop((x, y, max(math.ceil(right * width), x + 1), max(math.ceil(bottom * height), y + 1))).convert("RGB")
    scale = max(1, min(MOST_ENLARGED, CLOSE_UP_SHEET[0] / crop.width, CLOSE_UP_SHEET[1] / crop.height))
    if scale > 1:
        crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS)
    w, h = crop.size
    border = [crop.getpixel((x, y)) for x in range(w) for y in (0, h - 1)] + [crop.getpixel((x, y)) for y in range(h) for x in (0, w - 1)]
    paper = tuple(sorted(p[i] for p in border)[len(border) // 2] for i in range(3))
    sheet = Image.new("RGB", (max(CLOSE_UP_SHEET[0], w), max(CLOSE_UP_SHEET[1], h)), paper)
    sheet.paste(crop, ((sheet.width - w) // 2, (sheet.height - h) // 2))
    return sheet
