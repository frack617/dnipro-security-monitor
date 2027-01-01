"""Source-bound records for the morning brief, independent of generative APIs.

Publication, incident time and bulletin reporting time are separate fields.
Uncertain material stays in the audit trail; it never becomes a new casualty.
This is a conservative source synopsis, not an assertion of complete coverage.
"""
import hashlib
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from report_preparation import prepare_evidence
from fallback_report import clean_lines, sentences, brief_service, weather_text, WEATHER, SERVICE
from report_rules import MONTHS

KYIV = ZoneInfo('Europe/Kyiv')
EMPTY = 'У перевірених джерелах повідомлень за звітний період не виявлено.'
REGIONAL = re.compile(r'дніпропетров|\bдніпр(?:о|і|а|у|ом)\b|криворі|крив(?:ий|ому|ого)\s+р(?:іг|озі|огу)|нікопол|синельник|павлоград|марганец|марганц|вільногір|обухів|новопіл', re.I)
NONLOCAL = re.compile(r'\bки(?:їв|єв)\w*|\bстолиц\w*|\bхарків\w*|\bодес\w*|\bльвів\w*|\bполтав\w*|\bзапоріж\w*|\bмиколаїв\w*|\bчеркас\w*|\bчерніг\w*|\bхерсон\w*|\bжитомир\w*|\bсум(?:и|ах|ськ)\w*|\bвінниц\w*|\bтерноп\w*|\bлуцьк\w*|\bужгород\w*', re.I)
BULLETIN_CHANNELS = {'adm_dp', 'dnipropetrovskaoda'}
DATE = re.compile(r'\b(\d{1,2})\s+('+'|'.join(MONTHS)+r')\b', re.I)
TIME = re.compile(r'(?<!\d)(\d{1,2}):(\d{2})(?!\d)')
PLACE = re.compile(r'^(?:(?:У|В|На)\s+)?([^.!?:]{1,100}?)(?=\s+(?:пошкоджен|понівечен|росіяни|ворог|противник|потерпал|загин|постраж|цілив|завдан)|[.:])', re.I)
CASUALTY = re.compile(r'поран|постраждал|загин|загиб|госпітал|до лікарні|лікуватим', re.I)
CONSEQUENCE = re.compile(r'пошкодж|понівеч|зруйн|пожеж|вигор|потрощ|загас|без постраждалих|всі живі|загин|загиб|поран|атак|обстріл|вдар|цілив|удар|травмован|стані|госпіталіз|лікарні', re.I)


def unproven_start_morning_block(text, bulletin_time, window_start):
    """Return True when a start-date morning block has no usable event clock."""
    if bulletin_time.date() != window_start.date():
        return False
    return bool(
        re.search(r'\b(?:зранку|вранці|ранков\w*)\b', text, re.I)
        and not TIME.search(text)
    )


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def normalized(text):
    return re.sub(r'[^\w]+', ' ', text.casefold()).strip()


def public_place(text):
    """Preserve the source's inflection and administrative level."""
    match = PLACE.search(clean_lines(text))
    return match[1].strip() if match else None


def bulletin_header(post):
    blocks = re.split(r'[▪●]\ufe0f?', post.get('text', ''))
    if post.get('channel', '').lower() not in BULLETIN_CHANNELS or len(blocks) < 2:
        return None
    header = clean_lines(blocks[0])
    date = DATE.search(header)
    time = TIME.search(header)
    published = datetime.fromisoformat(post['published_at']).astimezone(KYIV)
    if not date or not time or 'Дніпропетровщина' not in header:
        # OVA also publishes a headerless evening day summary. Its own
        # publication clock defines the synopsis slot, never an attack time.
        if (not date and len(blocks) >= 3 and published.hour == 18
                and 25 <= published.minute <= 35
                and re.search(r'Понад \d+ разів ворог атакував', header, re.I)
                and CASUALTY.search(header)):
            return published.replace(second=0,microsecond=0), header, blocks[1:]
        return None
    try:
        at = datetime(published.year, MONTHS.index(date[2].lower())+1, int(date[1]),
                      int(time[1]), int(time[2]), tzinfo=KYIV)
        if at > published + timedelta(days=1):
            at = at.replace(year=at.year-1)
    except ValueError:
        return None
    body = header[time.end():].strip(' .:')
    # The declared reporting clock identifies a bulletin slot, not a whole
    # publication date. Conflicting header assertions require manual review.
    return at, body, blocks[1:]


def make_record(post, section, text, *, scope=None, period=None, state='included', reason=None):
    from report_rules import asserted_counts
    key = post.get('key') or post.get('url') or digest(post.get('text', ''))
    return {
        'id': digest(key+'\0'+section+'\0'+text)[:20], 'section': section,
        'source_key': key, 'source_url': post.get('url', ''),
        'published_at': post.get('published_at'), 'source_text': text,
        'scope': scope, 'casualty_assertions': sorted(asserted_counts(text)), 'numbers': re.findall(r'\b\d+(?:[–-]\d+)?\b', text),
        'incident_time': None, 'incident_time_status': 'not_established',
        'reporting_period': period, 'state': state, 'reason': reason,
        'source_refs': [key], 'display': None,
        'source_recap_day': post.get('source_recap_day', False),
        'source_tier': post.get('source_tier', 'primary'),
    }


def shorter_attack(text):
    """Keep factual medical status; shortening is a presentation decision."""
    from source_claims import selected_text
    result = selected_text(text)
    return result if result.endswith(('.', '!', '?')) else result+'.'


