"""Delivery-first source drafts. Validation concerns remain visible and auditable."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

KYIV = ZoneInfo('Europe/Kyiv')
HEADINGS = {
    '1.1': '',
    '1.2': 'Сповіщення про проведення військових тренувань, навчань чи вибухонебезпечних робіт',
    '2.1': 'Обстріли, ракетні атаки та атаки БпЛА',
    '2.2': 'Незаконне поводження зі зброєю та вибухівкою / Резонансні правоохоронні операції',
    '2.3': 'Виявлення вибухонебезпечних предметів (ВНП)',
    '3.1': 'Транспорт, перекриття доріг',
}


def draft_notice(report, issues, review, conflict):
    reasons = []
    if any(code.startswith('source_coverage:') for code in issues):
        reasons.append('не підтверджено повне читання всіх джерел')
    if conflict:
        reasons.append('є невирішені питання до джерельних даних')
    if issues:
        reasons.append('є зауваження автоматичних перевірок')
    if review.get('issues'):
        reasons.append('є зауваження модельної перевірки')
    if review.get('state') in {'unavailable', 'invalid_response'}:
        reasons.append('модельна перевірка не завершена')
    notice = ('⚠️ Автоматична довідка для подальшої вичитки. '
              + '; '.join(reasons) + '. Повноту та коректність тексту ще не підтверджено.')
    return report + '\n\n' + notice


def reserve_from_registry(registry):
    """Render the reserve from the already compiled source registry.

    This uses the same selected fact registry and public attack projection as
    source_core. It is a delivery-only renderer and does not reclassify posts,
    reread adjacent-window history, or silently drop a compiled section.
    """
    from report_layout import PUBLIC_TITLES, polish_body
    from brief_policy import public_utilities
    from fact_registry import public_attack_paragraphs
    from brief_editor import transport_prose

    empty = "Повідомлень за звітний період не виявлено."
    utility = public_utilities(registry)
    attack_words = re.compile(
        r"обстріл|атак\w*|удар\w*|влуч\w*|бпла|безпілотник|"
        r"загин\w*|поран\w*|постражд\w*|пошкодж\w*|пожеж\w*",
        re.I,
    )
    general = [item for item in utility if not attack_words.search(item)] or [empty]

    transport = [
        transport_prose(item) for item in registry["sections"].get("3.1", [])
        if item and item != empty
    ] or [empty]
    public = {
        "1.1": general,
        "1.2": [polish_body(item, "1.2") for item in registry["sections"].get("1.2", [])
                if item and item != empty] or [empty],
        "2.1": public_attack_paragraphs(registry) or [empty],
        "2.2": [polish_body(item, "2.2") for item in registry["sections"].get("2.2", [])
                if item and item != empty] or [empty],
        "2.3": [polish_body(item, "2.3") for item in registry["sections"].get("2.3", [])
                if item and item != empty] or [empty],
        "3.1": transport,
    }
    from datetime import datetime
    end = datetime.fromisoformat(registry["window"]["end"])
    lines = [f"Станом на {end.strftime('%d.%m.%Y %H.%M')}"]
    for key, title in PUBLIC_TITLES.items():
        lines += ["", (key + ". " + title).rstrip(),
                  "\n\n".join(public[key])]
    return "\n".join(lines).strip()

def reserve_report(posts, checked_at, reason=None):
    """Build a conservative six-section fallback without publishing raw source text.

    The fallback uses the same collected event set as the normal pipeline, but
    deterministic prose only. It is a delivery safeguard, not a certification
    that the report passed all editorial checks.
    """
    import collector as c
    from report_preparation import prepare_evidence
    from fallback_report import build_brief_sections

    end = checked_at.astimezone(KYIV).replace(hour=8, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=1)
    report_posts = c.report_window_posts(posts, checked_at)
    groups = {key: [] for key in ("1.1", "1.2", "2.1", "2.2", "2.3", "3.1")}

    for post in sorted(report_posts, key=lambda item: item.get("published_at", "")):
        try:
            if not post.get("text") or not c.is_regional(post):
                continue
            category = c.classify_post(post)
            if category and not c.is_historical_context(post, start):
                groups[category].append(post)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue

    groups = {key: prepare_evidence(items) for key, items in groups.items()}
    built = build_brief_sections(groups, end.date())
    empty = "Повідомлень за звітний період не виявлено."

    # Reserve output follows the same public rule: 1.1 contains only
    # practical service facts, never attack recaps or casualties.
    overview = built.get("1.1") or empty
    attack_terms = ("обстріл", "атак", "удар", "влуч", "бпла", "безпілотник",
                    "загин", "поран", "постражд", "пошкодж", "пожеж")
    overview_parts = [p.strip() for p in overview.splitlines() if p.strip()
                      and not any(term in p.casefold() for term in attack_terms)]
    def clean_reserve_service(text):
        # Reserve output must never expose raw alert/feed chatter, secondary
        # local-news prose, or source salutations. Keep only power/service facts.
        import re
        kept = []
        service_terms = (
            "відключ", "графік", "світл", "електро", "ДТЕК", "ЦЕК",
            "НЕК", "укренерго", "енерг", "живлен"
        )
        for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
            s = sentence.strip()
            if not s:
                continue
            s = re.sub(r"^Шановні\s+(?:споживачі|мешканці)(?:!|\.|,)?\s*",
                       "", s, flags=re.I)
            if not s:
                continue
            if re.search(r"Наразі групи|Повітряна тривога|ЗАПУСТИТИ|"
                         r"Загроза балістики|Працює ППО|до відбою|"
                         r"Відбій(?:\s|$)|Дорозвідка|Запусти радар|"
                         r"Небезпечна ділянка дороги|мешканц.*заклика",
                         s, re.I):
                continue
            if not any(term.casefold() in s.casefold() for term in service_terms):
                continue
            if s not in kept:
                kept.append(s)
        return " ".join(kept).strip()

    def clean_reserve_public(text, *, service=False):
        # The reserve is a safety net: it may never publish raw Telegram feed
        # chatter. Split both source lines and sentences so copied feed blocks
        # cannot carry alert/navigation text into output.
        import re
        kept = []
        chunks = []
        for line in (text or "").splitlines():
            line = line.strip()
            if not line:
                continue
            chunks.extend(re.split(r"(?<=[.!?])\s+", line))
        for sentence in chunks:
            s = sentence.strip()
            if not s:
                continue
            s = re.sub(r"^Шановні\s+(?:споживачі|мешканці)(?:!|\.|,)?\s*", "", s, flags=re.I)
            if not s:
                continue
            if re.search(
                r"Наразі групи|Повітряна тривога|ЗАПУСТИТИ|Загроза балістики|"
                r"Працює ППО|до відбою|Відбій(?:\s|$)|Дорозвідка|Запусти радар|"
                r"Небезпечна ділянка дороги|мешканц.*заклика|"
                r"Дніпро\s+ОВА|Дніпропетровщина\s+\d{1,2}\s+\w+\s+\d{1,2}:\d{2}",
                s, re.I):
                continue
            if service and not any(term.casefold() in s.casefold() for term in (
                "відключ", "графік", "світл", "електро", "дтек", "цек",
                "нек", "укренерго", "енерг", "живлен"
            )):
                continue
            if s not in kept:
                kept.append(s)
        return " ".join(kept).strip()

    sections = {
        "1.1": clean_reserve_service("\n".join(overview_parts)) or empty,
        "1.2": clean_reserve_public(built.get("1.2")) or empty,
        "2.1": clean_reserve_public(built.get("2.1")) or empty,
        "2.2": clean_reserve_public(built.get("2.2")) or empty,
        "2.3": clean_reserve_public(built.get("2.3")) or empty,
        "3.1": clean_reserve_public(built.get("3.1")) or empty,
    }

    lines = [
        "Доброго дня.",
        "",
        f"Звіт по Дніпропетровській області станом на 08:00 {end.strftime('%d.%m.%Y')}.",
        f"Звітний період: з 08:00 {start.strftime('%d.%m.%Y')} до 08:00 {end.strftime('%d.%m.%Y')}, за Києвом.",
        f"Фактичний час автоматичної перевірки: {checked_at.astimezone(KYIV).strftime('%H:%M %d.%m.%Y')}.",
        "",
        "1. ЗАГАЛЬНА СИТУАЦІЯ В ОБЛАСТІ (РАЙОНІ)",
        "",
        "1.1. " + sections["1.1"],
        "",
        "1.2. Сповіщення про проведення військових тренувань, навчань чи вибухонебезпечних робіт",
        sections["1.2"],
        "",
        "2. ПОДІЇ У СФЕРІ БЕЗПЕКИ",
        "",
        "2.1. Обстріли, ракетні атаки та атаки БпЛА",
        sections["2.1"],
        "",
        "2.2. Незаконне поводження зі зброєю та вибухівкою / Резонансні правоохоронні операції",
        sections["2.2"],
        "",
        "2.3. Виявлення вибухонебезпечних предметів (ВНП)",
        sections["2.3"],
        "",
        "3. ІНШЕ",
        "",
        "3.1. Транспорт, перекриття доріг",
        sections["3.1"],
    ]
    # Final reserve firewall: no alert/navigation/source-address fragments may
    # survive into the public artifact even if an upstream formatter returned
    # a mixed source block.
    import re
    report = "\n".join(lines).strip()
    report = re.sub(
        r"(?mi)^.*(?:Наразі групи|Повітряна тривога|ЗАПУСТИТИ|Загроза балістики|"
        r"Працює ППО|до відбою|Запусти радар|Небезпечна ділянка дороги|"
        r"мешканц.*заклика).*$\n?",
        "",
        report,
    )
    report = re.sub(r"(?mi)^Шановні (?:споживачі|мешканці)!?\s*", "", report)
    report = re.sub(r"\n{3,}", "\n\n", report).strip()
    for required in ("1.1.", "1.2.", "2.1.", "2.2.", "2.3.", "3.1."):
        if not re.search(rf"(?m)^{re.escape(required)}\s", report):
            raise RuntimeError("reserve_report lost required section " + required)
    # Internal validation state belongs in report_generation_status.json, not
    # in the reader-facing bulletin.
    return report
