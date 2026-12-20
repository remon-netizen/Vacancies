"""Generic, role-based match notes per vacancy.

Deliberately contains no personal details: it describes what each kind of role
usually asks for, so it is safe to publish.
"""
import re

A = [
 (r'chief|director|\bvp\b|head of|directeur', 'Stretch',
  'Draws on business partnering, organisation design and people-process experience.',
  'Usually wants 10+ years leading HR across a large or multi-country organisation, with an HR team reporting to you.',
  'Apply only if the ad stresses a small or scaling company, and lead with company-wide change you helped deliver.'),
 (r'senior.*(business partner|hrbp|people partner)|business partner.*senior', 'Good',
  'Core HRBP work: advising leaders on workforce planning, performance and restructuring.',
  'Senior HRBP ads often expect 5 to 8 years in a dedicated HRBP title at a larger company.',
  'Count all your people-leadership years, and frame building HR processes from scratch as a strength.'),
 (r'business partner|hrbp|people partner|hr partner|people & culture', 'Strong',
  'Business partnering with leaders, workforce planning, performance coaching and change.',
  'Larger organisations may expect experience with mature HR processes, HRIS rollouts or labour-law cases.',
  'Lead with a concrete restructuring or process you built, and show evidence-based thinking.'),
 (r'organi[sz]ational development|\bod\b|organisatieontwikkeling|organisatieadviseur|organisational transformation|org.*design', 'Strong',
  'Organisational development and redesign, where a work and organisational psychology background is a direct fit.',
  'Large organisations often want experience running programmes across many teams, or facilitation and coaching credentials.',
  'Pitch yourself as someone who combines psychology with hands-on restructuring.'),
 (r'people strategy|hr transformation|transformation|change|verander', 'Good',
  'Change and people-strategy work that rewards psychology training, data skills and hands-on restructuring.',
  'Consultancies expect client-facing experience and hire at a set level. Consultant or Senior Consultant is more realistic than Manager.',
  'Present stakeholder management and proposal work as consulting skills.'),
 (r'strateg|workforce planning|future workforce', 'Good',
  'Strategic HR and workforce planning: promotions, mobility, role design and people data.',
  'Large-scale workforce planning leans on data modelling and scenario planning.',
  'Bring examples of people-data analysis and dashboards.'),
 (r'talent|learning|l&d|training|development|capability|career', 'Good',
  'Talent and learning work: onboarding, ramp-up programmes, coaching and training material.',
  'Specialist L&D roles may ask for instructional design or LMS experience.',
  'Show one programme you designed as a short case study with its results.'),
 (r'analytics|data analyst', 'Good',
  'People-data work: dashboards, programme analysis and research methods.',
  'Analytics roles may expect SQL, Python or BI tools beyond Excel.',
  'Put any SQL or BI tool experience first.'),
 (r'mental|psycholog', 'Strong',
  'Work psychology and wellbeing, which is the academic field itself.',
  'Research or consultancy roles may want publications or experience running studies with organisations.',
  'Lead with your academic work, then add practical HR experience.'),
 (r'operations|people ops|hr manager|human resources manager|manager hr|people lead|head of people', 'Good',
  'HR operations and people management: the full employee lifecycle, processes and policies.',
  'Often expects solid Dutch labour-law knowledge (sick leave, dismissal procedures, CAOs).',
  'Stress end-to-end ownership and processes you set up yourself.'),
 (r'advisor|adviseur|advisor|generalist|specialist|officer|consultant', 'Good',
  'Generalist HR advice across the employee lifecycle.',
  'Advisor roles in the Netherlands often expect solid Dutch labour law.',
  'Stress hands-on, end-to-end ownership.'),
]


def analyse(j):
    t = j['t'].lower()
    for rx, lvl, fit, gap, pitch in A:
        if re.search(rx, t):
            break
    else:
        lvl, fit, gap, pitch = A[-1][1:]
    if re.search(r'\b(junior|medior)\b', t) and not re.search(r'senior', t) and lvl != 'Strong':
        lvl = 'Strong'
    if re.search(r'tenure|assistant professor|postdoc', t):
        lvl, fit, gap, pitch = 'Stretch', 'Research-oriented role.', 'Academic roles usually require a PhD.', 'Only if you are considering a PhD route.'
    if j.get('lang') == 'nl':
        gap += ' The job needs Dutch, so save it for when your Dutch is at work level.'
    return dict(m=lvl, fit=fit, gap=gap, pitch=pitch, auto=True)
