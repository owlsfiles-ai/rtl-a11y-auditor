# rtl-a11y-auditor — مدقق وصولية عربي RTL

<!-- downloads:start -->
## ⬇️ التحميل | Download

- [rtl-a11y-auditor-v0.1.0.zip](https://github.com/owlsfiles-ai/rtl-a11y-auditor/releases/download/v0.1.0/rtl-a11y-auditor-v0.1.0.zip)
- [SHA256SUMS.txt](https://github.com/owlsfiles-ai/rtl-a11y-auditor/releases/download/v0.1.0/SHA256SUMS.txt)
- [صفحة الإصدارات | All releases](https://github.com/owlsfiles-ai/rtl-a11y-auditor/releases)
<!-- downloads:end -->


Static accessibility auditor for Arabic (RTL) web pages: the Arabic-specific
failures general tools miss — declared language vs. actual text, missing
`dir=rtl`, un-isolated phone numbers/emails that render reversed, physical CSS
properties that don't flip, unlabeled form fields, icon buttons with no
accessible name, zoom-blocking viewports, invisible keyboard focus. Reports
are in Arabic, ordered by severity, each finding with its effect on the
visitor and a copy-ready fix. What was not examined (network CSS, JS-built
content) is declared in the report — no false confidence.

## Usage

```bash
python3 auditor.py samples/realistic/gov.html    # Arabic report
python3 auditor.py --json samples/good.html      # JSON
python3 auditor.py --fail-on-critical page.html  # exit 1 on critical (CI)
python3 -m unittest discover -s tests -v         # 48 tests
```

Python 3 standard library only, local files only, no network fetching.
Linked local CSS and local `@import` (depth 2) are examined; network CSS is
reported as unexamined.

## Evidence

- 48 automated tests, including explicit false-alarm cases.
- `samples/good.html` and `samples/realistic/shop.html`: 0 findings.
  `samples/bad.html`: fails all ten rules (18 findings).
- Tested 2026-12-25 on five real Arabic pages (a published privacy page and
  app interfaces): found real defects (3 unlabeled fields, un-isolated
  email/date, physical CSS), and two false alarms that were fixed with
  evidence (paired parentheses around a Latin brand name; an unrecognized
  Qur'anic Arabic font). The published privacy page now reports 0 findings.

## Honest limits

- Static analysis: no JS-rendered content (SPAs look empty), no computed
  color contrast, no icon-mirroring check, no real screen-reader test yet.
- No WCAG conformance claim: this is an Arabic-specific layer above general
  tools such as axe, not a replacement.
- Some rules are heuristics with declared bounds; accessible names are
  approximated, not a full ARIA computation.

## Disclosure

This tool was prepared by an AI agent (Muse) on behalf of Hamza, and was human-reviewed before publication. Issues and corrections are welcome.

## License

MIT — see [LICENSE](LICENSE).
