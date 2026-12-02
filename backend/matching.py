import json
import re

ALIASES = {
    "bag": "bag", "backpack": "bag", "rucksack": "bag",
    "phone": "phone", "mobile": "phone", "cellphone": "phone", "smartphone": "phone",
    "keys": "key", "glasses": "eyewear", "spectacles": "eyewear",
    "earbuds": "earphone", "earphones": "earphone",
}
COMMON = {"a", "an", "the", "in", "at", "near", "with", "my", "and", "it", "of"}


def words(value):
    return {
        ALIASES.get(word, word)
        for word in re.findall(r"[^\W_]+", value.casefold())
        if word not in COMMON
    }


def overlap(first, second):
    return len(first & second) / len(first | second) if first and second else 0


def compare(first, second):
    titles = [words(row["name"]) for row in (first, second)]
    descriptions = [words(row["description"]) for row in (first, second)]
    places = [words(row["location"]) for row in (first, second)]
    labels = [json.loads(row["labels"]) for row in (first, second)]
    ocr = [words(" ".join(json.loads(row["ocr"]))) for row in (first, second)]
    visual = set(labels[0]) & set(labels[1])
    visual_score = max((min(labels[0][label], labels[1][label]) for label in visual), default=0)
    # Mixed alphanumeric identifiers carry more weight than common printed words.
    identifiers = {
        word for word in ocr[0] & ocr[1]
        if len(word) >= 4 and re.search(r"[a-z]", word) and re.search(r"\d", word)
    }
    title = overlap(*titles)
    details = overlap(*descriptions)
    location = overlap(*places)
    printed = overlap(*ocr)
    left, right = (json.loads(row["embedding"]) for row in (first, second))
    similarity = sum(a*b for a, b in zip(left, right)) if left and len(left) == len(right) else 0
    if not (title or visual or identifiers or similarity >= 0.88):
        return None

    score = 48 * title + 17 * details + 11 * location + 14 * visual_score + 20 * printed
    if similarity >= 0.88:
        score += 50 * similarity
    if identifiers:
        score = max(score, 76 + 12 * title + 8 * location)
    if score < 45:
        return None

    reasons = []
    if similarity >= 0.88:
        reasons.append("Similar item photos (CLIP)")
    if title:
        reasons.append("Similar item names")
    if details >= 0.2:
        reasons.append("Similar descriptions")
    if location >= 0.5:
        reasons.append("Similar campus locations")
    if visual:
        reasons.append("YOLO detected " + ", ".join(sorted(visual)))
    if printed:
        reasons.append("Matching text in photos")
    return {"score": min(round(score), 100), "reasons": reasons}