def mirror_tokens(text):
    from brief_editor import REGION_ALIASES
    for original, canonical in REGION_ALIASES.items():
        text = re.sub(r'\b'+re.escape(original)+r'\b', canonical, text)
    tokens = re.sub(r'\bгромад[аи]\b', 'громада', normalized(text)).split()
    return [t for t in tokens if t not in {'і', 'й', 'та', 'у', 'в', 'на', 'області'}]


def ordered_subset(shorter, longer):
    # Order is essential: swapped death/injury numbers have the same token set
    # but must never be accepted as a harmless mirrored statement.
    remaining = iter(longer)
    return all(any(token == candidate for candidate in remaining) for token in shorter)


def merge_mirrors(records, diagnostics):
    """Only same bulletin time/header AND geographic block can be mirrors.

    Prefer a verbatim superset. Non-subset differences are retained as a
    conflict for manual review; omission from a mirror is not a retraction.
    """
    slots, result = {}, []
    for record in records:
        slot = (record['reporting_period'], record['scope'] or record['id'])
        previous = slots.get(slot)
        if previous is None:
            slots[slot] = record
            result.append(record)
            continue
        a, b = mirror_tokens(previous['source_text']), mirror_tokens(record['source_text'])
        negation = lambda t: re.findall(r'\b(?:не|немає|спростовано|помилково|без)\b', t.casefold())
        compatible = negation(previous['source_text']) == negation(record['source_text'])
        if compatible and (ordered_subset(a, b) or ordered_subset(b, a)):
            winner, loser = (record, previous) if len(a) < len(b) else (previous, record)
            refs = sorted(set(previous['source_refs'] + record['source_refs']))
            winner['source_refs'] = refs
            loser['state'], loser['reason'] = 'mirror', 'verbatim_subset_same_bulletin'
            if winner is record:
                result[result.index(previous)] = record
                slots[slot] = record
        else:
            record['state'], record['reason'] = 'conflict', 'different_same_bulletin_scope'
            diagnostics.append({'reason': 'source_conflict', 'sources': previous['source_refs']+record['source_refs']})
            result.append(record)
    return result


def service_display(post, end):
    raw = post.get('text', '')
    # Secondary channels may clarify an already-established event, but they
    # must not inject raw local-news/service/road prose into the general
    # overview. Primary operator notices are handled below.
    if post.get('source_tier') == 'secondary':
        return None
    from operational_notices import service_notice
    asserted = service_notice(post)
    if asserted:
        return asserted
    from operational_facts import temporary_power_schedule, dated_power_interruption, queue_power_schedule
    schedule = queue_power_schedule(post) or dated_power_interruption(post) or temporary_power_schedule(post)
    if schedule:
        return schedule
    if (post.get('channel','').casefold()=='cek_info' and re.search(r'НЕК ["«]Укренерго',raw) and
        re.search(r'Черга \d+\.\d+',raw)):
        # Unknown queue payloads retain every source clause; remove only
        # the courtesy opening and explicitly name the electrical service.
        body=clean_lines(raw)
        body=re.sub(r'^Шановні споживачі!\s*','',body)
        body=re.sub(r'^Повідомляємо, що\s*','',body)
        return 'ЦЕК: відключення електроенергії. '+body
    # A restoration estimate without its own named affected area adds no useful
    # location-specific information. Do not infer that it updates another post.
    if (re.search(r'плануємо відновити електропостачання', raw, re.I)
        and not re.search(r'вул\.|просп\.|бульвар|проїзд', raw, re.I)):
        return None
    if WEATHER.search(raw) and not SERVICE.search(raw):
        return weather_text(post, end.date())
    # A service article is not evidence of a current outage. Require an
    # asserted change, restriction or dated operational notice before using
    # the established service formatter; hypothetical blackouts are excluded.
    if not re.search(r'знеструмлен[іо]|знеструмлення.{0,35}(?:будин|вул)|'
                     r'без (?:світла|води) залиш|відключатимуть|'
                     r'(?:відключення|відключено|відновлено|відновили|відновлення)\s+(?:електро|водо|тепло)|'
                     r'(?:припинен|призупинен|обмежен)\w*\s+(?:подач|водопостач|електропостач|теплопостач)|'
                     r'(?:немає|відсутн\w*)\s+(?:світл|вод|електро)|'
                     r'підчерг|\d{1,2}\s+\w+\s+з\s+\d{1,2}:\d{2}\s+до\s+\d{1,2}:\d{2}', raw, re.I):
        return None
    text = brief_service(post, end.date())
    if text == EMPTY:
        return None
    # Historical outages are publication-dated, never declared active now.
    day = datetime.fromisoformat(post['published_at']).astimezone(KYIV)
    if re.search(r'повідомлено про знеструмлення', text, re.I):
        text = f'Повідомлення від {day:%d.%m}: '+text
    from source_claims import selected_text
    return selected_text(text)


