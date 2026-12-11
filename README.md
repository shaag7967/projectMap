# Project map

Treemap heatmap of project progress: tile area = story points, colour = status
(green = done, blue = in progress, grey = to do). A burn-up chart forecasts the completion date
from sprint velocity, with a range. Selecting a sprint outlines its tasks on the full map;
a sprint overview shows done vs. planned story points per sprint.
Tasks without an epic form their own group.

![Project map with sample data: key figures and burn-up forecast at the top, treemap of all tasks grouped by epic below](docs/screenshot.png)

Requirements: Python 3.8 or later for the export (standard library only) and a current browser.
No build step; D3 and the fonts are bundled in `vendor/`, so the page loads nothing from other servers.

## Files

| Path | Purpose |
|---|---|
| `index.html` | the page; shows sample data when `data/project.json` is missing |
| `jira_export.py` | fetches tasks and sprints from Jira Cloud into `data/project.json` |
| `vendor/` | D3 v7.9.0 and the Inter / Space Grotesk fonts, with their licences |
| `docs/` | screenshot for this README |
| `data/` | generated, contains real Jira data; ignored by git |

## Fetching data from Jira Cloud

Create an API token at https://id.atlassian.com/manage-profile/security/api-tokens with
"Create API token" (not "with scopes": scoped tokens need a different API address).
`JIRA_EMAIL` is the email address you log in to Atlassian with. Treat the token like a password.

**Linux / macOS (bash, zsh)**
```bash
export JIRA_URL=https://company.atlassian.net
export JIRA_EMAIL=me@company.com
export JIRA_TOKEN=...
python3 jira_export.py --jql "project = KP AND fixVersion = '2.0'" --name "Customer Portal 2.0"
```

**Windows PowerShell**
```powershell
$env:JIRA_URL = "https://company.atlassian.net"
$env:JIRA_EMAIL = "me@company.com"
$env:JIRA_TOKEN = "..."
python jira_export.py --jql "project = KP AND fixVersion = '2.0'" --name "Customer Portal 2.0"
```

**Windows Command Prompt (cmd)**
```bat
set JIRA_URL=https://company.atlassian.net
set JIRA_EMAIL=me@company.com
set JIRA_TOKEN=...
python jira_export.py --jql "project = KP AND fixVersion = '2.0'" --name "Customer Portal 2.0"
```

Put the whole JQL in double quotes and use single quotes for values inside it (JQL accepts both).
That works the same in bash, PowerShell and cmd.

The story point and sprint fields are detected automatically. Options:
- `--sp-field` / `--sprint-field customfield_XXXXX`: only needed if automatic detection fails
- `--velocity-sprints 3`: closed sprints averaged for the velocity
- `--range-sprints 8`: closed sprints the forecast range is taken from (default: 8, or twice the velocity sprints if that is more)

Writes `data/project.json`. Best run daily via cron or CI.

## Sprint logic

- A task belongs to every sprint it was in. It counts as done only in the last one.
- Highlighting a sprint outlines its tasks; a dashed outline means the task continued in a later sprint.
- Velocity = average story points done in the last N closed sprints (default 3, `--velocity-sprints`).
- Forecast = story points not yet finished ÷ velocity (tasks in progress count as open, consistent with the velocity), rounded up to whole sprints, counted from the end of the active sprint.
- Range = the same calculation with the average of the best N and of the worst N of the last M closed sprints
  (default M = 8, `--range-sprints`).
- To try other values without exporting again, add them to the address: `index.html?velocity=5&range=10`.
  The page then says so in the line below the map.
- The forecast always covers the whole project and team.

## Viewing

```bash
python3 -m http.server 8000   # then open http://localhost:8000
```

Without `data/project.json` the page shows sample data. To publish, put the folder
(index.html, vendor/ and data/) on any static web server (GitHub Pages, nginx, …).
Keep in mind that `data/project.json` contains task titles and names: only publish it where
everyone with access may see the Jira project.

## License

MIT, see [LICENSE](LICENSE). Bundled third-party files: D3 (ISC licence,
`vendor/LICENSE-d3.txt`), Inter and Space Grotesk (SIL Open Font License 1.1, `vendor/fonts/OFL-*.txt`).
