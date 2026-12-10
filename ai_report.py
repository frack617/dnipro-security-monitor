    points = re.findall(r"(?m)^([123]\.[1-4])\.?[ \t]+", text or "")
    expected = [point.rstrip(".") for point in REQUIRED_SECTIONS]
    if points == expected:
        text = re.sub(r"(?m)^([123]\.[1-4])[ \t]+", r"\1. ", text)
    body_match = re.search(r"(?m)^1\.\s+ЗАГАЛЬНА СИТУАЦІЯ У МІСТІ/РАЙОНАХ[ \t]*$", text or "")
    if not body_match:
        return text
    body = text[body_match.start():].lstrip()
    body = re.sub(r"(?m)^1\.[ \t]*$", "1. ЗАГАЛЬНА СИТУАЦІЯ У МІСТІ/РАЙОНАХ", body)
    body = re.sub(r"(?m)^2\.[ \t]*$", "2. ІНШІ ПОДІЇ У СФЕРІ БЕЗПЕКИ", body)
    body = re.sub(r"(?m)^3\.[ \t]*$", "3. ІНШЕ", body)
    return (
        "Доброго дня.\n\n"
        f"Звіт по Дніпропетровській області станом на {end_label}.\n"
        f"Звітний період: з {start_label} до {end_label}, за Києвом.\n"
        f"Фактичний час автоматичної перевірки: {checked_label}.\n\n"
        + body
    )


