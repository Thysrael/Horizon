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
Update the localized display names to match the new audience, or remove the language-specific overrides to use the new default name. This local copy is explicitly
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

For any supported source that actually provides career opportunities, set its `profile` to `early-career-cn-hk-mo`. For example, a publicly offered employer RSS feed can be routed to this profile if the feed carries vacancy information. Do not assume an employer offers such a feed. Set the local threshold in `processing.profile_settings`; verify missing restrictions on the original application page.
