# HR strategy vacancy finder

A static page listing current HR strategy, people and organisational development vacancies around The Hague, Rotterdam, Amsterdam and Utrecht, sorted into tabs by how much Dutch each job needs.

- `index.html`: the page (filters, tabs, salary, save/hide stored in your browser)
- `jobs.json`: the vacancy data
- `analysis.json`: generic, title-based match notes per vacancy (no personal data)
- `scripts/update.py`: the daily update, run by `.github/workflows/update.yml` every morning. It reads a few dozen ads (Dutch requirement, salary, closed or not), then searches LinkedIn for new vacancies, and stops early when LinkedIn rate-limits it. Internships and traineeships are skipped.
- `.github/workflows/pages.yml`: deploys the site after each update.

The update can also be started by hand from the Actions tab ("Daily vacancy update" → Run workflow).
