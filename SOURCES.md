# YupHired job sources (updated 2026-11-29)

Rule: use only free sources whose terms allow showing listings on a third-party job board with
attribution and a link back. Skip anything that forbids republishing or needs a paid licence.

## Added (live, no key)
| Source | Type | Coverage | Notes |
|---|---|---|---|
| Himalayas API | Remote | Remote roles open to US applicants (all states/territories) | Official API; keep applicationLink unchanged; no passing listings to other boards |
| Jobicy API | Remote | Remote, geo=usa | Official API; infrequent polling |
| Remote OK API | Remote | Remote | Link back to Remote OK; no logo |
| Remotive API | Remote | Remote | Max 4 fetches/day; attribution |
| Jooble REST API (key in Fly secret JOOBLE_API_KEY) | On-site + some remote | Searches each of the 56 places plus 4 national searches; shows 'via Jooble' + original board; links only to the Jooble link; short excerpt only; pay only when Jooble gives it; noindex,follow, no JobPosting; max 80 requests/rolling 24h (key limit 100/day), results cached in /data/jooble_state.json |
| NYC Jobs Postings (NYC Open Data, dataset kpav-sd4t) | On-site | New York, NY (city government jobs, pay on every listing) | Public open data, free reuse under NYC Open Data terms; links to cityjobs.nyc.gov |

## Needs Michael's free sign-up (biggest gains for on-site jobs in every state + PR/territories)
| Source | Coverage | Sign-up | Then |
|---|---|---|---|
| USAJOBS API (federal) | On-site federal jobs in all 50 states, DC, PR, Guam, USVI, AS, MP; pay on every listing | https://developer.usajobs.gov/apirequest/ (needs his name, email, real phone) | `fly secrets set USAJOBS_API_KEY=... USAJOBS_EMAIL=... --app yuphired`; code already queries nationwide + AK/HI/PR/territories |
| CareerOneStop Web API (US Dept. of Labor) | Jobs from the National Labor Exchange, all states | https://www.careeronestop.org/Developers/WebAPI/registration.aspx | Review its terms for public display; then key goes into Fly secrets |
| Careerjet Publisher API | On-site jobs nationwide | https://www.careerjet.com/partners/ (free publisher account) | Built for third-party sites (links back to Careerjet) |

## Rejected
| Source | Why |
|---|---|
| GovernmentJobs.com / NEOGOV agency RSS feeds (most state, county and city government jobs) | Terms of Use expressly prohibit republishing, public display and automated access, including public career pages |
| Adzuna API | Commercial licence required after 14-day trial |
| The Muse public API | Endpoint retired (returns 404) |
| Arbeitnow API | Mostly EU listings |
| Indeed / ZipRecruiter / LinkedIn / Glassdoor | No open feed; terms forbid scraping; publisher programs closed or paid |
| State workforce job banks (e.g., WorkInTexas, CalJOBS and other state job banks) | No public API/feed licensed for third-party display; their jobs reach CareerOneStop/NLx (see sign-up list) |

## Gray: possible with Michael's (or a lawyer's) OK
| Source | Note |
|---|---|
| Employer ATS public job-board APIs (Greenhouse, Lever, Ashby, SmartRecruiters, Workable) | Keyless public JSON of each employer's own openings with exact city/state, built for publishing jobs. The terms don't clearly grant permission to third-party aggregators, so these weren't added. They would add on-site jobs in most states. |

## Coverage today
On-site listings come only from New York (NYC Jobs). For every other state, D.C., Puerto Rico and the territories, the site shows only remote (US) roles, labeled "Remote (US)", until USAJOBS or the sign-up sources are added.

## Search visibility / Google for Jobs (Dec 7, 2026)
**JobPosting structured data is used ONLY on pages for single jobs posted directly on YupHired** (`/jobs/yh-<id>-<slug>`,
rendered by `employers.job_page`). It is never added to aggregated listings, list pages, state pages or job-type pages.

Why aggregated listings get no JobPosting markup (conservative decision):
- Remotive's API terms: "Please do not submit Remotive jobs to third party websites, including ... Google Jobs".
- Himalayas' API docs: "Do not pass them on to ... Google Jobs or LinkedIn Jobs, including through feeds or JobPosting structured data."
- Remote OK / Jobicy / USAJOBS / NYC Jobs: terms ask for attribution and a link back (Remote OK wants a followed link); none grants
  Google-for-Jobs syndication. Their feeds only give a short summary, and Google's policy rejects incomplete job descriptions and
  jobs posted without the employer's authorization.
