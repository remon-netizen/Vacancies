"""Daily vacancy update.

Searches LinkedIn's public job search for HR strategy / people roles around
The Hague, Rotterdam, Amsterdam and Utrecht, adds new vacancies, reads a
limited number of ads per run (politely, with pauses) to check the Dutch
requirement and salary, and drops vacancies that are closed or too old.
"""
import datetime as dt, html, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOBS, ANALYSIS = ROOT / 'jobs.json', ROOT / 'analysis.json'
BASE = 'https://www.linkedin.com/jobs-guest/jobs/api'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
PAUSE = 25           # seconds between requests (LinkedIn only tolerates a slow pace)
SEARCHES_PER_RUN = 40  # query/location combinations per run; the next run continues where this one stopped
MAX_DETAILS = 25       # ads read per run, before searching; the rest wait for the next day
MAX_AGE_DAYS = 60    # drop vacancies posted longer ago than this

QUERIES = ["HR strategy", "strategic HR", "HR business partner", "people strategy", "organizational development",
           "organisational development", "talent management", "strategic workforce planning", "HR advisor",
           "people and culture", "learning and development", "organizational psychologist", "HR policy advisor",
           "employee experience", "change management HR", "HR consultant", "HR manager", "head of people",
           "people operations", "people lead"]
LOCATIONS = ["The Hague, South Holland, Netherlands", "Amsterdam, North Holland, Netherlands",
             "Utrecht, Utrecht, Netherlands", "Rotterdam, South Holland, Netherlands"]

INC = re.compile(r'hr|human|people|talent|organi[sz]|change|workforce|learning|l&d|culture|leadership|leiderschap|transformation|transformatie|verander|personeel|development|ontwikkel|capital|performance|employee|competentie|consultant', re.I)
EXC = re.compile(r'planner|wfm|capaciteit|rooster|trainer|instructor|onderwijs|real time|forecast|agile|recruit|talent acquisition|process improvement|data services|database|rider|courier|\bstore\b|delivery|ai coach|data en ai|clinical|resource coördinator|tactisch|operationeel|workday|afas|hcm|employee central|hr-it|hr it|hr tech|data consultant|cloud|implementat|payroll|resource manager|optimisation|workforce management|tenure-track|in-store|content development|curriculum|learning architect|fsq|supply chain operations|operations (coordinator|specialist|analyst)|^consultant$|^\(senior\) consultant$|^junior consultant$|carwash|teamleider|regisseur|integration', re.I)
INTERN = re.compile(r'\bintern\b|internship|(?<![-\w])stage(?![-\w])|stagiair|afstudeer|traineeship|\btrainee\b|mastership|werkstudent|working student|student|graduate program|bijbaan', re.I)
NL_TITLE = re.compile(r'adviseur|organisatie|medewerker|\buur\b|zoekt|ontwikkel|personeel|leiderschap|verander|opleid|\bmens\b|hr-(adviseur|businesspartner|consultant|manager|medewerker)|directeur|loondienst|gemeente|zorg|ervaren|coördinator|procesbegeleider|teamleider|vacature|programmamanager|competentie|talentmanager|publieke sector|strategie en|integraal|instroom|sociaal|onderzoek|datagedreven|leren|\bbij\b', re.I)

def area(l):
    for name, rx in [('The Hague area', r'hague|den haag|rijswijk|delft|leiden|zoetermeer|wassenaar|voorburg|leidschendam|nootdorp|westland|noordwijk|sassenheim|koudekerk|pijnacker'),
                     ('Rotterdam area', r'rotterdam|schiedam|capelle|dordrecht|gouda|europoort|nieuwerkerk|papendrecht|bleiswijk|waddinxveen|klaaswaal|barendrecht|vlaardingen'),
                     ('Amsterdam area', r'amsterdam|schiphol|hoofddorp|amstelveen|haarlem|diemen|westpoort|naarden|bussum|hilversum|almere|aalsmeer'),
                     ('Utrecht area', r'utrecht|nieuwegein|amersfoort|zeist|houten|maarssen|leusden|bunnik|doorn|woudenberg|bilthoven')]:
        if re.search(rx, l, re.I):
            return name
    if re.search(r'randstad|south holland|north holland|utrecht area|netherlands', l, re.I):
        return 'Randstad, city not given'
    return 'Elsewhere'

TAGS = [('Strategy', r'strateg'), ('Org development', r'organi[sz]ational development|organisatieontwikkeling|organisatieontwerp|\bod\b'),
        ('Change & transformation', r'change|transformation|transformatie|verander'), ('Workforce planning', r'workforce'),
        ('Talent & learning', r'talent|learning|l&d|development|ontwikkel'), ('Culture & wellbeing', r'culture|engagement|employee experience|wellbeing|well-being|mental'),
        ('Leadership', r'leadership|leiderschap'), ('Psychology', r'psycholog'), ('HR business partner', r'business partner|hrbp|people partner')]

