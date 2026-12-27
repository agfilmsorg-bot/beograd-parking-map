import re
C2L = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџш", ["a","b","v","g","d","đ","e","ž","z","i","j","k","l","lj","m","n","nj","o","p","r","s","t","ć","u","f","h","c","č","dž","š"]))
def lat(t): return "".join(C2L.get(ch, ch) for ch in t.lower())
def loose(t):
    t = lat(t).lower()
    t = t.replace("đ", "dj").translate(str.maketrans("čćžš", "cczs"))
    t = re.sub(r"\b(ulica|bulevar|blvd)\b", lambda m: "bulevar" if m.group(1) != "ulica" else "", t)
    return re.sub(r"[^a-z0-9]", "", t)
