"""Presentation of an already checked six-section public security brief."""
import re
from datetime import datetime

PUBLIC_TITLES = {
    "1.1": "",
    "1.2": "Обстріли, ракетні атаки та атаки БпЛА",
    "2.1": "Незаконне поводження зі зброєю та вибухівкою / Резонансні правоохоронні операції",
    "2.2": "Повідомлення про мінування об’єктів цивільної інфраструктури",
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

def polish_body(body, key):
    body = re.sub(r"\bупрожовж\b", "упродовж", body, flags=re.I)
    return body.strip()

def render_report(text, start_label, end_label, checked_label):
    sections = internal_sections(text)
    end = datetime.strptime(end_label, "%H:%M %d.%m.%Y")
    lines = ["Станом на " + end.strftime("%d.%m.%Y %H.%M")]
    for group, heading in (
        (1, "ЗАГАЛЬНА СИТУАЦІЯ В ОБЛАСТІ (РАЙОНІ)"),
        (2, "ПОДІЇ У СФЕРІ БЕЗПЕКИ"),
        (3, "ІНШЕ"),
    ):
        lines += ["", f"{group}. {heading}"]
        for key, title in PUBLIC_TITLES.items():
            if not key.startswith(str(group) + "."):
                continue
            lines += ["", (key + ". " + title).rstrip(), polish_body(sections[key], key)]
    return "\n".join(lines).strip()