def transport_display(posts, end):
    """Current notices only. Internal route identity remains untouched."""
    from fallback_report import brief_transport, publication_date
    current, excluded = [], []
    for post in posts:
        day = publication_date(post)
        text = post['text']
        # Expired one-day adjustments and resolved diversions are history, not
        # current travel restrictions. Persistent undated closures survive.
        expired = (day and day < end.date() and
                   re.search(r'сьогодні|відновлюється рух|збільшено кількість|закінчать свою роботу раніше|(?:з|до)\s+\d{1,2}:\d{2}', text, re.I))
        from operational_notices import notice_kind
        expired = expired or bool(day and day < end.date() and notice_kind(text)=='1.2')
        if expired:
            excluded.append(post)
        else:
            current.append(post)
    from operational_notices import emergency_transport
    urgent = [(p, emergency_transport(p)) for p in current]
    ordinary = [p for p, value in urgent if not value]
    raw = brief_transport(ordinary, as_of=end.date()) if ordinary else EMPTY
    if raw == EMPTY:
        raw = ''
    notices = [value for p, value in urgent if value]
    raw = ' '.join(notices + ([raw] if raw else [])) or EMPTY
    if raw == EMPTY:
        return raw, excluded
    # Approved public simplifications are applied after exact route recovery.
    raw = re.sub(r'\b(?:автобус\w*|трамва\w*|тролейбус\w*)\s*№\s*\d+[А-Яа-яA-Za-z]*'
                 r'(?:\s*(?:та|і|й|,)\s*№?\s*\d+[А-Яа-яA-Za-z]*)*',
                 lambda m: re.sub(r'\s*№.*', '', m[0]), raw, flags=re.I)
    raw = re.sub(r'Кінцева зупинка автобусів перенесена', 'Кінцеву зупинку частини автобусного сполучення перенесено', raw, flags=re.I)
    raw = re.sub(r'Кінцев(?:а|у) зупинк[^.!?]*(?:пл\.|площу)\s*Успенськ\w*\.', '', raw, flags=re.I)
    raw = re.sub(r'Усі інші маршрути[^.!?]*[.!?]?', '', raw, flags=re.I)
    raw = re.sub(r'Схеми перекриття[^.!?]*[.!?]?', '', raw, flags=re.I)
    # Timetables are not public security impacts; retain the earlier end of
    # service and the repair location, but omit terminal names and departures.
    raw = re.sub(r'Останні відправлення.*?(?=Зміни пов[’\x27]язані|У зв[’\x27]язку|$)', '', raw, flags=re.I)
    raw = re.sub(r'\.\s*Деталі\s*[—–-]?\s*\.', '.', raw)
    raw = re.sub(r'Зміни у русі трамваїв\s+\d{1,2}\s+\w+\s+\d{4} року діятимуть зміни у русі трамваїв\.', '', raw, flags=re.I)
    raw = re.sub(r'У зв[’\x27]язку з цим трамваї прямуватимуть.*?до кінцевої зупинки трамвая\.', '', raw, flags=re.I)
    raw = re.sub(r'Обмеження пов[’\x27]язане з ремонтними роботами на трамвайній колії в районі (вул\. [^.]+)\.',r'Причина — ремонт колії біля \1.',raw)
    raw = re.sub(r'Крім того, трамваї за анонсом закінчать роботу раніше\. Зміни пов[’\x27]язані з ремонтом трамвайної колії по (вул\. [^.]+)\.',r'Через ремонт колії по \1 трамваї завершать роботу раніше.',raw)
    raw=raw.replace('Як курсуватиме транспорт -','').replace('О котрій будуть','')
    raw = re.sub(r'\s+', ' ', raw).strip()
    if re.search(r'обмеж|перекрит|призупин|ремонт', raw, re.I):
        pass
    return raw, excluded


def supplementary_covered(text, selected):
    # Resolution happens after records have a date, scope and sentence ledger.
    # A bag of matching object names cannot certify complete source coverage.
    return False


def regional_segments(posts, audit):
    """Do not copy a nationwide multi-region bulletin as one local event."""
    for post in posts:
        from operational_facts import regional_security_operation
        operation = regional_security_operation(post)
        if operation:
            yield dict(post, security_operation_text=operation)
            continue
        if post.get('channel', '').lower() not in {'sbukr', 'dsns_telegram'}:
            yield post
            continue
        pieces = re.split(r'[▪●]\ufe0f?', post.get('text', ''))
        if len(pieces) == 1:
            # A compound national prose story cannot be safely separated by
            # merely finding a regional keyword somewhere in it.
            if NONLOCAL.search(post['text']) and REGIONAL.search(post['text']):
                audit.append(make_record(post, '1.1', post['text'], state='review', reason='mixed_national_prose'))
            else:
                from event_brief import locality
                yield dict(post, source_scope_context=locality(post['text'].splitlines()[0]))
            continue
        region_header=bool(REGIONAL.search(pieces[0]) and not NONLOCAL.search(post['text']))
        attack_context=region_header and bool(re.search(r'атак|обстріл|удар',post['text'],re.I))
        for index, piece in enumerate(pieces):
            if (region_header or REGIONAL.search(piece)) and not NONLOCAL.search(piece):
                from event_brief import locality
                yield dict(post, text=piece.strip(), source_block=index,
                           source_region='Дніпропетровська область' if region_header else None,
                           source_scope_context=locality(post['text'].splitlines()[0]) if region_header else None,
                           source_section='2.1' if attack_context else None)
            elif piece.strip():
                audit.append(make_record(post, '1.1', piece.strip(), state='excluded', reason='outside_or_uncertain_region_block'))


