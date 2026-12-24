"""Recover a rejected transport paragraph directly from its source notices.

This is formatting of selected evidence, not a replacement for factual validation.
No street, route number or event detail is hard-coded.
"""
import re

from report_rules import transport_link_problems


META_LINE = re.compile(
    r"^[.\s]*(?:деталі\b|тут\b|схеми перекриття\b|розклад руху\b|"
    r"електротранспорту на сайті\b|інформує департамент\b|"
    r"усі інші маршрути\b|зміни у русі транспорту\s*$)", re.I)


def clean_transport_notice(post):
    from groq_report import clean_source_text
    lines = []
    for original in post.get("text", "").splitlines():
        # Link nodes can leave the terminating full stop on a separate line.
        if original.strip().startswith(".") and lines and lines[-1][-1] not in ".!?:;":
            lines[-1] += "."
        line = clean_source_text(original).strip()
        if not re.search(r"[А-Яа-яІіЇїЄєҐґ]", line) or META_LINE.search(line):
            continue
        # An official notice can contain an elliptical cause-only paragraph.
        # Make it a closure statement, without connecting it to another notice.
        if (re.match(r"Через тимчасове перекриття\b", line, re.I)
            and not re.search(r"курсу\w*|змінен\w*|здійсню\w*|руха\w*|перенес\w*", line, re.I)):
            line = re.sub(r"^Через тимчасове перекриття\b", "Тимчасово перекрито", line, flags=re.I)
            line = re.sub(r"\bпроїзної частини\b", "проїзну частину", line, flags=re.I)
        if re.match(r"(?:Сьогодні у .+|Тимчасово) діють зміни у русі громадського транспорту$", line, re.I):
            line += ":"
        lines.append(line)
    text = re.sub(r"\s+([.,;:])", r"\1", " ".join(lines))
    text = re.sub(r"([.!?])\s*\1+", r"\1", text).strip(" .:;—-")
    return text + "." if text else ""


def source_transport_notices(posts):
    from transport_state import restored_routes
    ordered = sorted(posts, key=lambda p: p.get("published_at", p.get("published_local", "")))
    positions = {p.get('key'): index for index, p in enumerate(ordered) if p.get('key')}
    previous = set()
    for index, p in enumerate(ordered):
        target = p.get('reply_to')
        if target in positions and positions[target] < index and restored_routes(p.get('text', '')):
            previous.add(target)
    notices = []
    for post in ordered:
        if post.get("category_hint", "1.2") != "1.2":
            continue
        text = clean_transport_notice(post)
        if post.get('key') in previous:
            text = 'За попереднім повідомленням: ' + text
        elif post.get('reply_to') in previous and restored_routes(post.get('text', '')):
            text = 'Пізніше повідомлено про відновлення: ' + text
        if text and text not in notices:
            notices.append(text)
    return notices


def recover_transport_section(report, posts):
    if not posts or not transport_link_problems(report, posts):
        return report
    from transport_state import effective_transport_posts
    transport = [p for p in posts if p.get('category_hint', '1.2') == '1.2']
    effective = effective_transport_posts(transport)
    if effective != transport:
        from fallback_report import brief_transport
        notices = [brief_transport(effective)]
    else:
        notices = source_transport_notices(transport)
    if not notices:
        # Keep the invalid draft invalid rather than deleting its facts.
        return report
    body = " Окремо: ".join(notices)
    rebuilt, count = re.subn(r"(?ms)^3\.1\.\s+.*?\Z",
                            lambda _: "3.1. Транспорт, перекриття доріг\n" + body + "\n", report)
    if count != 1 or transport_link_problems(rebuilt, posts):
        return report
    print("Source-based transport recovery applied: section 1.2")
    return rebuilt


def recover_attack_section(report, posts, end_date_label, linked_locations=()):
    """Last local recovery after bounded model repairs have failed.

    Replace the entire faulty section from the selected source buffer, never
    patch an invented number or assign a casualty by proximity. All other
    sections stay unchanged and the complete report must still validate.
    """
    from ai_report import validate_report
    from fallback_report import build_sections
    from report_rules import source_problems
    from datetime import datetime

    if not posts or not isinstance(report, str):
        return report
    problems = source_problems(report, posts)
    eligible = (
        'casualties assigned to unsupported', 'additional casualties need',
        'unsupported casualty count', 'casualty total not explicitly supported',
        'unsupported downed drone count', 'missing confirmed downed drone count',
        'unsupported housing count', 'missing source housing count', 'unsupported attack total',
        'unsupported numeric scope',
        'missing source attack counts', 'distinct attack bulletins',
        'missing attack community', 'missing specific attack consequence',
        'unsupported casualty/event detail', 'unsupported incident',
    )
    if not problems or any(not p.startswith(eligible) for p in problems):
        return report
    attacks = sorted((p for p in posts if p.get('category_hint') == '2.1'),
                     key=lambda p: p.get('published_at', p.get('published_local', '')))
    if not attacks:
        return report
    body = build_sections({'2.1': attacks}, datetime.strptime(end_date_label, '%d.%m.%Y').date())['2.1']
    rebuilt, count = re.subn(r'(?ms)^2\.1\.\s+.*?(?=^2\.2\.)',
                            lambda _: '2.1. ' + body + '\n', report)
    if count != 1:
        return report
    try:
        validate_report(rebuilt, end_date_label, linked_locations, posts)
    except ValueError:
        return report
    print('Source-based attack recovery applied: section 2.1; full report validated; no API call')
    return rebuilt