- Result: aggregated job pages (`job.html?id=...`) are `noindex,follow`, carry no JobPosting, and are not in sitemap.xml. They stay
  crawlable so link equity flows; the state and job-type landing pages list them with links to the original source.
- Revisit: if a source grants written permission (or a paid/partner feed allows it), add markup for that source only.

Expired direct jobs: `closes_at` in the past -> page returns 404 + noindex with no markup, and the job leaves sitemap.xml.

Landing pages: `seo_pages.py` writes /jobs-in/<place>/ (56 places) and /job-types/<type>/ pages plus two hubs at startup and
after every refresh_jobs.py run (and ~5 s after a direct job goes live or closes). A page with no jobs is noindex (places: no
on-site job in that place; job types: fewer than 3). IndexNow (key file /178ed3fd3b025a399985bd91269bbf93.txt) is pinged for new or changed URLs.

## Source review and feed balance (Dec 13, 2026)

Terms were read on Dec 13, 2026. Nothing below was signed up for, keyed or paid for.

| Source | Decision | Why |
| --- | --- | --- |
| NYC Jobs (NYC Open Data, dataset kpav-sd4t) | **In use, raised** | Public NYC Open Data, free reuse. Fetch limit raised 200 -> 600 (about 560 live External postings) so the NYC page has real listings; kept link to cityjobs.nyc.gov to apply and the "NYC Jobs (NYC Open Data)" credit. Agency names are title-cased (`nice_agency`). |
| Arbeitnow API | **Rejected** | Germany/EU jobs (0 US postings in the first 300). API terms: "For commercial use, please get in touch and propose a monthly fee in EUR"; link back required. |
| The Muse public API | **Rejected** | API Terms of Use require registering an app with a Muse account (we do not create accounts) and bar replicating The Muse's service or cloning Muse Content; the Muse site terms bar commercial use of Muse content without written permission. |
| We Work Remotely RSS/API | **Rejected** | API terms: do not use the data to build "a job advertising or job search service" or anything that replicates WWR. |
| Working Nomads exposed_jobs feed | **Rejected** | Undocumented feed with no reuse licence; its terms of service grant none. |
| Adzuna | **Needs Michael** | Needs a free app_id/app_key (sign-up). Adzuna's API is a trial for commercial use and needs a written licence afterwards, so it stays off until Michael decides. The code path (`fetch_adzuna`) is ready and stays dormant without keys. |
| Greenhouse / Lever / Ashby public job-board APIs | **Not added** | Keyless and documented, but documented as the employer's own job-board feed for building the employer's careers page. None grants a third party the right to republish an employer's postings. Needs each employer's OK; Michael item (pick employers who agree, then add their board tokens). |
| State workforce feeds / other city open data | **None usable** | Searched the Socrata open-data catalog (Chicago, LA, Seattle, Austin, SF, WA, NY, PA, NJ, TX and others): the only live, current job-postings dataset is NYC Jobs. Missouri state jobs (2022) and Montgomery County MD (2024) are stale. |
| Remotive, Himalayas | **Kept, flagged** | Already in the feed; their API terms discourage passing listings to other job sites (see the Dec 7 section). Michael/lawyer decision if they should be dropped. |

Feed rebalance (`refresh_jobs.py`, 500 jobs): 3 on-site jobs reserved for each of the 56 places, then 5 per city page (`cities.py`), then
per-source quotas (NYC Jobs 80, Himalayas 95, Jobicy 60, Remote OK 40, Remotive 20, Adzuna 40 if keyed), then leftover slots round-robin
across the non-USAJOBS sources; USAJOBS is capped at 40% of the feed (it was 65%).

City landing pages: `/jobs-in/<city>/` for New York City, Philadelphia, Pittsburgh, Newark, Seattle, Louisville, Lexington, Birmingham, Huntsville,
Montgomery, Cheyenne, Los Angeles, San Diego, Chicago, Houston and Atlanta. A city page is indexable (and in sitemap.xml) only with at least 3 live on-site jobs.