def compile_registry(posts, statuses, checked_at):
    import collector as c
    start, end, start_utc, end_utc = c.completed_report_window(checked_at)
    records, diagnostics = [], []
    candidates = prepare_evidence(c.report_window_posts(posts, checked_at))
    bulletins, ordinary = [], []
    # Retain a source audit entry for every candidate, including all exclusions.
    from operational_facts import (background_reason, current_attack_piece,
                                   warehouse_supplement, consolidate_warehouse_details,
                                   temporary_power_schedule)
    expanded = []
    for post in candidates:
        published = datetime.fromisoformat(post['published_at']).astimezone(KYIV)
        if (post.get('channel','').casefold()=='gunpvdp' and published.date()==start.date()
                and published.hour<12 and re.search(r'За добу до чергових частин|Загалом за добу до поліції',post['text'],re.I)
                and not DATE.search(post['text']) and not re.search(r'сьогодні|щойно',post['text'],re.I)):
            records.append(make_record(post,'2.1',post['text'],state='review',reason='undated_police_completed_day_recap'))
            continue
        # Read a full recap BEFORE geographic splitting: its night/date header
        # governs every block, not just the first record produced from it.
        if (post.get('channel','').casefold() in {'gunpvdp','dsns_telegram'}
                and re.search(r'Протягом ночі|Упродовж ночі|Цієї ночі|З вечора до ранку',post['text'],re.I)):
            published = datetime.fromisoformat(post['published_at']).astimezone(KYIV)
            filtered, reason = current_attack_piece(post['text'],published,start,end)
            if filtered is None:
                records.append(make_record(post,'2.1',post['text'],state='excluded',reason=reason))
                continue
            if filtered != post['text']:
                records.append(make_record(post,'2.1',post['text'],state='excluded',reason=reason))
                post = dict(post,text=filtered)
        if (post.get('channel','').casefold()=='dsns_telegram' and
                re.search(r'Упродовж дня|Протягом дня',post['text'],re.I)):
            post=dict(post,source_recap_day=True)
        pieces = re.split(r'[▪●]\ufe0f?', post['text'])
        if len(pieces) > 1 and post.get('channel','').lower() not in (BULLETIN_CHANNELS | {'sbukr', 'dsns_telegram'}):
            published = datetime.fromisoformat(post['published_at']).astimezone(KYIV)
            mixed_morning = (post.get('channel','').casefold()=='gunpvdp'
                and published.date()==start.date() and published.hour<12
                and any(re.search(r'сьогодні(?:,|\s+вранці)|\b\d{1,2}-\d{1,2} (?:'+'|'.join(MONTHS)+r')',p,re.I) for p in pieces[1:]))
            for i, piece in enumerate(pieces[1:]):
                if piece.strip():
                    # An explicitly current block never redates its neighbours.
                    explicit = bool(re.search(r'сьогодні|щойно|після\s+0?8[:.]',piece,re.I)
                                    or DATE.search(piece))
                    expanded.append(dict(post,text=piece.strip(),source_block=i+1,
                        source_time_uncertain=bool(mixed_morning and not explicit)))
        else:
            expanded.append(post)
    for post in regional_segments(expanded, records):
        reason = background_reason(post['text'])
        if reason:
            records.append(make_record(post, '1.1', post['text'], state='excluded', reason=reason))
            continue
        from operational_notices import notice_kind
        section = post.get('source_section') or c.classify_post(post)
        notice = notice_kind(post['text'])
        from operational_facts import has_operational_attack_assertion
        if notice and (section != '2.1' or notice == '1.2' or not has_operational_attack_assertion(post['text'])):
            section = notice
        if post.get('security_operation_text'):
            section = '2.2'
        if section == '2.1' and temporary_power_schedule(post):
            section = '1.1'
        if not section and REGIONAL.search(post['text']) and re.search(r'\bВже \d+ поранених через ворожий удар|До \d+ зросла кількість (?:загиблих|поранених)|кількість загиблих.{0,90}зросла до \d+',post['text'],re.I):
            section = '2.1'
        if not section:
            continue
        from operational_facts import prevention_without_event
        if section in {'2.2','2.3'} and prevention_without_event(post['text']):
            records.append(make_record(post,section,post['text'],state='excluded',reason='prevention_without_asserted_event'))
            continue
        text = post['text']
        if section == '2.1' and post.get('source_time_uncertain'):
            records.append(make_record(post,section,text,state='review',
                reason='mixed_police_block_incident_date_unproven'))
            continue
        if section == '2.1' and not bulletin_header(post):
            from operational_facts import has_operational_attack_assertion
            if not has_operational_attack_assertion(text):
                records.append(make_record(post,section,text,state='excluded',reason='no_asserted_operational_attack_fact'))
                continue
            published = datetime.fromisoformat(post['published_at']).astimezone(KYIV)
            filtered, reason = current_attack_piece(text, published, start, end)
            if reason and reason.endswith('requires_review'):
                records.append(make_record(post, section, text, state='review', reason=reason))
                diagnostics.append({'reason':'source_conflict', 'sources':[post.get('key')]})
                continue
            if reason:
                records.append(make_record(post, section, text, state='excluded' if filtered is None else 'review', reason=reason))
            if filtered is None:
                continue
            if filtered != text:
                post = dict(post, text=filtered)
                text = filtered
        if NONLOCAL.search(text) and not REGIONAL.search(text):
            records.append(make_record(post, section, text, state='excluded', reason='outside_region'))
            continue
        header = bulletin_header(post) if section == '2.1' else None
        if header:
            at, body, blocks = header
            period = at.isoformat()
            # A bulletin published on the first day of the window can contain
            # a retrospective regional casualty total for incidents that
            # happened before 08:00. Do not surface that aggregate as a new
            # event; concrete blocks are evaluated separately.
            if at.date() != start.date():
                title = f'Обласне зведення на {at:%H:%M %d.%m.%Y}: '
                intro = make_record(post, section, body, scope='Дніпропетровська область', period=period)
                intro['display'] = title + body + ('' if body.endswith('.') else '.')
                intro['incident_time_status'] = 'regional_bulletin_period'
                bulletins.append(intro)
            for block in blocks:
                # A native bulletin can put two geographies under one bullet.
                # Keep each paragraph's actual parent instead of placing a
                # named neighbouring community under the first city's heading.
                pieces = re.split(r'\n(?=У [А-ЯІЇЄҐ][а-яіїєґ’\x27-]+ громаді\s+(?:пошкодж|понівеч|ворог|противник))',block)
                if len(pieces)>1:
                    blocks.extend(pieces[1:])
                    block=pieces[0]
                raw = clean_lines(block)
                rec = make_record(post, section, raw, scope=public_place(raw), period=period)
                # An undated "morning" block on the first day is not enough
                # to prove that the incident happened after the 08:00 cutoff.
                # Keep it in the audit trail, but never publish it as current.
                if unproven_start_morning_block(raw, at, start):
                    rec['state'], rec['reason'] = 'review', 'start_date_morning_episode_time_unproven'
                    records.append(rec)
                    continue
                rec['display'] = shorter_attack(raw)
                if re.fullmatch(r'Всюди минулося без постраждалих[.!]?', raw, re.I):
                    rec['display'] = f'За цим зведенням (станом на {at:%H:%M %d.%m.%Y}), постраждалих немає.'
                rec['incident_time_status'] = 'regional_bulletin_period'
                from brief_editor import CATALOG, key
                community=re.match(r'У ([А-ЯІЇЄҐ][а-яіїєґ’\x27-]+) громаді',raw)
                if community:
                    parents={r['district'] for r in CATALOG['communities'] if key(r['name'])==key(community[1])}
                    from event_brief import locality
                    if len(parents)==1 and not locality(raw):
                        rec['scope_context']=next(iter(parents))
                bulletins.append(rec)
        else:
            ordinary.append((post, section))
    selected = merge_mirrors(bulletins, diagnostics)
    records.extend(bulletins)
    cutoff_context = [p for p in posts if c.is_cutoff_bulletin(p, start)]
    transport, services = [], []
    for post, section in ordinary:
        text = post['text']
        rec = make_record(post, section, text, scope=public_place(text))
        if post.get('source_scope_context'):
            rec['scope_context']=post['source_scope_context']
        if section == '2.1':
            # A morning attack on the start date, described later without a
            # clock, may predate 08:00. Matching anchors strengthen the reason
            # for review but are never treated as proof of identity.
            published = datetime.fromisoformat(post['published_at']).astimezone(KYIV)
            morning = re.search(r'ранков\w* атак|вранішньої атаки|зранку|від самого ранку', text, re.I)
            mixed = len(re.split(r'[▪●]', text)) > 1
            if (published.date() == start.date() and morning) or mixed:
                rec['state'], rec['reason'] = 'review', 'incident_time_or_mixed_episode_uncertain'
                rec['possible_prior_sources'] = [p['key'] for p in cutoff_context]
                diagnostics.append({'reason': rec['reason'], 'sources': [rec['source_key']]})
            elif (warehouse := warehouse_supplement(text, selected, published,
                    linked_update=any(p.get('reply_to') == post.get('key') for p in candidates))) is not None:
                if warehouse['conflict']:
                    rec['state'], rec['reason'] = 'review', 'warehouse_numeric_or_episode_conflict'
                    diagnostics.append({'reason':'source_conflict', 'sources':[rec['source_key']]})
                elif warehouse['display']:
                    rec['display'] = warehouse['display']
                    rec['warehouse_target'] = warehouse['target_id']
                    rec['detail_label'] = warehouse['detail_label']
                    rec['detail_sentences'] = warehouse['detail_sentences']
                    selected.append(rec)
                else:
                    rec['state'], rec['reason'] = 'supplement', 'warehouse_facts_in_dated_bulletin'
            elif post.get('source_tier', 'primary') == 'secondary':
                # A secondary source must not certify an attack on its own, but
                # it also must never disappear from the audit trail: otherwise
                # the public renderer can incorrectly conclude that there were
                # no attacks at all. Keep an explicit review signal so a human
                # or independent web check can confirm/refute it.
                if selected and supplementary_covered(text, selected):
                    rec['state'], rec['reason'] = 'included', 'secondary_detail_enrichment'
                else:
                    rec['state'], rec['reason'] = 'review', 'secondary_without_primary_episode'
                    rec['display'] = (
                        'Уточнювальне джерело повідомляє про атаку: ' +
                        shorter_attack(text)
                    )
                    diagnostics.append({
                        'reason': 'secondary_attack_without_primary',
                        'sources': [rec['source_key']],
                    })
            elif selected and supplementary_covered(text, selected):
                rec['state'], rec['reason'] = 'included', 'primary_detail_enrichment'
            else:
                body = clean_lines(text)
                from operational_facts import official_damage_excerpt
                excerpt = official_damage_excerpt(post)
                from source_claims import selected_text
                kept = [excerpt] if excerpt else [selected_text(text)]
                rec['selection_input'] = excerpt or selected_text(text)
                rec['selection_method'] = 'attributed_official_quote' if excerpt else 'conservative_operational_clauses'
                if kept:
                    rec['display'] = f'Повідомлення від {published:%H:%M %d.%m}: '+' '.join(kept)
                    rec['display'] = re.sub(r'\bатакує\b', 'атакував', rec['display'])
                    selected.append(rec)
                else:
                    rec['state'], rec['reason'] = 'excluded', 'no_concrete_consequence'
        elif section == '3.1':
            transport.append(post)
            rec['state'] = 'service_input'
        elif section == '1.1':
            display = service_display(post, end)
            if display:
                rec['display'] = display
                selected.append(rec)
                services.append(rec)
            else:
                rec['state'], rec['reason'] = 'excluded', 'no_current_location_specific_information'
        else:
            from fallback_report import clean_event
            attribution = ('За даними СБУ, ' if post.get('channel','').casefold() == 'sbukr' else
                           'За даними поліції, ' if post.get('channel','').casefold() == 'gunpvdp' else '')
            from brief_policy import weapons_excerpt
            event_text = (weapons_excerpt(text) if section=='2.2' else None) or post.get('security_operation_text') or clean_event(post)
            if post.get('security_operation_text'):
                event_text = event_text[:1].lower()+event_text[1:]
            rec['display'] = 'Повідомлення від '+datetime.fromisoformat(post['published_at']).astimezone(KYIV).strftime('%d.%m %H:%M')+': '+attribution+event_text
            if post.get('security_operation_text'):
                rec['reason'] = 'regional_reconnaissance_link_separate_from_detention_place'
            selected.append(rec)
        records.append(rec)
    from operational_facts import queue_power_schedule
    schedule_groups={}
    for rec in services:
        data=queue_power_schedule({'channel':rec['source_key'].split('/')[0],
                                  'text':rec['source_text'],'published_at':rec['published_at']},details=True)
        if not data:continue
        rec['service_schedule']=data
        schedule_groups.setdefault((data['operator'],data['date'],tuple(data['declared']),tuple(data['queues'])),[]).append(rec)
    for group in schedule_groups.values():
        group.sort(key=lambda r:r['published_at'])
        latest=group[-1]
        if not latest['service_schedule']['is_update']:continue
        for old in group[:-1]:
            if old['published_at']<latest['published_at']:
                old['state']='superseded';old['reason']='complete_operator_schedule_update'
                old['superseded_by']=latest['id'];old['display']=None
    selected=[rec for rec in selected if rec['state']!='superseded']
    from event_brief import locality
    for rec in selected:
        if not rec.get('reporting_period') or rec['scope']=='Дніпропетровська область':continue
        if rec['source_text'].startswith('Всюди минулося без постраждалих'):continue
        header=next((r for r in selected if r.get('reporting_period')==rec['reporting_period'] and r['scope']=='Дніпропетровська область'),None)
        if header and not locality(rec['source_text']):
            context=locality(header['source_text'])
            if context:rec['scope_context']=context
    from source_claims import prepare_claims, resolve_updates
    prepare_claims(selected)
    from incident_updates import resolve_incident_updates
    resolve_incident_updates(selected, diagnostics)
    resolve_updates([r for r in selected if r.get('display')])
    from scoped_updates import resolve_scoped_updates
    resolve_scoped_updates(selected)
    from daily_assessments import resolve_completed_city_assessments
    resolve_completed_city_assessments(selected,diagnostics)
    selected = consolidate_warehouse_details(selected)
    for post in transport:
        if re.search(r'всіх трамвайних та тролейбусних маршрутів зупинено', post['text'], re.I) and re.search(r'тролейбуси з автономним ходом', post['text'], re.I):
            diagnostics.append({'reason': 'source_conflict', 'detail': 'contradictory_route_status_in_one_notice', 'sources': [post['key']]})
    transport_text, expired = transport_display(transport, end)
    for rec in records:
        if rec['source_key'] in {p['key'] for p in expired}:
            rec['state'], rec['reason'] = 'excluded', 'expired_transport_notice'
    sections = {key: [] for key in ('1.1','1.2','2.1','2.2','2.3','3.1')}
    selected.sort(key=lambda r: ((r['reporting_period'] or r['published_at']).split('|')[0], 0 if r['scope'] == 'Дніпропетровська область' else 1))
    for rec in selected:
        if rec.get('display') and rec['state'] != 'mirror':
            sections[rec['section']].append(rec['display'])
    # Bulletins remain chronological; no regrouping by city across dates.
    sections['1.1'] = [EMPTY]
    sections['3.1'] = [] if transport_text == EMPTY else [transport_text]
    utility = ' '.join(sections['1.1'])
    if re.search(r'знеструмлен|відключен|електроенергі', utility, re.I):
        pass  # General preparedness advice is outside this evidence synopsis.
    if re.search(r'туман|видиміст', utility, re.I) and not sections['1.2']:
        sections['1.1'].append('Під час виїздів врахувати можливе збільшення часу в дорозі через погіршення видимості.')
    missing = [name for name, value in statuses.items() if not value.get('ok')]
    coverage_unproven = not statuses or any(not s.get('coverage_complete') for s in statuses.values())
    registry = {'version': 1, 'window': {'start': start.isoformat(), 'end': end.isoformat()},
            'checked_at': checked_at.isoformat(), 'records': records, 'diagnostics': diagnostics,
            'sections': sections, 'failed_sources': missing, 'coverage_unproven': coverage_unproven,
            'review_required': any(d['reason'] == 'source_conflict' for d in diagnostics)}
    from event_brief import project_attacks
    registry['public_projection'] = project_attacks(registry)
    from brief_editor import present_projection
    registry['public_projection']['conflicts'].extend(present_projection(registry))
    if registry['public_projection']['conflicts']:
        diagnostics.extend(registry['public_projection']['conflicts'])
        registry['review_required']=True
    return registry