def validate_report(text, end_date_label, linked_locations=(), posts=None):
    problems = []
    from detail_policy import clean_detail_prose
    stripped = clean_detail_prose(text or "").strip()
    if not stripped.startswith("Доброго дня."):
        problems.append("wrong opening")
    for section in REQUIRED_SECTIONS:
        count = len(re.findall(rf"(?m)^{re.escape(section)}\s", stripped))
        if count != 1:
            problems.append(f"{'duplicate' if count > 1 else 'missing'} section {section}")
    # Do not interpret the first of duplicated sections as the only factual body.
    if any(" section " in problem for problem in problems):
        raise ValueError("; ".join(problems))
    for line in stripped.splitlines():
        if re.match(r"^\d+\.\d+\.\s", line):
            caption = re.sub(r"^\d+\.\d+\.\s+", "", line)
            first_ukrainian = re.search(r"[А-Яа-яІіЇїЄєҐґ]", caption)
            prefix = caption[:first_ukrainian.start()] if first_ukrainian else caption
            if len(re.findall(r"\b[a-z]{3,}\b", prefix)) >= 3:
                problems.append("non-Ukrainian section caption")
    for heading, first_point in (("1. ЗАГАЛЬНА СИТУАЦІЯ У МІСТІ/РАЙОНАХ", "1.1."), ("2. ІНШІ ПОДІЇ У СФЕРІ БЕЗПЕКИ", "2.1."), ("3. ІНШЕ", "3.1.")):
        if len(re.findall(rf"(?m)^{re.escape(heading)}[ \t]*$", stripped)) != 1:
            problems.append("missing or duplicate main heading: " + heading)
        elif (re.search(rf"(?m)^{re.escape(heading)}[ \t]*$", stripped).start()
              > re.search(rf"(?m)^{re.escape(first_point)}\s", stripped).start()):
            problems.append("main heading out of order: " + heading)
        gap = re.search(rf"(?ms)^{re.escape(heading)}\s*\n(.*?)(?=^{re.escape(first_point)}\s)", stripped)
        if gap and gap.group(1).strip():
            problems.append("extra text outside numbered sections")
    if re.search(r"https?://|t\.me/|@[A-Za-z0-9_]", stripped, re.IGNORECASE):
        problems.append("source reference")
    if end_date_label not in stripped:
        problems.append("report date")
    if ", за Києвом." not in stripped:
        problems.append("timezone missing")
    if "Фактичний час автоматичної перевірки:" not in stripped:
        problems.append("checked time missing")
    word_count = len(re.findall(r"\b[\w’'-]+\b", stripped, re.UNICODE))
    if word_count < 90 or word_count > 520:
        problems.append(f"word count {word_count}")
    section_11 = re.search(r"(?ms)^1\.1\.\s+(.*?)(?=^1\.2\.)", stripped)
    if section_11 and len(re.findall(r"\b[\w’'-]+\b", section_11.group(1))) > 130:
        problems.append("section 1.1 too long")
    section_31 = re.search(r"(?ms)^3\.1\.\s+(.*?)(?=\Z)", stripped)
    weather_pattern = r"туман|ожелед|видиміст|гроз|погодн\w*\s+умов|погіршення\s+погод|сильн\w*\s+(?:дощ|сніг|вітер)"
    if (
        section_11
        and section_31
        and re.search(weather_pattern, section_11.group(1), re.IGNORECASE)
        and re.search(weather_pattern, section_31.group(1), re.IGNORECASE)
    ):
        problems.append("weather duplicated in sections 1.1 and 3.1")
    section_23 = re.search(r"(?ms)^2\.3\.\s+(.*?)(?=^3\.1\.)", stripped)
    if section_23:
        section_23_text = section_23.group(1)
        no_reports = "у перевірених джерелах повідомлень за звітний період не виявлено"
        if no_reports not in section_23_text.lower() and re.search(
            r"(виявлен|знайден|бойов\w*\s+частин|нерозірван|вибухонебезпечн\w*\s+предмет)",
            section_23_text,
            re.IGNORECASE,
        ):
            problems.append("UXO duplicated in section 1.3")
    section_22 = re.search(r"(?ms)^2\.1\.\s+(.*?)(?=^2\.2\.)", stripped)
    if section_22 and re.search(r"вбивств|наркот|декларуван", section_22.group(1), re.IGNORECASE):
        problems.append("unrelated crime in section 2.2")
    section_21 = re.search(r"(?ms)^1\.2\.\s+(.*?)(?=^2\.1\.)", stripped)
    if section_21:
        from datetime import timedelta
        end_date = datetime.strptime(end_date_label, "%d.%m.%Y")
        allowed_days = {(d.day, d.month) for d in (end_date, end_date-timedelta(days=1))}
        for match in re.finditer(r"\b(\d{1,2})\s+(" + "|".join(UA_MONTH_NAMES) + r")\b", section_21.group(1), re.I):
            if (int(match.group(1)), UA_MONTH_NAMES.index(match.group(2).lower())+1) not in allowed_days:
                problems.append("incident date outside report window: " + match.group(0))
        sentences = re.split(r"(?<=[.!?])\s+", section_21.group(1))
        for location in linked_locations:
            location_pattern = CASUALTY_LOCATION_PATTERNS.get(location, re.escape(location))
            casualty_merged = any(
                re.search(location_pattern, sentence, re.IGNORECASE)
                and re.search(r"загин\w*", sentence, re.IGNORECASE)
                and re.search(
                    r"поран\w*|постраждал\w*|потерпіл\w*", sentence, re.IGNORECASE
                )
                for sentence in sentences
            )
            if not casualty_merged:
                problems.append(f"linked casualties not consolidated for {location}")
    if re.search(
        r"\b(?:у|в)\s+Дніпрі\b[^.!?]{0,120}\bпередміст",
        stripped,
        re.IGNORECASE,
    ):
        problems.append("city and suburb conflated")
    if re.search(
        r"\b(?:також\s+)?бул[ио]\s+атакован[іо]\s+об['’]єкт[иів]*\s*\.",
        stripped,
        re.IGNORECASE,
    ):
        problems.append("vague attack placeholder")
    end_date_words = _date_words(end_date_label)
    if end_date_words and re.search(
        rf"\bзагалом\s+{re.escape(end_date_words)}\b", stripped, re.IGNORECASE
    ):
        problems.append("morning summary presented as full calendar day")
    if section_31 and end_date_words:
        morning_forecast = rf"(?:вночі|уночі|зранку|вранці)[^.]*{re.escape(end_date_words)}[^.]*\b(?:прогнозується|очікується|буде)\b"
        if re.search(morning_forecast, section_31.group(1), re.IGNORECASE):
            problems.append("completed morning forecast uses future tense")
        from datetime import timedelta
        previous = datetime.strptime(end_date_label, "%d.%m.%Y") - timedelta(days=1)
        previous_words = f"{previous.day} {UA_MONTH_NAMES[previous.month-1]}"
        for sentence in re.split(r"(?<=[.!?])\s+", section_31.group(1)):
            normalized = re.sub(r"\s+", " ", sentence.lower())
            previous_at = normalized.find(previous_words)
            if previous_at >= 0:
                normalized = normalized[previous_at:]
                current_at = normalized.find(end_date_words, len(previous_words))
                if current_at >= 0:
                    normalized = normalized[:current_at]
            if (previous_at >= 0
                and re.search(r"гпв|відключен\w*|електропостачан\w*|черг\w*", normalized)
                and re.search(r"\b(?:діє|діють|застосовуються|застосовуватимуться|буде|будуть)\b", normalized)):
                problems.append("expired power schedule presented as current")
    seen_sentences = set()
    for sentence in re.split(r"(?<=[.!?])\s+", stripped):
        normalized = re.sub(r"\W+", " ", sentence.lower()).strip()
        if len(normalized) < 80 or "у перевірених джерелах повідомлень" in normalized:
            continue
        if normalized in seen_sentences:
            problems.append("repeated fact")
            break
        seen_sentences.add(normalized)
    if posts is not None:
        problems.extend(source_problems(stripped, posts))
        # Dates here identify explicit "today" notices, not the time of an attack.
        today_notices = []
        for post in posts:
            published = _published_datetime(post)
            local_date = (published.astimezone(ZoneInfo("Europe/Kyiv")).strftime("%d.%m.%Y")
                          if published is not None else post.get("published_local", "")[:10])
            if local_date == end_date_label and re.search(r"\bсьогодні\b", post.get("text", ""), re.I):
                today_notices.append(post)
        day_weather = any(
            p.get("category_hint") == "1.4"
            and re.search(r"впродовж дня|упродовж дня|протягом дня", p.get("text", ""), re.I)
            and re.search(r"погод|дощ|гроз|туман", p.get("text", ""), re.I)
            for p in today_notices)
        if day_weather and section_31:
            for sentence in re.split(r"(?<=[.!?])\s+", section_31.group(1)):
                if (re.search(r"до кінця звітного періоду", sentence, re.I)
                    and re.search(r"погод|дощ|гроз|туман", sentence, re.I)):
                    problems.append("current-day weather moved before report cutoff")
        current_transport = any(
            p.get("category_hint") == "1.2"
            and re.search(r"діють|призупиняється|працюватимуть", p.get("text", ""), re.I)
            and not re.search(r"відновлено|скасовано|завершено", p.get("text", ""), re.I)
            for p in today_notices)
        if any(p.get("category_hint") == "1.2"
               and re.search(r"відновлено|скасовано|завершено", p.get("text", ""), re.I)
               for p in today_notices):
            # Do not reject legitimate past tense after a later cancellation.
            # Matching every individual route/update requires deeper event linking.
            current_transport = False
        section_12 = re.search(r"(?ms)^1\.2\.\s+(.*?)(?=^1\.3\.)", stripped)
        if current_transport and section_12:
            transport = section_12.group(1)
            if (re.search(r"призупинявся|працювали|була перенесена|перекривали", transport, re.I)
                and not re.search(r"діють|призупинено|призупиняється|перенесено|перекрито|працюють|працюватимуть", transport, re.I)):
                problems.append("current transport restrictions shifted into completed past")
    if problems:
        raise ValueError("; ".join(problems))
    return stripped


