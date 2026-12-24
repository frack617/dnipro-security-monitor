"""Local publication checks and stable, input-bound review decisions."""
import hashlib
import json
import re
import os
from datetime import datetime
from pathlib import Path


def publication_issues(registry, report, statuses, expected_channels=()):
    issues = []
    # Editorial warnings never suppress delivery; they expose broken public prose.
    from source_claims import canonical
    for heading,body in re.findall(r'(?m)^([^\n:]+):\n([^\n]+)',report):
        if canonical(heading)==canonical(body):issues.append('empty_geographic_body')
    if re.search(r'Як курсуватиме транспорт|О котрій будуть|App Store|Google Play|(?m:^: внаслідок)',report):
        issues.append('raw_navigation_or_procedural_text')
    from casualty_links import duplicate_summary_issues
    issues.extend(duplicate_summary_issues(registry,report))
    from operational_notices import notice_kind, emergency_transport
    for record in registry.get('records',[]):
        if record.get('display') and record['section']=='1.1' and notice_kind(record['source_text'])=='1.1':
            if canonical(record['display']) not in canonical(report):
                issues.append('lost_current_utility_notice')
        if record['section']=='3.1' and record['state']=='service_input':
            expected=emergency_transport({'text':record['source_text']})
            if expected and canonical(expected) not in canonical(report):
                issues.append('lost_current_transport_notice')
    from brief_policy import public_utilities, POWER_SUMMARY
    if POWER_SUMMARY in public_utilities(registry) and POWER_SUMMARY not in report:
        issues.append('lost_service_schedule')
    if re.findall(r'(?m)^([123]\\.[1-4])\\.', report) != ['1.1','1.2','2.1','2.2','2.3','3.1']:
        issues.append('public_format')
    if re.search(r'Шановні\s+(?:споживачі|мешканці)|Перепрошуємо за тимчасові', report, re.I):
        issues.append('raw_address_to_readers')
    if re.search(r'цей епізод (?:не )?(?:змішується|об’єднується|дублюється)|'
                 r'інформаці[яю] (?:включено|додано) до довідки|'
                 r'дедуплікац|потребує редакторськ(?:ої|у) (?:вичитки|перевірки)|'
                 r'автоматичн(?:а|е|ого) (?:формування|перевірка|версія)|'
                 r'як окремий наслідок атаки', report, re.I):
        issues.append('editorial_meta_leakage')
    if re.search(r'Анонсовано відключення\s+\d', report, re.I):
        issues.append('unnamed_service')
    projection=registry.get('public_projection')
    if any(r.get('claims') for r in registry.get('records',[])):
        from source_claims import claim_plan
        if any(c['disposition']=='unresolved' for c in claim_plan(registry,report)):
            issues.append('lost_source_claim')
    if projection is not None:
        accounted={ident for item in projection['provenance'] for ident in item.get('record_ids',[])}
        accounted.update(item['covered_record_id'] for item in projection['provenance'] if 'covered_record_id' in item)
        if any(r['section']=='2.1' and r.get('display') and r['state'] not in {'mirror','excluded','review'}
               and r['id'] not in accounted for r in registry['records']):
            issues.append('unaccounted_attack_fact')
        attack=report.split('2.1. Обстріли, ракетні атаки та атаки БпЛА',1)[-1].split('2.2. Незаконне',1)[0]
        if re.search(r'Повідомлення від|За зведенням на|сьогоднішньої атаки|області області',attack,re.I):
            issues.append('source_feed_prose')
    if projection is not None:
        from brief_editor import unsupported_incident_clocks,ALIASES,REGION_ALIASES
        from detail_policy import unsupported_object_types, missing_detail_formula
        from fallback_report import sentences
        issues.extend(unsupported_object_types(attack, [r['source_text'] for r in registry.get('records', [])
            if r['section']=='2.1' and r['state'] not in {'excluded','review','mirror'}
            and (r.get('display') or r['state']=='supplement')]))
        if any(missing_detail_formula(s) for line in report.splitlines() for s in sentences(line)):
            issues.append('missing_detail_commentary')
        if unsupported_incident_clocks(registry,report):
            issues.append('unsupported_incident_clock')
        if any(old in report for old in (*ALIASES,*REGION_ALIASES)):
            issues.append('unverified_community_spelling')
        if 'За звітний період зафіксовано атаки та їхні наслідки.' in report:
            issues.append('empty_security_overview')
    if expected_channels:
        channels = {k.casefold():v for k,v in statuses.items()}
        start = datetime.fromisoformat(registry['window']['start'])
        end = datetime.fromisoformat(registry['window']['end'])
        for name in expected_channels:
            status = channels.get(name.casefold(), {})
            # Secondary sources enrich the report but are not publication
            # blockers. Keep explicit expected-channel checks for primary
            # sources only, even when callers pass the full channel list.
            if status.get('source_tier') == 'secondary' or status.get('required_for_report') is False:
                continue
            try:
                covered = (status.get('ok') is True and status.get('coverage_complete') is True
                           and datetime.fromisoformat(status['coverage_from']) <= start
                           and datetime.fromisoformat(status['coverage_until']) >= end)
            except (ValueError, TypeError, KeyError):
                covered = False
            if not covered:
                issues.append('source_coverage:'+name)
    return issues


def review_input_digest(registry, report):
    # Audit records matter: a newly excluded source can change the review,
    # even when the rendered text is identical. Wall-clock/run ID do not.
    settings = {name:os.getenv(name, '') for name in
                ('REPORT_PROVIDER','GEMINI_MODEL','GEMINI_BACKUP_MODEL','GROQ_MODEL','REPORT_CORE_REVIEW')}
    payload = {'window':registry['window'], 'records':registry['records'], 'report':report,
               'review_settings':settings}
    digest = hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode())
    for name in ('collector.py','fact_registry.py','operational_facts.py',
                 'fallback_report.py','core_review.py','report_contract.py','event_brief.py','brief_editor.py','source_claims.py','brief_budget.py','operational_prose.py','casualty_links.py','reference/communities_dp.json','scoped_updates.py','incident_updates.py','operational_notices.py','editorial_selection.py','report_preparation.py','brief_policy.py','daily_assessments.py','detail_policy.py'):
        digest.update((Path(__file__).parent/name).read_bytes())
    return digest.hexdigest()


def reusable_review(previous, input_digest, report_date):
    review = previous.get('review', {})
    if (previous.get('report_date') == report_date
        and previous.get('review_input_sha256') == input_digest
        and review.get('state') in {'completed','concerns','invalid_response'}):
        return dict(review, requests=0, reused=True,
                    reused_from_run_id=previous.get('run_id'))
    return None