def fit_score(t, desc, a):
    T, D = t.lower(), desc.lower()
    f = 0
    if re.search(r'strateg|organi[sz]ational development|organisatieontwikkeling|people strategy|workforce planning|future workforce', T): f += 3
    if re.search(r'transformation|transformatie|change|verander|organisatieadviseur|organisational|organization', T): f += 2
    if re.search(r'talent|learning|l&d|development|culture|leadership|leiderschap|performance|experience|partner|hrbp|people', T): f += 1
    if re.search(r'psycholog|mental', T): f += 2
    if len(re.findall('strateg', D)) >= 3: f += 1
    if re.search(r'psycholog|organi[sz]ational development', D): f += 1
    if a == 'The Hague area': f += 2
    return f

NLW = set('de het een en van je jij wij voor met zijn naar ons onze jouw werk bij die dat niet ook wat als heb hebt wordt binnen waar vacature'.split())
ENW = set('the and you we with for our to your are is will of in this role team'.split())
SOFT = re.compile(r'plus|advantage|nice to have|nice-to-have|bonus|prefer|asset|beneficial|desirable|helpful|appreciated|ideally|willing(ness)? to learn|learn(ing)? dutch|welcome|is an added', re.I)
HARD = re.compile(r'fluen|native|required|must|proficien|excellent|good command|strong command|business[- ]level|\bc1\b|\bc2\b|\bb2\b|working knowledge|dutch and english|english and dutch|dutch & english|speak|written and (verbal|spoken)|mastery|essential|mandatory|both|level of dutch|command of', re.I)
LANGW = re.compile(r'language|speak|fluen|native|proficien|command|written|spoken|verbal|level|communicat|skills', re.I)

def classify(desc):
    words = re.findall(r'[a-zà-ÿ]+', desc.lower())
    a = sum(w in NLW for w in words); b = sum(w in ENW for w in words)
    if a > b * 1.2 and a > 20:
        return 'nl', 'The vacancy is written in Dutch.'
    t = re.sub(r'\s+', ' ', desc)
    if re.search(r'dutch is not required|no dutch|dutch not required|not need(ed)? dutch|dutch is not a must|dutch is not necessary|dutch is not mandatory', t, re.I):
        return 'en', 'The ad says Dutch is not required.'
    sents = [x.strip() for x in re.split(r'(?<=[.;!?])\s+|\n|(?<=[a-z)])(?=[A-Z][a-z])', desc) if re.search(r'\bdutch\b|nederlands', x, re.I)]
    wins = [(x[:200], x[:180]) for x in sents]
    if not wins:
        return 'en', 'Written in English, with no mention of Dutch.'
    rel = [w for w in wins if LANGW.search(w[0])]
    if not rel:
        return 'en', 'Written in English. "Dutch" only appears as Dutch market or law, not as a language requirement.'
    quote = '… ' + ' … '.join(w[1] for w in rel[:2]) + ' …'
    strict = re.search(r'(fluen|proficien|excellent|native|command|communicat|speak|written|verbal)(?:(?!english)[^.]){0,60}\bdutch\b'
                       r'|(fluen|proficien|excellent|native|command|communicat|speak|written|verbal)[^.]{0,60}\b(english and dutch|english & dutch|english/dutch)\b'
                       r'|\bdutch( language| language skills| skills| proficiency)?\s+(is\s+)?(required|mandatory|essential|a must)', t, re.I)
    tail = t[strict.end():strict.end() + 30] if strict else ''
    if strict and not SOFT.search(tail) and not re.match(r'\s*(and/or|/|or)\b', tail, re.I):
        return 'nl', 'Asks for Dutch: ' + quote
    if any(SOFT.search(w[0]) for w in rel):
        return 'maybe', 'Dutch is a plus, not a must: ' + quote
    if any(HARD.search(w[0]) for w in rel):
        if re.search(r'dutch (and|/)or|or german|or french', quote, re.I):
            return 'maybe', 'Dutch or another language: ' + quote
        return 'nl', 'Asks for Dutch: ' + quote
    return 'maybe', 'Mentions Dutch without saying it is required: ' + quote

def num(s, k):
    s = s.replace('.', '').replace(',', '') if re.search(r'\d[.,]\d{3}', s) else s.replace(',', '.')
    v = float(s)
    return v * 1000 if k else v

