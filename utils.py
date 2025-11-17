import re

def sanitize_text(text):
    if not text:
        return ""
    # Normalize whitespace, remove control chars, trim
    text = str(text)
    text = re.sub(r'[\r\n\t]+', ' ', text)
    text = re.sub(r'\s{2,}', ' ', text).strip()
    # Remove repeated punctuation and weird sequences
    text = re.sub(r'[;,_]{2,}', '', text)
    # Optionally remove emojis (simple)
    # text = re.sub(r'[^\x00-\x7F]+', '', text)
    return text

def is_confirm_intent(text):
    if not text:
        return False
    lower = text.lower()
    confirm_keywords = ["confirm", "confirmar", "2", "listo", "listos", "finalizar", "terminé", "terminado", "ya"]
    return any(k in lower for k in confirm_keywords)

def is_add_intent(text):
    if not text:
        return False
    lower = text.lower()
    add_keywords = ["1", "añad", "agregar", "otro", "siguiente", "mas", "más"]
    return any(k in lower for k in add_keywords)

def is_start_intent(text):
    if not text:
        return False
    lower = text.lower()
    start_keywords = ["empezar", "pedido", "iniciar", "1", "comenzar"]
    return any(k in lower for k in start_keywords)

def likely_product_lines(text):
    """
    Return list of candidate product lines from text.
    Splits by lines or commas, filters short garbage.
    """
    if not text:
        return []
    # split by newlines first
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        parts = [p.strip() for p in text.split(',') if p.strip()]
        lines = parts
    # filter out obviously bad short tokens (single words like 'hola')
    candidates = []
    for ln in lines:
        if len(ln) < 3:
            continue
        # ignore messages that are pure stop words
        if ln.lower() in ("ok", "gracias", "si", "no", "hola", "buenos"):
            continue
        candidates.append(ln)
    return candidates