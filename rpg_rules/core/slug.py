import re
import unicodedata


def slugify(text: str) -> str:
    text = text.replace("’", "'").replace("&", " and ").replace("–", "-").replace("—", "-")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"'", "", text.lower())
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")