def salary(desc):
    t = re.sub(r'\s+', ' ', desc)
    t = re.sub(r'(\d),(00|-)(?!\d)', r'\1', t)          # € 4.500,00 / € 4.500,-  ->  € 4.500
    rx = re.compile(r'(?:€|eur|euro)\s?(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s?(k)?\s*(?:-|–|tot|to|and|en)\s*(?:max\.?\s*)?(?:€|eur)?\s?(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s?(k)?(.{0,40})', re.I)
    for m in rx.finditer(t):
        lo, hi = num(m.group(1), m.group(2) or m.group(4)), num(m.group(3), m.group(4))
        if lo > hi or hi < 1000:
            continue
        ctx = (m.group(5) + ' ' + t[max(0, m.start()-40):m.start()]).lower()
        per = 'year' if (hi > 20000 or re.search(r'year|jaar|annual|annum|p\.a', ctx)) else 'month'
        if per == 'month' and hi > 15000:
            continue
        return f'€{lo:,.0f}–{hi:,.0f} per {per}'.replace(',', '.')
    m = re.search(r'(?:tot|up to|max(?:imaal)?)\.?\s?(?:max(?:imaal)?\.?\s?)?€\s?(\d{1,3}(?:[.,]\d{3})+)', t, re.I)
    if m:
        hi = num(m.group(1), None)
        if 1500 < hi < 15000:
            return f'up to €{hi:,.0f} per month'.replace(',', '.')
    m = re.search(r'\bschaal\s?(\d{1,2})\b', t, re.I)
    if m:
        return f'Dutch government pay scale {m.group(1)}'
    return ''

LIMITED = {'n': 0}   # consecutive rate-limit answers

def get(url):
    """One polite request. After a rate-limit answer, pause once and retry; give up after several in a row."""
    if LIMITED['n'] >= 1:
        return 429, ''
    for attempt in range(2):
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en-US,en;q=0.9'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                LIMITED['n'] = 0
                return r.status, r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            if e.code in (429, 999):
                LIMITED['n'] += 1
                if not LIMITED.get('waited'):
                    LIMITED['waited'] = True   # wait once, then give up for today
                    time.sleep(300)
                    LIMITED['n'] = 0
                    continue
                return 429, ''
            return e.code, ''
        except Exception:
            time.sleep(10)
    return 429, ''

def text(h):
    h = re.sub(r'<br\s*/?>|</(p|li|div|h\d)>', '\n', h, flags=re.I)
    return html.unescape(re.sub(r'<[^>]+>', ' ', h))

def search(cursor):
    found = {}
    combos = [(q, loc) for q in QUERIES for loc in LOCATIONS]
    done = 0
    for k in range(SEARCHES_PER_RUN):
        q, loc = combos[(cursor + k) % len(combos)]
        if True:
            url = f"{BASE}/seeMoreJobPostings/search?keywords={urllib.parse.quote(q)}&location={urllib.parse.quote(loc)}&distance=15&f_TPR=r604800&start=0"
            st, body = get(url); time.sleep(PAUSE)
            if st != 429:
                done += 1
            if st != 200:
                print('search', st, q, loc)
                if LIMITED['n']:
                    print('rate limited, stopping search early'); return found, done
                continue
            for li in re.split(r'<li>', body)[1:]:
                m = re.search(r'urn:li:jobPosting:(\d+)', li)
                if not m:
                    continue
                g = lambda rx: html.unescape(re.sub(r'<[^>]+>', '', (re.search(rx, li, re.S) or [None, ''])[1])).strip()
                found[m.group(1)] = dict(id=m.group(1), t=g(r'base-search-card__title[^>]*>(.*?)</h3>'),
                                         c=g(r'base-search-card__subtitle[^>]*>(.*?)</h4>'),
                                         l=g(r'job-search-card__location[^>]*>(.*?)</span>'),
                                         d=(re.search(r'datetime="([\d-]+)"', li) or [None, ''])[1])
    return found, done

def detail(job):
    st, body = get(f"{BASE}/jobPosting/{job['id']}")
    time.sleep(PAUSE)
    if st in (404, 410):
        return 'gone'
    if st != 200:
        return 'error'
    if re.search(r'No longer accepting applications|closed-job', body, re.I):
        return 'gone'
    m = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', body, re.S)
    desc = text(m.group(1)) if m else ''
    crit = dict(re.findall(r'description__job-criteria-subheader[^>]*>\s*(.*?)\s*</h3>\s*<span[^>]*>\s*(.*?)\s*</span>', body, re.S))
    comp = re.search(r'compensation__salary[^>]*>(.*?)<', body, re.S)
    return desc, crit, (html.unescape(comp.group(1)).strip() if comp else '')

