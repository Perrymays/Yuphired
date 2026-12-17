/* YupHired Resume Match — browser-side keyword coverage against a job posting.
   Deterministic and rule-based. No network calls; resources are loaded by the page. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.YupHiredMatch = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var REQ_WEIGHT = 3;
  var PREF_WEIGHT = 1;

  var resources = { skills: [], words: null, typos: {} };

  function setResources(r) {
    if (r.skills) resources.skills = r.skills;
    if (r.words) resources.words = r.words instanceof Set ? r.words : new Set(r.words);
    if (r.typos) resources.typos = r.typos;
  }

  var SYN = {
    js: "javascript", javascript: "javascript",
    ts: "typescript", typescript: "typescript",
    k8s: "kubernetes", kubernetes: "kubernetes",
    gcp: "googlecloud",
    aws: "aws",
    rn: "nurs",
    bsn: "nurs",
    managed: "manage", managing: "manage", management: "manage",
    manager: "manage", managers: "manage", mgr: "manage",
    developed: "develop", developing: "develop", development: "develop",
    developer: "develop", developers: "develop",
    analyzed: "analyze", analysing: "analyze", analysis: "analyze",
    analyst: "analyze", analysts: "analyze", analytical: "analyze",
    selling: "sale", sales: "sale", sold: "sale", sell: "sale",
    nursing: "nurs", nurse: "nurs", nurses: "nurs",
    taught: "teach", teaching: "teach", teacher: "teach",
    led: "lead", leading: "lead", leader: "lead", leadership: "lead",
    wrote: "write", writing: "write", writer: "write",
    communication: "communic", communications: "communic", communicating: "communic",
    collaborated: "collabor", collaboration: "collabor", collaborating: "collabor",
    presented: "present", presenting: "present", presentation: "present", presentations: "present",
    implemented: "implement", implementing: "implement", implementation: "implement",
    organized: "organ", organizing: "organ", organization: "organ", organisational: "organ",
    operated: "operat", operating: "operat", operations: "operat", operation: "operat",
    hired: "hire", hiring: "hire",
    trained: "train", training: "train",
    certified: "certif", certification: "certif", certificate: "certif", certifications: "certif",
    bachelor: "bachelor", bachelors: "bachelor",
    master: "master", masters: "master",
    forecast: "forecast", forecasting: "forecast", forecasts: "forecast",
    budgeted: "budget", budgeting: "budget", budgets: "budget",
    reconciled: "reconcil", reconciliation: "reconcil",
    prospected: "prospect", prospecting: "prospect",
    negotiated: "negoti", negotiation: "negoti", negotiating: "negoti",
    mentored: "mentor", mentoring: "mentor", mentorship: "mentor",
    designed: "design", designing: "design", designer: "design",
    engineered: "engin", engineering: "engin", engineer: "engin",
    programmed: "program", programming: "program", programmer: "program",
    tested: "test", testing: "test",
    researched: "research", researching: "research",
    marketed: "market", marketing: "market",
    accounted: "account", accounting: "account",
    supported: "support", supporting: "support",
    administered: "admin", administration: "admin", administrative: "admin",
    documented: "document", documentation: "document",
    compliant: "complian", compliance: "complian",
    improved: "improv", improving: "improv", improvement: "improv",
    increased: "increas", increasing: "increas",
    reduced: "reduc", reducing: "reduc",
    created: "creat", creating: "creat",
    built: "build", building: "build",
    used: "use", using: "use",
    experience: "experi", experienced: "experi",
    skill: "skill", skills: "skill", skilled: "skill"
  };

  var STOP = new Set(("a an the and or of to for in on at by with from as is are was were be been being it its this that those these their your our his her they them we you i not no nor so if then than into over under about after before between among during without within per via also more most other such any all both each few many much some only own same than too very can will just should now also including include includes included using use used via across through per etc including able ability strong strongly excellent proven demonstrate demonstrated demonstrating track record years year yrs including including well various multiple including position role job posting candidate company team teams work works working worker including opportunity opportunities including").split(/\s+/));

  var WEAK = new Set([
    "experience", "experiences", "skill", "skills", "knowledge", "familiarity", "understanding",
    "ability", "abilities", "responsibility", "responsibilities", "duty", "duties",
    "requirement", "requirements", "qualification", "qualifications", "preferred", "required",
    "minimum", "essential", "bonus", "plus", "pluses", "ideal", "ideally", "desired",
    "candidate", "candidates", "applicant", "applicants", "employee", "employees",
    "company", "organization", "organisation", "role", "roles", "job", "jobs", "position", "positions",
    "description", "posting", "about", "overview", "mission", "who", "what", "how",
    "environment", "culture", "value", "values", "benefit", "benefits", "perk", "perks",
    "salary", "compensation", "equal", "opportunity", "employer", "status", "gender",
    "race", "religion", "disability", "veteran", "eoe", "eeo", "affirmative",
    "please", "apply", "click", "visit", "website", "email", "phone",
    "day", "days", "week", "weeks", "month", "months", "year", "years", "time",
    "new", "high", "low", "good", "great", "best", "key", "core", "main",
    "related", "relevant", "similar", "including", "include", "etc",
    "must", "have", "has", "had", "will", "would", "can", "need", "needs", "needed",
    "looking", "join", "joining", "work", "works", "working", "worked",
    "people", "person", "someone", "everyone", "anyone",
    "field", "area", "areas", "level", "type", "types", "part", "parts"
  ]);

  function stripHtml(html) {
    if (!html) return "";
    var t = String(html);
    t = t.replace(/<script[\s\S]*?<\/script>/gi, " ");
    t = t.replace(/<style[\s\S]*?<\/style>/gi, " ");
    t = t.replace(/<(br|\/p|\/div|\/h[1-6]|\/li|\/tr|\/dt|\/dd)\b[^>]*>/gi, "\n");
    t = t.replace(/<li\b[^>]*>/gi, "\n• ");
    t = t.replace(/<p\b[^>]*>/gi, "\n");
    t = t.replace(/<h[1-6]\b[^>]*>/gi, "\n");
    t = t.replace(/<[^>]+>/g, " ");
    t = t.replace(/&nbsp;/gi, " ");
    t = t.replace(/&amp;/gi, "&");
    t = t.replace(/&lt;/gi, "<");
    t = t.replace(/&gt;/gi, ">");
    t = t.replace(/&quot;/gi, "\"");
    t = t.replace(/&#39;|&apos;/gi, "'");
    t = t.replace(/&#(\d+);/g, function (_, n) { return String.fromCharCode(Number(n)); });
    t = t.replace(/\u00a0/g, " ");
    t = t.replace(/[ \t]+\n/g, "\n");
    t = t.replace(/\n{3,}/g, "\n\n");
    t = t.replace(/[ \t]{2,}/g, " ");
    return t.trim();
  }

  function normalizeSpace(s) {
    return String(s || "").replace(/\s+/g, " ").trim();
  }

  function stem(w) {
    w = String(w || "").toLowerCase();
    if (!w) return w;
    if (SYN[w]) return SYN[w];
    if (w.length <= 3) return w;
    if (/(ational|ization|isation)$/.test(w) && w.length > 9) return w.replace(/(ational|ization|isation)$/, "");
    if (/iness$/.test(w) && w.length > 7) return w.slice(0, -5);
    if (/(ement|ment)$/.test(w) && w.length > 7) return w.replace(/(ement|ment)$/, "");
    if (/(tion|sion)$/.test(w) && w.length > 6) return w.slice(0, -3);
    if (/ies$/.test(w) && w.length > 5) return w.slice(0, -3) + "y";
    if (/ing$/.test(w) && w.length > 5) {
      var b = w.slice(0, -3);
      if (/[aeiou]/.test(b)) return b;
    }
    if (/ers$/.test(w) && w.length > 5) return w.slice(0, -1);
    if (/ed$/.test(w) && w.length > 4) {
      var b2 = w.slice(0, -2);
      if (/[aeiou]/.test(b2)) return b2;
    }
    if (/es$/.test(w) && w.length > 4 && !/(ss|us|is)$/.test(w)) return w.slice(0, -2);
    if (/s$/.test(w) && w.length > 3 && !/(ss|us|is)$/.test(w)) return w.slice(0, -1);
    return w;
  }

  function tokens(text) {
    return String(text || "").toLowerCase().split(/[^a-z0-9+#./]+/).filter(Boolean);
  }

  function stemmedTokens(text) {
    return tokens(text).map(stem).filter(function (w) { return w && w.length > 1 && !STOP.has(w); });
  }

  function wordBoundaryPhrase(hay, phrase) {
    var p = phrase.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "[\\s\\-/]+");
    var re = new RegExp("(^|[^a-z0-9])" + p + "([^a-z0-9]|$)", "i");
    return re.test(hay);
  }

  function sentences(text) {
    return String(text || "").split(/(?:\n+|•|;|(?<=[a-z0-9])\.(?:\s|$))/).map(normalizeSpace).filter(Boolean);
  }

  /* ---- section detection ---- */
  var PREF_HEAD = [
    "preferred qualifications", "preferred qualification", "preferred skills",
    "preferred experience", "preferred skills and experience", "preferred",
    "nice to have", "nice-to-have", "nice to haves", "nice-to-haves",
    "bonus points", "bonus skills", "bonus", "pluses", "a plus",
    "desired qualifications", "desired skills", "desired experience", "desired",
    "additional qualifications", "additional skills", "advantageous",
    "what would be nice", "ideally", "we would love"
  ];
  var REQ_HEAD = [
    "required qualifications", "required qualification", "required skills",
    "required experience", "required skills and experience", "required",
    "requirements", "requirement", "must have", "must-have", "must haves", "must-haves",
    "minimum qualifications", "minimum requirements", "minimum qualification",
    "basic qualifications", "basic requirements",
    "essential qualifications", "essential skills", "essential requirements",
    "what you'll need", "what you will need", "what you need",
    "you must have", "you must", "we require", "what we're looking for",
    "what we are looking for", "we're looking for", "we are looking for",
    "qualifications", "qualification"
  ];
  var SKIP_HEAD = [
    "benefits", "what we offer", "what you'll get", "perks", "compensation", "salary",
    "equal opportunity", "eeo", "eoe", "diversity", "how to apply", "to apply",
    "about us", "about the company", "who we are", "our mission", "our values",
    "legal", "privacy", "benefits and perks", "why join", "about the team"
  ];

  function normHead(s) {
    return String(s || "").toLowerCase().replace(/&amp;/g, "and").replace(/[^a-z0-9 +']/g, " ").replace(/\s+/g, " ").trim();
  }

  function matchHeadList(n, list) {
    for (var i = 0; i < list.length; i++) {
      if (n === list[i] || n === list[i] + ":" ) return true;
      // allow short prefix like "required skills (must)"
      if (n.length <= 70 && (n.indexOf(list[i]) === 0 || list[i].indexOf(n) === 0 && n.length >= 8)) return true;
    }
    return false;
  }

  function headingKind(line) {
    var raw = String(line || "").trim();
    if (!raw) return null;
    var cut = raw.replace(/[:\-–—\s]+$/, "").trim();
    if (cut.length > 80) return null;
    var n = normHead(cut);
    if (!n) return null;
    if (matchHeadList(n, PREF_HEAD)) return "preferred";
    if (matchHeadList(n, REQ_HEAD)) return "required";
    if (matchHeadList(n, SKIP_HEAD)) return "skip";
    // ALL CAPS or Title-like short labels already covered by lists; "EXPERIENCE/QUALIFICATIONS"
    if (/qualification/.test(n) && !/preferred|desired|nice/.test(n)) return "required";
    return null;
  }

  function stripInlineTag(line) {
    return line.replace(/\(\s*(required|preferred|desired|bonus|nice\s*to\s*have)\s*\)/ig, "").replace(/\s+/g, " ").trim();
  }

  function splitSections(text) {
    var lines = String(text || "").replace(/\r/g, "").split("\n");
    var current = "other";
    var buckets = { required: [], preferred: [], other: [], skip: [] };
    var foundReq = false, foundPref = false;

    for (var i = 0; i < lines.length; i++) {
      var t = lines[i].replace(/[ \t]+/g, " ").trim();
      if (!t) continue;

      var inlineReq = /\(\s*required\s*\)/i.test(t) || /\brequired\s*$/i.test(t);
      var inlinePref = /\(\s*(preferred|desired|bonus|nice\s*to\s*have)\s*\)/i.test(t);
      if (inlineReq && !headingKind(t)) {
        buckets.required.push(stripInlineTag(t));
        foundReq = true;
        continue;
      }
      if (inlinePref && !headingKind(t)) {
        buckets.preferred.push(stripInlineTag(t));
        foundPref = true;
        continue;
      }

      var kind = headingKind(t);
      if (kind) {
        current = kind;
        if (kind === "required") foundReq = true;
        if (kind === "preferred") foundPref = true;
        continue;
      }
      buckets[current] ? buckets[current].push(t) : buckets.other.push(t);
    }

    var hasSections = foundReq || foundPref;
    return {
      buckets: buckets,
      foundReq: foundReq,
      foundPref: foundPref,
      usedFallback: !hasSections
    };
  }

  /* ---- keyword extraction ---- */
  function buildSkillIndex() {
    var items = resources.skills || [];
    // sort aliases by length desc so "project management" wins over "project"
    var aliasList = [];
    for (var i = 0; i < items.length; i++) {
      var sk = items[i];
      var aliases = sk.aliases || [sk.label || sk.id];
      for (var j = 0; j < aliases.length; j++) {
        aliasList.push({
          alias: aliases[j].toLowerCase(),
          id: sk.id || (sk.label || "").toLowerCase(),
          label: sk.label || sk.id
        });
      }
    }
    aliasList.sort(function (a, b) { return b.alias.length - a.alias.length; });
    return aliasList;
  }

  function findDictionarySkills(sectionText, aliasList) {
    var hay = " " + sectionText.toLowerCase().replace(/[_/]/g, " ") + " ";
    var found = [];
    var usedSpans = [];
    function overlaps(start, end) {
      for (var i = 0; i < usedSpans.length; i++) {
        if (start < usedSpans[i][1] && end > usedSpans[i][0]) return true;
      }
      return false;
    }
    for (var i = 0; i < aliasList.length; i++) {
      var a = aliasList[i];
      if (!a.alias || a.alias.length < 2) continue;
      if (STOP.has(a.alias) || WEAK.has(a.alias)) continue;
      // escape
      var p = a.alias.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "[\\s\\-/]+");
      var re = new RegExp("(^|[^a-z0-9+#])(" + p + ")(?![a-z0-9+#])", "gi");
      var m;
      var matched = false;
      while ((m = re.exec(hay))) {
        var start = m.index + m[1].length;
        var end = start + m[2].length;
        if (!overlaps(start, end)) {
          usedSpans.push([start, end]);
          matched = true;
          break;
        }
      }
      if (matched) {
        // de-dupe by id
        var exists = false;
        for (var k = 0; k < found.length; k++) if (found[k].id === a.id) { exists = true; break; }
        if (!exists) found.push({ id: a.id, label: a.label, aliases: [a.alias] });
      }
    }
    return found;
  }

  function extraPhrases(sectionText) {
    var out = [];
    var seen = {};
    function push(label) {
      var t = normalizeSpace(label).replace(/^[^a-z0-9]+|[^a-z0-9+#.]+$/ig, "");
      if (!t || t.length < 2) return;
      var id = t.toLowerCase();
      if (seen[id] || STOP.has(id) || WEAK.has(id) || STOP.has(id.split(/\s+/)[0])) return;
      // skip if all tokens weak/stop
      var toks = id.split(/[\s/]+/);
      var useful = toks.filter(function (w) { return w.length > 1 && !STOP.has(w) && !WEAK.has(w); });
      if (!useful.length) return;
      if (useful.length === 1 && useful[0].length < 4 && !/^[a-z]{1,5}\d|\d|[+#.]/.test(useful[0])) return;
      seen[id] = true;
      out.push({ id: id, label: t, aliases: [id] });
    }

    // quoted phrases
    var qm;
    var qre = /["“”']([^"“”']{3,60})["“”']/g;
    while ((qm = qre.exec(sectionText))) push(qm[1]);

    // after cue phrases
    var cue = /(?:experience (?:with|in|using)|proficient (?:in|with)|proficiency (?:in|with)|knowledge of|familiar (?:with|in)|background in|skilled in|expertise in|certified in|hands-?on (?:with|in)|working (?:knowledge|experience) (?:of|with|in))\s+([^.;:\n]+)/ig;
    var cm;
    while ((cm = cue.exec(sectionText))) {
      var chunk = cm[1].replace(/\b(and|or)\b/g, ",");
      chunk.split(/,|\/|•/).forEach(function (p) { if (normalizeSpace(p).split(" ").length <= 6) push(p); });
    }

    // acronyms
    var ac;
    var are = /\b([A-Z]{2,5})\b/g;
    var genericAc = new Set(["US", "USA", "UK", "EU", "CEO", "CTO", "CFO", "VP", "HR", "IT", "OK", "PM", "THE", "AND", "FOR", "YOU", "OUR"]);
    while ((ac = are.exec(sectionText))) {
      if (!genericAc.has(ac[1])) push(ac[1]);
    }

    return out;
  }

  function extractKeywords(sectionText, aliasList, cap) {
    var dict = findDictionarySkills(sectionText, aliasList);
    var extra = extraPhrases(sectionText);
    var merged = [];
    var seen = {};
    function add(item) {
      var id = (item.id || item.label || "").toLowerCase();
      if (!id || seen[id]) return;
      // skip if this is a shorter alias of something already included
      for (var i = 0; i < merged.length; i++) {
        if (merged[i].id.indexOf(id) >= 0 && merged[i].id !== id && id.length < 5) return;
      }
      seen[id] = true;
      merged.push({
        id: id,
        label: item.label || item.id,
        aliases: item.aliases || [id]
      });
    }
    dict.forEach(add);
    extra.forEach(add);
    if (merged.length > cap) merged = merged.slice(0, cap);
    return merged;
  }

  /* ---- matching against resume ---- */
  function keywordMatches(kw, resumeText) {
    var hay = resumeText.toLowerCase();
    var aliasSet = [kw.label, kw.id].concat(kw.aliases || []);
    var i;
    for (i = 0; i < aliasSet.length; i++) {
      var al = String(aliasSet[i] || "").trim();
      if (al.length < 2) continue;
      if (wordBoundaryPhrase(hay, al)) return true;
    }
    // token / stem match within a sentence for multi-word labels
    var labelToks = stemmedTokens(kw.label);
    if (!labelToks.length) labelToks = stemmedTokens(kw.id);
    if (!labelToks.length) return false;
    var sents = sentences(resumeText);
    // also try whole resume for single-token skills
    if (labelToks.length === 1) {
      var one = labelToks[0];
      var rToks = stemmedTokens(resumeText);
      for (i = 0; i < rToks.length; i++) if (rToks[i] === one) return true;
      return false;
    }
    for (i = 0; i < sents.length; i++) {
      var st = new Set(stemmedTokens(sents[i]));
      var ok = true;
      for (var j = 0; j < labelToks.length; j++) {
        if (!st.has(labelToks[j])) { ok = false; break; }
      }
      if (ok) return true;
    }
    return false;
  }

  /* ---- extras: tips, misspellings, questions (not in the score) ---- */
  function extractYearsFromText(text) {
    var t = String(text || "");
    var years = [];
    var m, re = /(?:at least|minimum of|minimum|over|more than|around|approximately|about)?\s*(\d{1,2})\s*(?:\+|plus)?\s*(?:[-–—to]{1,3}\s*(\d{1,2})\s*)?(?:years?|yrs?)\b/ig;
    while ((m = re.exec(t))) {
      years.push(Number(m[1]));
      if (m[2]) years.push(Number(m[2]));
    }
    // date ranges 2016-2020, 2016–present
    var now = new Date().getFullYear();
    var dre = /\b(19|20)\d{2}\s*[-–—]\s*((?:19|20)\d{2}|present|current|now|today)\b/ig;
    var spans = [];
    while ((m = dre.exec(t))) {
      var a = Number(m[0].slice(0, 4));
      var b = /present|current|now|today/i.test(m[2]) ? now : Number(m[2]);
      if (b >= a && b - a < 60) spans.push(b - a);
    }
    var stated = years.length ? Math.max.apply(null, years) : null;
    var span = spans.length ? Math.max.apply(null, spans) : null;
    if (stated != null && span != null) return Math.max(stated, span);
    return stated != null ? stated : span;
  }

  function resumeBasics(resumeText) {
    var t = resumeText || "";
    var hasEmail = /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i.test(t);
    var hasPhone = /(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}\b/.test(t);
    var hasExperience = /\b(experience|employment|work history|professional history)\b/i.test(t);
    var hasEducation = /\b(education|university|college|bachelor|master|degree|diploma)\b/i.test(t);
    var hasSkills = /\b(skills|technical skills|core competencies|proficiencies)\b/i.test(t);
    var words = t.trim() ? t.trim().split(/\s+/).length : 0;
    return {
      hasEmail: hasEmail,
      hasPhone: hasPhone,
      hasExperience: hasExperience,
      hasEducation: hasEducation,
      hasSkills: hasSkills,
      wordCount: words
    };
  }

  function educationTips(jobText, resumeText) {
    var jd = jobText.toLowerCase();
    var rv = resumeText.toLowerCase();
    var needBachelor = /bachelor|b\.?s\.?|b\.?a\.?|undergraduate|4[\s-]*year degree|four[\s-]*year degree/.test(jd);
    var needMaster = /master'?s|m\.?s\.?|m\.?a\.?|\bmba\b|graduate degree/.test(jd);
    var needRn = /\brn\b|registered nurse|nursing license/.test(jd);
    var hasBachelor = /bachelor|b\.?s\.?|b\.?a\.?|bsc|undergraduate/.test(rv);
    var hasMaster = /master'?s|m\.?s\.?|m\.?a\.?|\bmba\b|graduate degree/.test(rv);
    var hasRn = /\brn\b|registered nurse|nursing license|bsn|adn\b/.test(rv);
    var tips = [];
    if (needMaster && !(hasMaster)) tips.push("This posting mentions a master’s degree. If you have one (or an equivalent), say so clearly near Education.");
    else if (needBachelor && !(hasBachelor || hasMaster)) tips.push("This posting mentions a bachelor’s degree. If you have a degree or equivalent experience, spell it out in an Education section.");
    if (needRn && !hasRn) tips.push("This posting asks for a nursing license or RN credential. If you hold one, list the license and state.");
    return tips;
  }

  function titleTip(jobTitle, resumeText) {
    if (!jobTitle) return null;
    var jt = stemmedTokens(jobTitle).filter(function (w) { return !WEAK.has(w) && w.length > 2; });
    if (!jt.length) return null;
    var rt = new Set(stemmedTokens(resumeText.slice(0, 800)));
    var hit = 0;
    for (var i = 0; i < jt.length; i++) if (rt.has(jt[i])) hit++;
    if (hit === 0) {
      return "The job title (“" + jobTitle + "”) does not appear near the top of your resume. If you have done this kind of work, consider mentioning that title or a close equivalent in your summary or most recent role.";
    }
    return null;
  }

  function findMisspellings(resumeText) {
    var words = resources.words;
    var typos = resources.typos || {};
    var found = [];
    var seen = {};
    var re = /\b([A-Za-z][A-Za-z']{3,})\b/g;
    var m;
    var skillCanon = {};
    (resources.skills || []).forEach(function (sk) {
      (sk.aliases || []).concat([sk.label, sk.id]).forEach(function (a) {
        String(a || "").toLowerCase().split(/\s+/).forEach(function (w) { if (w) skillCanon[w] = true; });
      });
    });
    while ((m = re.exec(resumeText))) {
      var raw = m[1];
      var lower = raw.toLowerCase().replace(/'/g, "");
      if (seen[lower]) continue;
      var after = resumeText.slice(m.index + raw.length, m.index + raw.length + 16);
      var before = resumeText.slice(Math.max(0, m.index - 16), m.index);
      if (/@/.test(before) || /@/.test(after) || /^[.@\/]/.test(after) || /https?:\/\//i.test(before)) continue;
      // skip proper nouns (mid-sentence capitals longer than 1 char) if not all-lowercase typo map
      var isAcronym = /^[A-Z]{2,5}$/.test(raw);
      if (isAcronym) continue;
      if (skillCanon[lower]) continue;
      // Title Case is usually a name, place, or employer — skip (sentence-start typos are uncommon on resumes).
      if (/^[A-Z][a-z']+[a-z]$/.test(raw)) continue;
      if (!words) {
        if (typos[lower]) {
          seen[lower] = true;
          found.push({ word: raw, suggestion: typos[lower] });
        }
        continue;
      }
      if (words.has(lower)) continue;
      // common English plurals / inflections of known words
      if (lower.endsWith("es") && words.has(lower.slice(0, -2))) continue;
      if (lower.endsWith("s") && words.has(lower.slice(0, -1))) continue;
      if (lower.endsWith("ed") && (words.has(lower.slice(0, -2)) || words.has(lower.slice(0, -1)))) continue;
      if (lower.endsWith("ing") && (words.has(lower.slice(0, -3)) || words.has(lower.slice(0, -3) + "e"))) continue;
      if (typos[lower]) {
        seen[lower] = true;
        found.push({ word: raw, suggestion: typoSuggestion(typos[lower]) });
        continue;
      }
      var suggestion = nearestWord(lower, words);
      if (suggestion && suggestion !== lower) {
        seen[lower] = true;
        found.push({ word: raw, suggestion: suggestion });
      }
    }
    return found.slice(0, 12);
  }

  function typoSuggestion(s) {
    return String(s || "").split(/,/)[0].trim();
  }

  function nearestWord(word, wordset) {
    if (word.length < 5 || word.length > 16) return null;
    var letters = "abcdefghijklmnopqrstuvwxyz";
    var i, j, c;
    var cands = {};
    // deletions
    for (i = 0; i < word.length; i++) cands[word.slice(0, i) + word.slice(i + 1)] = 1;
    // substitutions
    for (i = 0; i < word.length; i++) {
      for (j = 0; j < 26; j++) {
        c = letters[j];
        if (c !== word[i]) cands[word.slice(0, i) + c + word.slice(i + 1)] = 1;
      }
    }
    // insertions
    for (i = 0; i <= word.length; i++) {
      for (j = 0; j < 26; j++) cands[word.slice(0, i) + letters[j] + word.slice(i)] = 1;
    }
    // transpositions
    for (i = 0; i < word.length - 1; i++) {
      cands[word.slice(0, i) + word[i + 1] + word[i] + word.slice(i + 2)] = 1;
    }
    var hits = [];
    Object.keys(cands).forEach(function (w) {
      if (wordset.has(w)) hits.push(w);
    });
    if (hits.length === 1) return hits[0];
    return null; // skip ambiguous
  }

  function buildQuestions(keywords, jobText) {
    var qs = [];
    var used = {};
    function add(q, why) {
      var k = q.toLowerCase();
      if (used[k] || qs.length >= 8) return;
      used[k] = true;
      qs.push({ q: q, why: why });
    }
    var top = (keywords || []).slice(0, 6);
    top.forEach(function (kw) {
      add("Tell me about a time you used " + kw.label + ".",
        "This keyword appears in the posting’s required or preferred list. Be ready with a specific example.");
    });
    var resp = jobText.match(/(?:you will|you'll|responsibilities|what you'll do|what you will do)[:\s]+([\s\S]{0,500})/i);
    if (resp) {
      add("Walk me through how you would approach the core work described in this role.",
        "The posting describes day-to-day responsibilities. Interviewers often ask you to talk through your approach.");
    }
    add("What would you want to learn in the first 30 days if you joined this team?",
      "Shows you have thought about the role itself, not just the keywords on your resume.");
    add("Where does this job description overlap most with work you have already done — and where would it stretch you?",
      "A direct, honest answer is stronger than claiming every keyword.");
    return qs;
  }

  function buildSuggestions(result, basics, misspellings) {
    var s = [];
    if (result.missingRequired.length) {
      s.push("Look at the missing required keywords. If you truly have that experience, add it in your skills list and in a bullet with a concrete example — do not add a keyword you cannot speak to.");
    }
    if (result.missingPreferred.length) {
      s.push("Preferred keywords are lighter, but mentioning ones you actually have can still help the overlap score and the conversation.");
    }
    if (!basics.hasEmail || !basics.hasPhone) {
      s.push("Add clear contact information (email and phone) near the top of your resume so an employer can reach you.");
    }
    if (!basics.hasSkills) {
      s.push("A short Skills section makes keywords easier to find. List tools and skills you actually use.");
    }
    if (basics.wordCount > 0 && basics.wordCount < 200) {
      s.push("Your resume is quite short. A bit more detail on recent work (what you did, with what tools, and what changed) usually helps.");
    }
    if (basics.wordCount > 900) {
      s.push("Your resume is long. Tightening older roles and leading with the most relevant work can make the important keywords easier to see.");
    }
    if (misspellings.length) {
      s.push("Fix the flagged spelling issues. Small typos can distract from otherwise strong experience.");
    }
    if (!s.length) {
      s.push("Your keywords line up well. Before you apply, skim the posting once more and make sure each required item you claim is backed by a specific bullet.");
    }
    return s;
  }

  function tailoredBullets(missing) {
    return missing.slice(0, 8).map(function (kw) {
      return "Only if this is true for you: add a bullet that names “" + kw.label + "” and a real result — for example, “Used " + kw.label + " to [do X], which [led to Y].” Do not invent this experience.";
    });
  }

  function bandFor(score, hasKeywords) {
    if (!hasKeywords) return { key: "none", label: "No keyword score" };
    if (score >= 85) return { key: "strong", label: "Strong match" };
    if (score >= 70) return { key: "good", label: "Good match" };
    if (score >= 50) return { key: "fair", label: "Fair match" };
    return { key: "low", label: "Low match" };
  }

  function buildExplanation(mReq, tReq, mPref, tPref, usedFallback) {
    var reqPts = mReq * REQ_WEIGHT;
    var reqTot = tReq * REQ_WEIGHT;
    var prefPts = mPref * PREF_WEIGHT;
    var prefTot = tPref * PREF_WEIGHT;
    var num = reqPts + prefPts;
    var den = reqTot + prefTot;
    var score = den === 0 ? 0 : Math.round((100 * num) / den);
    var parts = [];
    if (usedFallback) {
      parts.push("This posting does not have clear Required or Preferred sections, so keywords were taken from the whole description and treated as required.");
    }
    if (tReq && tPref) {
      parts.push("You matched " + mReq + " of " + tReq + " required keywords (worth " + REQ_WEIGHT + " points each = " + reqPts + " of " + reqTot + ") and " + mPref + " of " + tPref + " preferred (1 point each = " + prefPts + " of " + prefTot + "), so " + num + " of " + den + " = " + score + ".");
    } else if (tReq && !tPref) {
      parts.push("You matched " + mReq + " of " + tReq + " required keywords (worth " + REQ_WEIGHT + " points each = " + reqPts + " of " + reqTot + "). No preferred keywords were listed, so " + num + " of " + den + " = " + score + ".");
    } else if (!tReq && tPref) {
      parts.push("No required keywords were listed. You matched " + mPref + " of " + tPref + " preferred keywords (1 point each = " + prefPts + " of " + prefTot + "), so " + num + " of " + den + " = " + score + ".");
    } else {
      parts.push("No required or preferred keywords could be extracted from this posting, so a keyword score cannot be calculated.");
    }
    parts.push("This score measures keyword overlap only. It is not a prediction of hiring and does not weigh years of experience, education, or resume formatting.");
    return { score: score, text: parts.join(" "), numerator: num, denominator: den };
  }

  function scoreResume(resumeText, jobText, opts) {
    opts = opts || {};
    var resume = String(resumeText || "");
    var job = stripHtml(jobText || "");
    var aliasList = buildSkillIndex();
    var sections = splitSections(job);

    var reqText, prefText;
    if (sections.usedFallback) {
      var keep = (sections.buckets.other || []).concat(sections.buckets.required || [], sections.buckets.preferred || []);
      reqText = keep.join("\n");
      prefText = "";
    } else {
      reqText = (sections.buckets.required || []).join("\n");
      prefText = (sections.buckets.preferred || []).join("\n");
    }

    var required = reqText ? extractKeywords(reqText, aliasList, 30) : [];
    var preferred = prefText ? extractKeywords(prefText, aliasList, 20) : [];

    // If a keyword is both required and preferred, keep it as required only
    var reqIds = {};
    required.forEach(function (k) { reqIds[k.id] = true; });
    preferred = preferred.filter(function (k) { return !reqIds[k.id]; });

    function mark(list) {
      return list.map(function (kw) {
        var hit = keywordMatches(kw, resume);
        return { id: kw.id, label: kw.label, aliases: kw.aliases, matched: hit };
      });
    }
    var reqMarked = mark(required);
    var prefMarked = mark(preferred);
    var mReq = reqMarked.filter(function (k) { return k.matched; }).length;
    var mPref = prefMarked.filter(function (k) { return k.matched; }).length;
    var tReq = reqMarked.length;
    var tPref = prefMarked.length;
    var expl = buildExplanation(mReq, tReq, mPref, tPref, sections.usedFallback);
    var hasKeywords = tReq + tPref > 0;
    var band = bandFor(expl.score, hasKeywords);

    var missingRequired = reqMarked.filter(function (k) { return !k.matched; });
    var missingPreferred = prefMarked.filter(function (k) { return !k.matched; });
    var matched = reqMarked.filter(function (k) { return k.matched; }).concat(prefMarked.filter(function (k) { return k.matched; }));

    var basics = resumeBasics(resume);
    var misspellings = findMisspellings(resume);
    var allKw = reqMarked.concat(prefMarked);
    var questions = buildQuestions(allKw.filter(function (k) { return k.matched; }).concat(allKw.filter(function (k) { return !k.matched; })), job);
    var tips = [];
    var yt = extractYearsFromText(job);
    var yr = extractYearsFromText(resume);
    if (yt != null && (yr == null || yr + 0.5 < yt)) {
      tips.push(yr == null
        ? "The posting mentions about " + yt + " years of experience. Your resume does not state a clear year count — if you have it, make the dates or the total obvious."
        : "The posting mentions about " + yt + " years of experience; your resume looks closer to " + yr + ". If you have more relevant time, make the dates clearer. This does not change the keyword score.");
    }
    var ed = educationTips(job, resume);
    ed.forEach(function (t) { tips.push(t); });
    var tt = titleTip(opts.jobTitle || "", resume);
    if (tt) tips.push(tt);
    if (!basics.hasExperience) tips.push("Consider a clearly labeled Experience (or Work history) section so recent roles are easy to find. This does not change the keyword score.");

    return {
      score: hasKeywords ? expl.score : null,
      band: band.label,
      bandKey: band.key,
      explanation: expl.text,
      arithmetic: {
        matchedRequired: mReq,
        totalRequired: tReq,
        requiredWeight: REQ_WEIGHT,
        requiredPoints: mReq * REQ_WEIGHT,
        requiredPointsPossible: tReq * REQ_WEIGHT,
        matchedPreferred: mPref,
        totalPreferred: tPref,
        preferredWeight: PREF_WEIGHT,
        preferredPoints: mPref * PREF_WEIGHT,
        preferredPointsPossible: tPref * PREF_WEIGHT,
        numerator: expl.numerator,
        denominator: expl.denominator,
        score: hasKeywords ? expl.score : null
      },
      usedFallback: sections.usedFallback,
      foundRequiredSection: sections.foundReq,
      foundPreferredSection: sections.foundPref,
      required: reqMarked,
      preferred: prefMarked,
      matched: matched,
      missingRequired: missingRequired,
      missingPreferred: missingPreferred,
      misspellings: misspellings,
      suggestions: buildSuggestions({ missingRequired: missingRequired, missingPreferred: missingPreferred }, basics, misspellings),
      tailoredBullets: tailoredBullets(missingRequired.concat(missingPreferred)),
      questions: questions,
      tips: tips,
      basics: basics
    };
  }

  return {
    REQ_WEIGHT: REQ_WEIGHT,
    PREF_WEIGHT: PREF_WEIGHT,
    setResources: setResources,
    stripHtml: stripHtml,
    splitSections: splitSections,
    scoreResume: scoreResume,
    extractYearsFromText: extractYearsFromText,
    resumeBasics: resumeBasics
  };
});