def _previous_public_section(text, section_number, next_number):
    if not text:
        return ''
    match = re.search(
        rf'(?ms)^{re.escape(section_number)}\.\s+.*?\n(.*?)(?=^{re.escape(next_number)}\.\s|\Z)',
        text,
    )
    return match.group(1).strip() if match else ''


def _same_dated_episode(current, previous):
    """Detect a repeated dated episode from the immediately previous brief.

    Wording can legitimately change between official and police updates, so
    character similarity alone is too brittle. Identity requires the same
    date, a shared named place, the same event family, and several meaningful
    shared tokens. Explicit update markers always keep the current paragraph.
    """
    # Normalize Ukrainian apostrophes before place/event matching.
    current_norm = re.sub(r'\W+', ' ', current.casefold().replace('’', '').replace("'", '')).strip()
    previous_norm = re.sub(r'\W+', ' ', previous.casefold().replace('’', '').replace("'", '')).strip()
    if not current_norm or not previous_norm:
        return False

    date_re = r'\b\d{1,2}\s+(?:січня|лютого|березня|квітня|травня|червня|липня|серпня|вересня|жовтня|листопада|грудня)\b'
    current_dates = set(re.findall(date_re, current_norm))
    previous_dates = set(re.findall(date_re, previous_norm))
    if current_dates and previous_dates and not (current_dates & previous_dates):
        return False

    places = (
        'дніпро', 'камянськ', 'кам’янське', "кам'янське", 'кам’янськ', "кам'янськ", 'нікополь', 'марганець',
        'кривий ріг', 'павлоград', 'синельникове', 'гречаноподівська',
        'червоногригорівська',
    )
    if not any(place in current_norm and place in previous_norm for place in places):
        return False

    update_markers = (
        r'уточн', r'зросл', r'збільш', r'помер', r'відновл', r'затриман',
        r'знайдено', r'виявлено', r'продовж\w*', r'трива(?:є|ють)\w*', r'додатков\w*',
        r'нов\w*\s+(?:дан|наслід|пошкод)',
    )
    if any(re.search(pattern, current_norm, re.I) for pattern in update_markers):
        return False

    def family(text):
        families = []
        if re.search(r'поліц\w*|операці\w*|розшук\w*|підозрюван\w*', text, re.I):
            families.append('police_operation')
        if re.search(r'атак\w*|обстріл\w*|влуч\w*|удар\w*|бпла|безпілотник', text, re.I):
            families.append('attack')
        if re.search(r'мінуван\w*', text, re.I):
            families.append('mining')
        if re.search(r'вибухонебезпеч\w*|нерозірван\w*|боєприпас|бойов\w*\s+частин', text, re.I):
            families.append('uxo')
        return set(families)

    shared_families = family(current_norm) & family(previous_norm)
    if not shared_families:
        return False

    stop = {
        'і', 'й', 'та', 'у', 'в', 'на', 'до', 'з', 'за', 'від', 'по', 'про',
        'для', 'це', 'ще', 'вже', 'було', 'була', 'був', 'під', 'як', 'що',
        'район', 'районі', 'громада', 'місто', 'грудня', 'січня', 'лютого',
        'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня',
        'жовтня', 'листопада',
    }
    tokens_current = {t for t in current_norm.split() if len(t) >= 4 and t not in stop and not t.isdigit()}
    tokens_previous = {t for t in previous_norm.split() if len(t) >= 4 and t not in stop and not t.isdigit()}
    shared = tokens_current & tokens_previous
    # A same-day police operation is a unique operational episode in the
    # immediately previous brief; for attacks/mining/UXO require at least
    # two content anchors to avoid collapsing separate same-day incidents.
    minimum = 1 if 'police_operation' in shared_families else 2
    if len(shared) < minimum:
        return False
    return True