def _request_report(endpoint, api_key, prompt, budget=None, allow_rate_retry=False):
    return request_text(endpoint, api_key, prompt, budget, allow_rate_retry)


def repair_actions(error):
    problems = str(error).split("; ")
    instructions = []
    for problem in problems:
        if problem == "unsupported attack total":
            instructions.append("Вилучи непідтверджений сумарний показник атак. "
                "Відтвори денний та нічний показники окремо у 1.2, кожен зі своїм "
                "періодом із джерела; не складай їх.")
        elif problem == "attack counts belong in section 2.1 with their source periods":
            instructions.append("У 1.1 повністю вилучи числову кількість атак; "
                "залиши лише якісний огляд ризиків. Числа з джерел подай у 1.2.")
        elif problem.startswith("missing source attack counts in section 2.1:"):
            instructions.append("У 2.1 віднови пропущені показники кількості атак: "
                + problem.split(": ", 1)[1] + ". Для кожного показника візьми "
                "фактичний період із відповідного джерела, збережи «понад», якщо "
                "так написано. Подай показники окремо; не складай і не видаляй їх.")
        elif problem == "missing specific attack consequence: critical infrastructure":
            instructions.append("У 2.1 поверни повідомлення про удар по об’єкту "
                "критичної інфраструктури з підтвердженим місцем та наслідками. "
                "Об’єднай з описом тієї самої атаки, якщо це уточнення; "
                "не замінюй конкретний об’єкт загальним словом «інфраструктура».")
        elif problem.startswith("missing attack community:"):
            instructions.append("У 2.1 поверни громаду з її підтвердженими наслідками: "
                                + problem.split(": ", 1)[1])
        elif problem.startswith(("casualties assigned to unsupported community:",
                                 "casualties assigned to unsupported place/date:")):
            instructions.append("Перевір місце поранення за джерелами. Не розміщуй "
                "кількість поранених після опису іншої громади. В одному реченні "
                "прямо назви підтверджене місце, період та кількість постраждалих.")
        elif problem == "unsupported causal link between separate transport notices":
            instructions.append("Розділи незалежні транспортні оголошення. Не пов'язуй "
                "зміну маршруту з ремонтом іншої вулиці без прямого підтвердження джерела.")
        elif problem == "distinct attack bulletins with equal counts were collapsed":
            instructions.append("Два зведення можуть мати однакову кількість атак. "
                "Подай кожне окремо з його датою/періодом і кількістю районів; "
                "не вилучай другий показник як дублікат першого.")
        elif problem.startswith("additional casualties need a distinct dated source episode:"):
            instructions.append("Не подавай одну госпіталізовану людину повторно як "
                "«також поранену людину». Зведи повтори в один епізод; "
                "окрему додаткову групу залиш лише з її підтвердженою датою та місцем.")
        elif problem in {"unsupported downed drone count", "missing confirmed downed drone count"}:
            instructions.append("У 2.1 відтвори підтверджену кількість збитих БпЛА "
                "з її періодом і територією. Не плутай запущені та збиті цілі, "
                "не складай попереднє число з його уточненням.")
        elif problem.startswith('unsupported numeric scope:'):
            instructions.append('Збережи число разом із його типом наслідку, територією, '
                'датою та явно названим періодом у тому самому джерелі. '
                'Не перенось обласний показник на місто чи громаду; не міняй '
                'місцями числа різних зведень. Час публікації не є часом атаки.')
        elif problem.startswith(("unsupported housing count:", "missing source housing count:")):
            instructions.append("Звір кількість будинків/осель за джерелами, "
                "окремо зруйновані та пошкоджені. Не обчислюй суму з «ще», "
                "якщо джерело не дає однозначного загального підсумку.")
        elif problem.startswith(("duplicate section", "missing section")):
            instructions.append("Подай кожен пункт рівно один раз, зі змістом; "
                "без попереднього порожнього переліку або змісту.")
        elif problem == "current-day weather moved before report cutoff":
            instructions.append("Попередження стосується дня після 08:00. У 3.1 "
                "напиши «На [дату] прогнозуються...» з датою з джерела; "
                "вилучи помилкове «до кінця звітного періоду».")
        elif problem == "current transport restrictions shifted into completed past":
            instructions.append("У 1.2 збережи чинний статус оголошених на сьогодні "
                "обмежень: «рух призупинено», «автобуси працюють», «зупинку перенесено». "
                "Не подавай їх як завершені без повідомлення про скасування.")
        elif problem == "casualty total not explicitly supported by source":
            instructions.append("Вилучи власний загальний підсумок постраждалих. "
                "Збережи окремо кожну підтверджену групу з місцем та епізодом. "
                "Не підміняй дві групи поранених одним із їхніх показників.")
        elif problem == "expired power schedule presented as current":
            instructions.append("Учорашні обмеження електропостачання у 1.4 опиши "
                "у минулому часі, не як чинний графік. Навіть в одному реченні "
                "відокремлюй завершений графік від прогнозу на поточну дату.")
        elif problem == "unsupported incident period: critical infrastructure":
            instructions.append("Не називай удар по критичній інфраструктурі нічним, "