def new_job(j, today):
    a = area(j['l'])
    nl = bool(NL_TITLE.search(j['t']))
    return dict(id=j['id'], t=j['t'], c=j['c'], l=j['l'].split(',')[0], d=j['d'], area=a,
                lang='nl' if nl else 'unk',
                why='The job title is in Dutch, so the work is probably in Dutch (not checked yet).' if nl else 'The full ad has not been checked for Dutch yet.',
                sen='', fit=fit_score(j['t'], '', a), tags=tags_for(j['t'], ''),
                u=f"https://www.linkedin.com/jobs/view/{j['id']}/", added=today)

def tags_for(title, desc):
    """Tags from the title first, then the ad, so the most telling ones survive the cap of four."""
    t, d = title.lower(), desc.lower()
    first = [n for n, rx in TAGS if re.search(rx, t)]
    rest = [n for n, rx in TAGS if n not in first and len(re.findall(rx, d)) >= 2]
    return (first + rest)[:4]

def dedupe(jobs):
    """Agencies repost the same vacancy; keep the newest per title and company."""
    best = {}
    for j in sorted(jobs.values(), key=lambda j: j.get('d') or '', reverse=True):
        best.setdefault((j['t'].strip().lower(), j['c'].strip().lower()), j)
    return {j['id']: j for j in best.values()}

def main():
    import analysis_rules
    today = dt.date.today().isoformat()
    data = json.loads(JOBS.read_text()) if JOBS.exists() else {'meta': {}, 'jobs': []}
    an = json.loads(ANALYSIS.read_text()) if ANALYSIS.exists() else {}
    jobs = {j['id']: j for j in data['jobs']}
    cutoff = (dt.date.today() - dt.timedelta(days=MAX_AGE_DAYS)).isoformat()
    for id_ in [i for i, j in jobs.items() if INTERN.search(j['t']) or (j.get('d') and j['d'] < cutoff) or j['area'] == 'Elsewhere']:
        jobs.pop(id_)

    # 1. Read ads first (unchecked first, then the ones checked longest ago, to catch closed vacancies).
    queue = sorted(jobs.values(), key=lambda j: (j.get('chk') is not None, j['lang'] != 'unk', j.get('chk') or ''))
    read = removed = 0
    for j in queue[:MAX_DETAILS]:
        r = detail(j)
        if r == 'error':
            print('rate limited, stopping ad reading early')
            break
        if r == 'gone':
            jobs.pop(j['id']); removed += 1; continue
        desc, crit, comp = r
        j['chk'] = today; read += 1
        if desc:
            j['lang'], j['why'] = classify(desc)
            j['sal'] = comp or salary(desc)
            j['fit'] = fit_score(j['t'], desc, j['area'])
            j['tags'] = tags_for(j['t'], desc)
        sen = crit.get('Seniority level', '')
        j['sen'] = '' if sen == 'Not Applicable' else sen
        if INTERN.search(sen):
            jobs.pop(j['id'])

    # 2. Then search for new vacancies, continuing where the previous run stopped.
    LIMITED.update(n=0, waited=False)
    added = 0
    cursor = data['meta'].get('cursor', 0)
    found, done = search(cursor)
    cursor = (cursor + done) % (len(QUERIES) * len(LOCATIONS))
    for id_, j in found.items():
        if id_ in jobs or not j['t'] or not INC.search(j['t']) or EXC.search(j['t']) or INTERN.search(j['t']):
            continue
        if area(j['l']) == 'Elsewhere':
            continue
        jobs[id_] = new_job(j, today)
        added += 1

    jobs = dedupe(jobs)
    an = {i: (a if not a.get('auto') else analysis_rules.analyse(jobs[i])) for i, a in an.items() if i in jobs}
    for j in jobs.values():
        an.setdefault(j['id'], analysis_rules.analyse(j))
    data['jobs'] = sorted(jobs.values(), key=lambda j: j.get('d') or '', reverse=True)
    data['meta'] = dict(updated=today, cursor=cursor, note='Updated daily from LinkedIn job search: vacancies posted within about 25 km (15 miles) of The Hague, Rotterdam, Amsterdam and Utrecht. Closed vacancies and ones older than 60 days drop off. The Dutch requirement and salary are read from each ad automatically, a few dozen ads a day, so always double-check the ad itself. Match notes are based on the job title.')
    JOBS.write_text(json.dumps(data, ensure_ascii=False))
    ANALYSIS.write_text(json.dumps(an, ensure_ascii=False))
    print(f'read {read}, removed {removed}, searched {done}, added {added}, total {len(jobs)}')

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).parent))
    main()