def _drop_previous_brief_duplicates(paragraphs, previous_text):
    if not previous_text:
        return paragraphs
    previous_sections = {
        '2.1': _previous_public_section(previous_text, '2.1', '2.2'),
        '2.2': _previous_public_section(previous_text, '2.2', '2.3'),
        '2.2_legacy': _previous_public_section(previous_text, '2.1', '2.2'),
    }
    result = []
    for paragraph, section in paragraphs:
        previous_blocks = [previous_sections.get(section, '')]
        if section == '2.2':
            previous_blocks.append(previous_sections.get('2.2_legacy', ''))
        if any(
            _same_dated_episode(paragraph, old)
            for block in previous_blocks
            for old in block.split('\n\n')
            if old.strip()
        ):
            continue
        result.append((paragraph, section))
    return result



def render_registry(registry):
    """Render immutable paragraphs with fixed geographic and temporal scopes."""
    from report_layout import PUBLIC_TITLES
    end = datetime.fromisoformat(registry['window']['end'])
    lines = ['Станом на '+end.strftime('%d.%m.%Y %H.%M')]
    sections = registry['sections']
    from event_brief import tidy
    from brief_editor import transport_prose
    from brief_policy import public_utilities
    utility_facts = public_utilities(registry)
    utility_facts = [
        item for item in utility_facts
        if not (
            re.search(r'гуртожит|коледж|університет', item, re.I)
            and not re.search(r'обстріл|атак\w*|пошкодж|знеструмлен|аварійн\w*\s+відключ|газопостач|водопостач', item, re.I)
        )
    ]
    # 1.1 is a practical overview, never an attack recap or a raw source dump.
    attack_words = re.compile(r'обстріл|атак\w*|удар\w*|влуч\w*|бпла|безпілотник|загин\w*|поран\w*|постражд\w*|пошкодж\w*|пожеж\w*', re.I)
    utility_facts = [t for t in utility_facts if not attack_words.search(t)]
    if utility_facts:
        general = utility_facts
    elif attack_public := public_attack_paragraphs(registry):
        has_casualties = bool(re.search(r'загин\w*|поран\w*|постражд\w*', " ".join(attack_public), re.I))
        has_damage = bool(re.search(r'пошкодж\w*|зруйн\w*|пожеж\w*', " ".join(attack_public), re.I))
        consequences = []
        if has_casualties:
            consequences.append("є загиблі або постраждалі")
        if has_damage:
            consequences.append("пошкоджені цивільні об’єкти")
        suffix = ("; " + " та ".join(consequences) + ".") if consequences else "."
        general = ["У звітному періоді в області зафіксовано ворожі атаки" + suffix]
    else:
        general = [EMPTY]
    general = [t.replace('змінено підчерги для окремих адрес', 'змінено підчерги електропостачання для окремих адрес') for t in general]
    transport = [
        transport_prose(t) for t in sections['3.1']
        if t and t != EMPTY
    ]
    attack_public = public_attack_paragraphs(registry)

    # Zero-event firewall: never publish "повідомлень ... не виявлено" when
    # the source registry contains a current-window secondary attack signal
    # that has not yet been confirmed by a primary source. The signal is not
    # promoted to a confirmed attack; it is surfaced as an explicit review
    # item instead of being silently converted into a false negative.
    if not attack_public:
        pending_secondary = [
            r for r in registry.get('records', [])
            if r.get('section') == '2.1'
            and r.get('state') == 'review'
            and r.get('reason') == 'secondary_without_primary_episode'
            and r.get('display')
        ]
        if pending_secondary:
            attack_public = list(dict.fromkeys(r['display'] for r in pending_secondary))

    previous_report = ''
    try:
        previous_report = (Path(__file__).parent / 'data' / 'previous_morning_report.md').read_text(encoding='utf-8')
    except OSError:
        previous_report = ''
    filtered_pairs = _drop_previous_brief_duplicates(
        [(paragraph, '2.1') for paragraph in attack_public] +
        [(tidy(t), '2.2') for t in sections['2.2']] +
        [(tidy(t), '2.2') for t in sections['2.3']],
        previous_report,
    )
    filtered_attack = [p for p, section in filtered_pairs if section == '2.1']
    # Remove exact/redundant fragments inside the same report. A short update
    # such as "Загинула жінка." is already covered by the fuller incident
    # paragraph and must not become a second public event.
    def dedupe_attack(paragraphs):
        out = []
        norms = []
        for p in paragraphs:
            n = normalized(p)
            if not n or n in norms:
                continue
            if any(n in existing or existing in n for existing in norms):
                # Keep the fuller factual paragraph; discard only strict
                # substring duplicates, never different episodes.
                if any(n in existing for existing in norms):
                    continue
                out = [old for old in out if normalized(old) not in n]
                norms = [old for old in norms if old not in n]
            out.append(p)
            norms.append(n)
        return out
    filtered_attack = dedupe_attack(filtered_attack)
    filtered_security = [p for p, section in filtered_pairs if section == '2.2']
    public = {'1.1': general,
              '1.2': [tidy(t) for t in sections['1.2']] or [EMPTY],
              '2.1': filtered_attack or [EMPTY],
              '2.2': filtered_security or [EMPTY],
              '2.3': [tidy(t) for t in sections['2.3']] or [EMPTY],
              '3.1': transport or [EMPTY]}

    # Public text is a report, not an audit log. Never expose explanations
    # about deduplication, source checking, editorial decisions or automation.
    from report_layout import polish_body, PUBLIC_TITLES
    for key in public:
        public[key] = [polish_body(item, key) for item in public[key]]
        public[key] = [item for item in public[key] if item and item != EMPTY] or [EMPTY]

    for key, title in PUBLIC_TITLES.items():
        lines += ['', (key+'. '+title).rstrip(), '\n\n'.join(public[key]) or EMPTY]
    result = '\n'.join(lines).strip()
    result = re.sub(r'Повідомлення від (\d{2}:\d{2}) (\d{2}\.\d{2}):',r'Повідомлення \2:',result)
    result = result.replace('На час виконання робіт замість них працюватимуть автобуси.',
                            'Замість трамваїв працюватимуть автобуси.')
    result = result.replace('Тимчасово перекрито проїзну частину по вул.',
                            'Тимчасово перекрито вул.')
    result = result.replace('для виконання робіт з ремонту мережі зливової каналізації',
                            'через ремонт зливової каналізації')
    # The formatter already groups streets by a single queue/location.
    # Share repeated street-type labels without changing any street name.
    def compact_queue(match):
        prefix, body, suffix = match.groups()
        types = r'вул\.|пров\.|пр-т\.|бульвар|проїзд'
        entries = re.findall(r'('+types+r')\s+(.+?)(?=,\s*(?:'+types+r')\s|$)',body)
        if not entries or len(entries) != len(re.findall(r'(?:'+types+r')\s',body)):
            return match[0]
        groups = {}
        for kind,name in entries:
            groups.setdefault(kind,[]).append(name)
        titles={'вул.':'вулиці','пров.':'провулки','пр-т.':'проспекти','бульвар':'бульвари','проїзд':'проїзди'}
        return prefix+'; '.join(titles[k]+': '+', '.join(v) for k,v in groups.items())+suffix
    result = re.sub(r'(?m)^(.+: (?:тимчасово )?змінено підчерги(?: електропостачання)? для окремих адрес: )([^\n;]+)( — підчерга \d+\.\d+\.)$',compact_queue,result)
    from brief_budget import fit_layout
    from detail_policy import clean_detail_prose
    result = clean_detail_prose(result)
    result,registry['budget_plan']=fit_layout(result)
    from source_claims import claim_plan
    registry['claim_plan']=claim_plan(registry,result)
    return result


def public_attack_paragraphs(registry):
    from event_brief import project_attacks
    return (registry['public_projection'] if 'public_projection' in registry else project_attacks(registry))['paragraphs']


def validate_core_text(text, registry):
    """No prose validator is allowed to certify a changed protected core."""
    expected = render_registry(registry)
    if text != expected:
        raise ValueError('protected factual core changed')
    return text
