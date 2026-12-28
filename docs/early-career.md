---
layout: default
title: Tailor Career Opportunities to an Audience
---

# Tailor career opportunities to an audience

The built-in `early-career-opportunities` profile evaluates actionable opportunities
for students and early-career readers generally. A high general score is not a
claim that any particular reader qualifies. School location requirements, job
location, degree level, graduation date, and work authorization are different facts.

## Example: students studying in mainland China, Hong Kong, or Macao

This is one example audience, not the assumed demographics of Horizon users.
It includes students regardless of nationality and does not presume work
authorization. Prioritize internships, graduate programmes and other concrete
early-career opportunities relevant to the audience.

Use the existing [custom profile workflow](profiles.md#try-a-different-reading-style):
copy the four files in `profiles/early-career-opportunities/` to
`profiles/early-career-cn-hk-mo/`, change the copied profile JSON's ID to
`early-career-cn-hk-mo` and name to `Early Career (CN/HK/Macao)`.
Change its localized display name as well. This local copy is explicitly
routed to a source; it is not a new built-in profile. Local profiles also join unrestricted automatic routing; pin unrelated sources to their usual profiles or use a candidate list to avoid routing them to this audience-specific copy.

Append the following to the copied `analysis.md`. These explicit audience
rules override only the general score for audience relevance, not evidence rules.

```text
Target audience: undergraduate and postgraduate students currently enrolled
at universities in mainland China, Hong Kong or Macao, and recent graduates
of those institutions. Prefer opportunities in those locations and genuinely
international opportunities open to this audience.

Assess audience fit separately from the general quality of an opportunity.
If an explicit hard requirement excludes the entire audience (for example,
current enrolment at a Canadian university only), score 0–2 regardless of
the employer or job quality, and identify the conflict. Do not interpret a job
located in Canada as a Canadian-university requirement. Do not assert that
a Chinese-speaking person studies in China.

If the location, degree, graduation date, or work authorization materially
conflicts within the source, or a known restrictive condition cannot be
resolved, cap the score at 6 and name the uncertainty. A missing requirement
is not proof of eligibility or of exclusion. Where there is a concrete
opportunity with no explicit conflict for this audience, retain the general
quality score, label unspecified school-region or work-authorization conditions
as unknown, and require readers to verify them. Remote does not mean worldwide.
Never claim a particular reader is eligible or assume citizenship or work rights.
A recently edited, old listing is not necessarily a new opening; flag stale
original dates when actionable status is unclear. Separate deadlines,
publication and update dates, and programme start dates.
```

Append this to the copied `enrichment.md`:

```text
Lead the eligibility block with audience fit: explicit conflict, potentially
relevant with conditions, or unresolved. State the evidence for that label.
Keep study-region requirements separate from office location and visa/work
authorization. If the employer requires a specific degree or graduation year,
surface that requirement; no match to an individual's eligibility is assumed.
```

Merge this example into your local `config.json`. It deliberately leaves
Ashby's employment types unrestricted: a real internship may be classified
as FullTime. Edit keywords, boards and the profile's target audience to match
your needs. Location keywords are optional candidate filters, not admission
rules. Add other destinations, or omit location filtering to include
international and remote opportunities; always check their actual restrictions.

```json
{
  "sources": {
    "ashby": [
      {
        "board": "thatgamecompany",
        "location_keywords": ["Shanghai", "Hong Kong", "Macao", "Macau", "Beijing", "Shenzhen", "China", "Remote"],
        "title_keywords": ["intern", "graduate", "实习", "校招"],
        "profile": "early-career-cn-hk-mo"
      }
    ],
    "greenhouse": [
      {
        "board": "schonfeld",
        "location_keywords": ["Hong Kong"],
        "title_keywords": ["intern", "graduate"],
        "profile": "early-career-cn-hk-mo"
      },
      {
        "board": "landor",
        "location_keywords": ["Shanghai"],
        "title_keywords": ["intern", "graduate"],
        "profile": "early-career-cn-hk-mo"
      }
    ]
  },
  "processing": {
    "profile_settings": {
      "early-career-cn-hk-mo": {
        "threshold": 7.0
      }
    }
  }
}
```

The threshold drops explicit conflicts when the model follows the scoring
rubric. It is not a deterministic eligibility checker. To audit output,
include a high-quality vacancy limited to Canadian-university students,
a region-relevant role with degree requirements, and a remote role restricted
to another country. Check that the first and third are not recommended to this
audience and unknowns remain unknown. Verified location, publication dates and
original eligibility facts should be shown separately. No vacancy counts or
availability are guaranteed; always confirm with the employer.
