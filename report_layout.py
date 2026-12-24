"""Presentation of an already checked six-section public security brief."""
import re
from datetime import datetime

PUBLIC_TITLES = {
    "1.1": "",
    "1.2": "Сповіщення про проведення військових тренувань, навчань чи вибухонебезпечних робіт",
    "2.1": "Обстріли, ракетні атаки та атаки БпЛА",
    "2.2": "Незаконне поводження зі зброєю та вибухівкою / Резонансні правоохоронні операції",
    "2.3": "Виявлення вибухонебезпечних предметів (ВНП)",
    "3.1": "Транспорт, перекриття доріг",
}
REQUIRED = ("1.1", "1.2", "2.1", "2.2", "2.3", "3.1")
EMPTY = "У перевірених джерелах повідомлень за звітний період не виявлено."

def words(text):
    return re.findall(r"[\w’'-]+", text.casefold())

def internal_sections(text):
    points = list(re.finditer(r"(?m)^([123]\.\d)\.\s+", text or ""))
    if [m[1] for m in points] != list(REQUIRED):
        raise ValueError("Report layout requires exactly six ordered sections")
    result = {}
    for index, point in enumerate(points):
        stop = points[index + 1].start() if index + 1 < len(points) else len(text)
        body = text[point.end():stop].strip()
        if not body:
            raise ValueError("Report layout cannot invent an empty section: " + point[1])
        result[point[1]] = body
    return result

def geographic_paragraphs(body):
    # Preserve author-written geography and wording; this layer must not infer facts.
    return body.strip()

EDITORIAL_META_PATTERNS = (
    r'цей епізод (?:не )?(?:змішується|об’єднується|дублюється|повторюється)',
    r'інформаці[яю] (?:включено|додано) до довідки',
    r'факт (?:не )?(?:вилучається|видаляється) (?:під час|при) .*дедуп',
    r'дедуплікац',
    r'потребує редакторськ(?:ої|у) (?:вичитки|перевірки)',
    r'автоматичн(?:а|е|ого) (?:формування|перевірка|версія)',
    r'не (?:змішуй|дублюй|об’єднуй) .*епізод',
    r'не змішується з .*атак',
    r'як окремий наслідок атаки',
)

def strip_editorial_meta(text):
    """Remove editorial/mechanical commentary that is never part of the report."""
    if not text:
        return text
    chunks = re.split(r'(?<=[.!?])\s+(?=[А-ЯІЇЄҐA-Z])', text.strip())
    kept = []
    for sentence in chunks:
        if any(re.search(pattern, sentence, re.I) for pattern in EDITORIAL_META_PATTERNS):
            continue
        kept.append(sentence.strip())
    return ' '.join(x for x in kept if x)

def polish_body(body, key):
    body = re.sub(r"\bупрожовж\b", "упродовж", body, flags=re.I)
    body = strip_editorial_meta(body)
    return body.strip() or EMPTY

def render_report(text, start_label, end_label, checked_label):
    sections = internal_sections(text)
    end = datetime.strptime(end_label, "%H:%M %d.%m.%Y")
    lines = ["Станом на " + end.strftime("%d.%m.%Y %H.%M")]
    # Public output is exactly the six-section contract; legacy group wrappers
    # are not part of the current bulletin and must never be rendered.
    for key, title in PUBLIC_TITLES.items():
        lines += ["", (key + ". " + title).rstrip(), polish_body(sections[key], key)]
    return "\n".join(lines).strip()
